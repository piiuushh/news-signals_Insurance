r"""
News Signals - run.py
Entry point. `python run.py` does everything: fetch -> dedupe -> classify ->
resolve -> score -> publish -> save. Re-run any time; it only ever appends
new Signals rows and never touches rows you've already started working.

Usage:
    python run.py                       # state in data/signals_state.xlsx, then sync the sheet
    python run.py --file path/to/state.xlsx
    python run.py --test-feeds          # just checks every Feeds/Queries URL and exits
    python run.py --no-sheet            # local run only
"""

import argparse
import json
import os
import sys
import traceback
from datetime import datetime

import config as CFG
import fetch
import workbook as wbmod
from classify import classify_item
from dedupe import cluster_titles, cluster_counts
from entity import EntityResolver
from quality import extract_amount
from score import score_signal, renewal_soon, flag_basis
from util import canonical_url, normalise_title, sha_id, parse_pubdate, now_utc, days_between


def log(msg: str):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=CFG.DEFAULT_WORKBOOK)
    ap.add_argument("--test-feeds", action="store_true")
    ap.add_argument("--no-sheet", action="store_true", help="skip the Google Sheet sync")
    ap.add_argument("--sync-only", action="store_true", help="only push unsynced Signals to the Google Sheet, no fetching")
    ap.add_argument("--sync-all", action="store_true", help="with --sync-only: push the whole Signals tab, not just the last 7 days")
    ap.add_argument("--rebuild-sheet", action="store_true", help="with --sync-only: rewrite the whole Google Sheet from the workbook (team edits are preserved)")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.file)), exist_ok=True)
    wb = wbmod.open_or_create(args.file)
    log(f"Opened {args.file}")

    if args.sync_only:
        from sheets_sync import sync_signals
        sync_signals(wbmod.read_table(wb, "Signals"), log, all_rows=args.sync_all, rebuild=args.rebuild_sheet)
        return

    feed_rows = wbmod.read_table(wb, "Feeds")
    query_rows = wbmod.read_table(wb, "Queries")
    group_rows = wbmod.read_table(wb, "Groups")
    block_rows = wbmod.read_table(wb, "Blocklist")

    targets = fetch.build_targets(feed_rows, query_rows)
    log(f"{len(targets)} sources active ({sum(1 for t in targets if t.kind=='feed')} feeds, "
        f"{sum(1 for t in targets if t.kind=='query')} Google News queries)")

    if args.test_feeds:
        run_feed_test(targets)
        return

    try:
        run_pipeline(wb, args.file, targets, group_rows, block_rows)
        if not args.no_sheet:
            from sheets_sync import sync_signals
            sync_signals(wbmod.read_table(wb, "Signals"), log)
    except Exception as e:
        log(f"FATAL: {e}")
        traceback.print_exc()
        _log_run(wb, "run", "ERROR", {}, str(e))
        wb.save(args.file)
        sys.exit(1)


def run_feed_test(targets):
    ok = 0
    for t in targets:
        items, status, code = fetch.fetch_one(t)
        mark = "OK  " if items else "FAIL"
        if items:
            ok += 1
        print(f"{mark} {t.id:6s} {t.name:35s} [{status}] {len(items)} items")
    print(f"\n{ok}/{len(targets)} sources returned items.")


def run_pipeline(wb, path, targets, group_rows, block_rows):
    resolver = EntityResolver(group_rows, block_rows)

    log("Fetching...")
    items, feed_status = fetch.fetch_all(targets)
    log(f"Fetched {len(items)} raw items")
    wbmod.update_feed_status(wb, feed_status)

    existing_raw = wbmod.read_table(wb, "Raw")
    existing_raw_ids = {r.get("Raw ID") for r in existing_raw if r.get("Raw ID")}

    now = now_utc()
    all_raw = []
    for r in existing_raw:
        fetched_at = r.get("Fetched At")
        if isinstance(fetched_at, str):
            fetched_at = parse_pubdate(fetched_at) or now
        if fetched_at is None:
            continue
        if hasattr(fetched_at, "tzinfo") and fetched_at.tzinfo is None:
            from datetime import timezone
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
        if days_between(now, fetched_at) > CFG.RAW_RETENTION_DAYS:
            continue
        all_raw.append({
            "raw_id": r.get("Raw ID"), "fetched_at": fetched_at,
            "source_id": r.get("Source ID"), "source_name": r.get("Source Name"),
            "authority": r.get("Authority"), "title": r.get("Title"),
            "title_norm": normalise_title(r.get("Title") or ""),
            "link": r.get("Link"), "published": r.get("Published"),
            "snippet": r.get("Snippet") or "", "cluster_id": r.get("Cluster ID") or "",
            "status": r.get("Status") or "NEW", "trigger_hint": "",
            "trigger_type": r.get("Trigger Type") or "", "company_guess": r.get("Company Guess") or "",
            "confidence": r.get("Confidence") or "",
        })

    added = 0
    for it in items:
        title_norm = normalise_title(it.title)
        raw_id = sha_id(canonical_url(it.link), title_norm, length=16)
        if raw_id in existing_raw_ids:
            continue
        existing_raw_ids.add(raw_id)
        all_raw.append({
            "raw_id": raw_id, "fetched_at": now,
            "source_id": it.source_id, "source_name": it.source_name,
            "authority": it.authority, "title": it.title, "title_norm": title_norm,
            "link": it.link, "published": it.published, "snippet": it.snippet,
            "cluster_id": "", "status": "NEW", "trigger_hint": it.trigger_hint,
            "trigger_type": "", "company_guess": "", "confidence": "",
        })
        added += 1
    log(f"{added} new items after de-duplication against Raw history")

    cluster_map = cluster_titles(all_raw, now)
    for idx, cid in cluster_map.items():
        all_raw[idx]["cluster_id"] = cid
    counts = cluster_counts([r["cluster_id"] for r in all_raw])

    classified = 0
    rejected = 0
    for r in all_raw:
        if r["status"] != "NEW":
            continue
        c = classify_item(r["title"], r["snippet"], r["trigger_hint"], resolver, r["source_name"] or "")
        if c.trigger == "NONE":
            r["status"] = "REJECTED"
            rejected += 1
            continue
        r["status"] = "CLASSIFIED"
        r["trigger_type"] = c.trigger
        r["company_guess"] = c.company
        r["confidence"] = c.confidence
        r["_classification"] = c
        classified += 1
    log(f"Classified {classified}, rejected {rejected} (no trigger keyword / no company found)")

    existing_signals = wbmod.read_table(wb, "Signals")
    existing_keys = set()
    for r in existing_signals:
        d = r.get("Date Added")
        if isinstance(d, datetime):
            age = days_between(now, d if d.tzinfo else d.replace(tzinfo=now.tzinfo))
            if age > CFG.SIGNAL_DEDUPE_DAYS:
                continue
        from util import norm_entity
        existing_keys.add((norm_entity(r.get("Entity")), r.get("Trigger Type")))

    new_signal_rows = []
    published = 0
    suppressed = 0
    blocked_count = 0
    for r in all_raw:
        if r["status"] != "CLASSIFIED":
            continue
        c = r.get("_classification")
        if c is None:
            continue

        ent = resolver.resolve(c.company)
        from util import norm_entity
        key = (norm_entity(ent.entity), c.trigger)
        if key in existing_keys:
            r["status"] = "SUPPRESSED_DUP"
            suppressed += 1
            continue
        existing_keys.add(key)

        trig_meta = CFG.TRIGGERS[c.trigger]
        trigger_date = parse_pubdate(r["published"]) or r["fetched_at"]
        article_count = counts.get(r["cluster_id"], 1)

        sc = score_signal(
            trigger=c.trigger, trigger_date=trigger_date, authority=r["authority"],
            confidence=c.confidence, article_count=article_count, scale=ent.scale,
            external=c.external, relationship=ent.relationship,
            renewal_soon=renewal_soon(ent.renewal_month),
            deal_cr=extract_amount(c.summary)[1],
        )

        band = sc.band
        notes = f"score_parts={json.dumps(sc.parts)}"
        if ent.blocked:
            band = "X"
            notes = f"BLOCKED: {ent.block_reason} | {notes}"
            blocked_count += 1
        if not ent.matched:
            notes = "Entity not in Groups map - verify legal entity. " + notes

        sig_id = "S" + sha_id(str(key), str(trigger_date), length=10)
        new_signal_rows.append([
            sig_id, now.replace(tzinfo=None), ent.group, ent.entity, c.trigger,
            c.summary, trigger_date.replace(tzinfo=None) if hasattr(trigger_date, "tzinfo") else trigger_date,
            trig_meta["products"], trig_meta["entry"], band, sc.score, c.confidence,
            flag_basis(r["authority"], ent.matched), r["source_name"], r["authority"],
            r["link"], article_count, c.person, c.role,
            "DO NOT PITCH" if band == "X" else "New", "", "", notes,
        ])
        r["status"] = "PUBLISHED"
        published += 1

    wbmod.write_rows(wb, "Signals", new_signal_rows)
    log(f"Published {published} signals ({blocked_count} blocked by exclusion screen), "
        f"suppressed {suppressed} repeats")

    wbmod.clear_body(wb, "Raw")
    raw_out_rows = []
    for r in sorted(all_raw, key=lambda x: x["fetched_at"], reverse=True):
        raw_out_rows.append([
            r["raw_id"], r["fetched_at"].replace(tzinfo=None) if hasattr(r["fetched_at"], "tzinfo") else r["fetched_at"],
            r["source_id"], r["source_name"], r["authority"], r["title"], r["link"],
            str(r["published"]) if r["published"] else "", r["snippet"], r["cluster_id"],
            r["status"], r["trigger_type"], r["company_guess"], r["confidence"],
        ])
    wbmod.write_rows(wb, "Raw", raw_out_rows)

    all_signals_now = wbmod.read_table(wb, "Signals")
    band_counts = {"A": 0, "B": 0, "C": 0, "D": 0, "X": 0}
    for r in all_signals_now:
        b = r.get("Band")
        if b in band_counts:
            band_counts[b] += 1
    wbmod._write_readme(wb, band_counts)
    wbmod.apply_signals_formatting(wb)

    _log_run(wb, "run", "OK", {
        "fetched": len(items), "new_raw": added, "classified": classified, "rejected": rejected,
        "published": published, "suppressed": suppressed, "blocked": blocked_count,
    }, "")

    wb.save(path)
    log(f"Saved {path}")
    log(f"Band tally: {band_counts}")

    alert_dead_feeds(wb)


def alert_dead_feeds(wb):
    dead = []
    for r in wbmod.read_table(wb, "Feeds"):
        if str(r.get("Active", True)).strip().upper() == "FALSE":
            continue
        try:
            if int(r.get("Consecutive Empty") or 0) >= 3:
                dead.append(f"{r.get('Feed ID')}  {r.get('Name')}  (last status {r.get('Last Status')})")
        except (TypeError, ValueError):
            continue
    if dead:
        log("WARNING - these feeds have returned nothing for 3+ runs. Check the URL on the Feeds tab:")
        for d in dead:
            log("  " + d)


def _log_run(wb, stage, status, counts, message):
    ws = wb["RunLog"]
    ws.append([datetime.now(), stage, status, json.dumps(counts), message[:500]])


if __name__ == "__main__":
    main()
