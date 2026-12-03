"""
News Signals - sheets_sync.py
Publishes Signals to a shared Google Sheet that a sales team works from.

Tabs written here:
  Signals       - one row per signal, newest at the top. Rows are only ever INSERTED, never
                  rewritten, so the team's Status / Owner / Next Action / Notes are safe.
  Hot Accounts  - companies with 2+ different triggers in the last 30 days (rebuilt each run).
  How to Use    - legend and rules (rebuilt each run).

The local .xlsx stays the engine's own state; the Google Sheet is the team's worklist.
"""

import json
import os
from datetime import datetime, timedelta

import config as CFG
import quality as Q
from util import norm_entity

NAVY = "1F3864"
STATUS_OPTIONS = ["New", "Contacted", "In Discussion", "Proposal Sent", "Won", "Not Relevant", "DO NOT PITCH"]
TEAM_COLS = ("Status", "Owner", "Next Action", "Notes")
ENGINE_NOTE_PREFIXES = ("score_parts=", "Entity not in Groups")


def _date(v):
    return v.strftime("%Y-%m-%d") if isinstance(v, datetime) else (str(v)[:10] if v else "")


def _note(r):
    n = str(r.get("Notes") or "")
    return n.split(" | score_parts")[0] if n.startswith("BLOCKED:") else ""


# (sheet header, source key or function). Order = what the sales team sees, left to right.
SHEET_COLUMNS = [
    ("Date", lambda r: _date(r.get("Trigger Date"))),
    ("Band", "Band"),
    ("Company", "Entity"),
    ("Trigger", lambda r: CFG.TRIGGER_LABELS.get(r.get("Trigger Type"), r.get("Trigger Type"))),
    ("Deal Size", lambda r: Q.extract_amount(str(r.get("Trigger Summary") or ""))[0]),
    ("Headline", "Trigger Summary"),
    ("Why Now", lambda r: CFG.TRIGGER_PITCH.get(r.get("Trigger Type"), "")),
    ("Offer", "Product Fit"),
    ("Who to Approach", "Entry Point"),
    ("Named Person", "Named Person"),
    ("Person Role", "Person Role"),
    ("Source", "Source Name"),
    ("Link", "Source URL"),
    ("Status", "Status"),
    ("Owner", "Owner"),
    ("Next Action", "Next Action"),
    ("Notes", _note),
    ("Score", "Score"),
    ("Articles", "Article Count"),
    ("Date Added", lambda r: _date(r.get("Date Added"))),
    ("Signal ID", "Signal ID"),
]
HEADERS = [h for h, _ in SHEET_COLUMNS]
HIDDEN = {"Score", "Articles", "Date Added", "Signal ID"}
COL_WIDTHS = {
    "Date": 90, "Band": 55, "Company": 200, "Trigger": 150, "Deal Size": 100, "Headline": 430,
    "Why Now": 330, "Offer": 210, "Who to Approach": 170, "Named Person": 140, "Person Role": 150,
    "Source": 140, "Link": 200, "Status": 115, "Owner": 100, "Next Action": 160, "Notes": 240,
}

# (fill, text) per trigger type: soft fills with dark text so the Trigger column reads as a colour key.
TRIGGER_COLORS = {
    "IPO_DRHP": ("D9D2E9", "351C75"), "FUNDING": ("D9EAD3", "274E13"), "MA": ("FCE5CD", "7F3F00"),
    "LEADERSHIP_HR": ("CFE2F3", "0B3D6E"), "LEADERSHIP_FIN": ("C9DAF8", "1C4587"),
    "LEADERSHIP_RISK": ("D0E0E3", "134F5C"), "HIRING_EXPANSION": ("FFF2CC", "7F6000"),
    "CAPEX_PROJECT": ("F4CCCC", "660000"), "TENDER_WIN": ("EAD1DC", "4C1130"),
    "INCIDENT": ("F9CB9C", "7F1D00"), "REGULATORY": ("E6B8AF", "5B0F00"),
    "GCC_SETUP": ("B6D7A8", "1E4D0F"), "RESTRUCTURING": ("D5A6BD", "4C1130"),
}
BAND_COLORS = {"A": ("63BE7B", "FFFFFF"), "B": ("FFD966", "5C4300"), "C": ("9FC5E8", "0B3D6E"),
               "D": ("D9D9D9", "595959"), "X": ("E06666", "FFFFFF")}
BAND_MEANING = {"A": "Call this week", "B": "Call this month", "C": "Nurture / keep warm",
                "D": "Lower priority: older or smaller signal", "X": "Excluded (customer, partner or competitor): do not pitch"}


def _rgb(hex6):
    return {"red": int(hex6[0:2], 16) / 255, "green": int(hex6[2:4], 16) / 255, "blue": int(hex6[4:6], 16) / 255}


def _val(r, src):
    v = src(r) if callable(src) else r.get(src)
    if v is None:
        return ""
    return v.strftime("%Y-%m-%d %H:%M") if isinstance(v, datetime) else v


def _sheet_row(r):
    return [_val(r, src) for _, src in SHEET_COLUMNS]


def _newest_first(r):
    d = r.get("Trigger Date")
    return d if isinstance(d, datetime) else (r.get("Date Added") if isinstance(r.get("Date Added"), datetime) else datetime.min)


# ---------------------------------------------------------------- formatting helpers

def _rng(sid, c0, c1, r0, r1):
    return {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1}


def _cf(sid, c, nrow, text, fill, fg):
    return {"addConditionalFormatRule": {"index": 0, "rule": {
        "ranges": [_rng(sid, c, c + 1, 1, nrow)],
        "booleanRule": {"condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": text}]},
                        "format": {"backgroundColor": _rgb(fill),
                                   "textFormat": {"foregroundColor": _rgb(fg), "bold": True}}}}}}


def _header_style(sid, ncol):
    return {"repeatCell": {"range": _rng(sid, 0, ncol, 0, 1), "cell": {"userEnteredFormat": {
        "backgroundColor": _rgb(NAVY),
        "textFormat": {"foregroundColor": _rgb("FFFFFF"), "bold": True, "fontFamily": "Arial", "fontSize": 10},
        "horizontalAlignment": "LEFT", "verticalAlignment": "MIDDLE", "wrapStrategy": "WRAP"}},
        "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment,wrapStrategy)"}}


def _clear_rules(sh, sid):
    meta = sh.fetch_sheet_metadata({"fields": "sheets(properties.sheetId,conditionalFormats)"})
    existing = next((s.get("conditionalFormats", []) for s in meta["sheets"] if s["properties"]["sheetId"] == sid), [])
    return [{"deleteConditionalFormatRule": {"sheetId": sid, "index": 0}} for _ in existing]


def format_signals(sh, ws):
    """Idempotent: restyles the Signals tab and rebuilds its colour rules on every call."""
    sid, ncol, nrow = ws.id, len(HEADERS), ws.row_count
    col = {h: i for i, h in enumerate(HEADERS)}
    reqs = _clear_rules(sh, sid)
    reqs += [
        {"repeatCell": {"range": _rng(sid, 0, ncol, 1, nrow), "cell": {"userEnteredFormat": {
            "textFormat": {"fontFamily": "Arial", "fontSize": 10}, "verticalAlignment": "MIDDLE",
            "wrapStrategy": "CLIP"}}, "fields": "userEnteredFormat(textFormat,verticalAlignment,wrapStrategy)"}},
        {"repeatCell": {"range": _rng(sid, col["Headline"], col["Headline"] + 1, 1, nrow), "cell": {
            "userEnteredFormat": {"wrapStrategy": "WRAP"}}, "fields": "userEnteredFormat.wrapStrategy"}},
        {"repeatCell": {"range": _rng(sid, col["Why Now"], col["Why Now"] + 1, 1, nrow), "cell": {
            "userEnteredFormat": {"wrapStrategy": "WRAP"}}, "fields": "userEnteredFormat.wrapStrategy"}},
        {"repeatCell": {"range": _rng(sid, col["Company"], col["Company"] + 1, 1, nrow), "cell": {"userEnteredFormat": {
            "textFormat": {"bold": True, "fontFamily": "Arial", "fontSize": 10}}},
            "fields": "userEnteredFormat.textFormat"}},
        _header_style(sid, ncol),
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                                       "properties": {"pixelSize": 34}, "fields": "pixelSize"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 1, "endIndex": nrow},
                                       "properties": {"pixelSize": 48}, "fields": "pixelSize"}},
        {"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {
            "frozenRowCount": 1, "frozenColumnCount": col["Company"] + 1}},
            "fields": "gridProperties(frozenRowCount,frozenColumnCount)"}},
        {"setBasicFilter": {"filter": {"range": _rng(sid, 0, ncol, 0, nrow)}}},
        {"setDataValidation": {"range": _rng(sid, col["Status"], col["Status"] + 1, 1, nrow), "rule": {
            "condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": o} for o in STATUS_OPTIONS]},
            "showCustomUi": True, "strict": False}}},
    ]
    for h in HEADERS:
        c = col[h]
        reqs.append({"updateDimensionProperties": {
            "range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": c, "endIndex": c + 1},
            "properties": {"hiddenByUser": h in HIDDEN, **({"pixelSize": COL_WIDTHS[h]} if h in COL_WIDTHS else {})},
            "fields": "hiddenByUser" + (",pixelSize" if h in COL_WIDTHS else "")}})
    for h in ("Band", "Date", "Deal Size"):
        reqs.append({"repeatCell": {"range": _rng(sid, col[h], col[h] + 1, 1, nrow), "cell": {"userEnteredFormat": {
            "horizontalAlignment": "CENTER"}}, "fields": "userEnteredFormat.horizontalAlignment"}})
    reqs += [_cf(sid, col["Trigger"], nrow, CFG.TRIGGER_LABELS[t], f, g) for t, (f, g) in TRIGGER_COLORS.items()]
    reqs += [_cf(sid, col["Band"], nrow, b, f, g) for b, (f, g) in BAND_COLORS.items()]
    reqs.append(_cf(sid, col["Status"], nrow, "DO NOT PITCH", "E06666", "FFFFFF"))
    sh.batch_update({"requests": reqs})


# ---------------------------------------------------------------- secondary tabs

def _get_or_create(sh, title, rows=200, cols=12):
    try:
        return sh.worksheet(title)
    except Exception:
        return sh.add_worksheet(title=title, rows=rows, cols=cols)


def write_hot_accounts(sh, rows):
    ws = _get_or_create(sh, "Hot Accounts", 300, 8)
    cutoff = datetime.now() - timedelta(days=30)
    groups = {}
    for r in rows:
        d = r.get("Trigger Date")
        if r.get("Band") == "X" or not isinstance(d, datetime) or d < cutoff:
            continue
        groups.setdefault(norm_entity(r.get("Entity")), []).append(r)
    hot = []
    for g in groups.values():
        if len({x["Trigger Type"] for x in g}) < 2:
            continue
        g.sort(key=_newest_first, reverse=True)
        top = g[0]
        best = min((x.get("Band") or "D" for x in g), key=lambda b: "ABCD".index(b) if b in "ABCD" else 9)
        hot.append([top.get("Entity"), len(g), " + ".join(sorted({CFG.TRIGGER_LABELS.get(x["Trigger Type"], x["Trigger Type"]) for x in g})),
                    best, _date(top.get("Trigger Date")), top.get("Trigger Summary"), top.get("Product Fit"), top.get("Source URL")])
    hot.sort(key=lambda h: (h[1], h[4]), reverse=True)
    header = ["Company", "Signals (30d)", "Triggers", "Best Band", "Latest", "Latest Headline", "Offer", "Link"]
    body = hot or [["No company has two different triggers in the last 30 days yet.", "", "", "", "", "", "", ""]]
    ws.clear()
    ws.resize(rows=max(len(body) + 5, 50), cols=len(header))
    ws.update(range_name="A1", values=[header] + body, value_input_option="RAW")
    sid, nrow = ws.id, ws.row_count
    reqs = _clear_rules(sh, sid) + [
        _header_style(sid, len(header)),
        {"repeatCell": {"range": _rng(sid, 0, len(header), 1, nrow), "cell": {"userEnteredFormat": {
            "textFormat": {"fontFamily": "Arial", "fontSize": 10}, "verticalAlignment": "MIDDLE", "wrapStrategy": "CLIP"}},
            "fields": "userEnteredFormat(textFormat,verticalAlignment,wrapStrategy)"}},
        {"repeatCell": {"range": _rng(sid, 0, 1, 1, nrow), "cell": {"userEnteredFormat": {
            "textFormat": {"bold": True, "fontFamily": "Arial", "fontSize": 10}}}, "fields": "userEnteredFormat.textFormat"}},
        {"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1}},
                                   "fields": "gridProperties.frozenRowCount"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                                       "properties": {"pixelSize": 34}, "fields": "pixelSize"}},
    ]
    for i, w in enumerate([210, 95, 280, 80, 90, 430, 220, 200]):
        reqs.append({"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                                   "properties": {"pixelSize": w}, "fields": "pixelSize"}})
    reqs += [_cf(sid, 3, nrow, b, f, g) for b, (f, g) in BAND_COLORS.items()]
    sh.batch_update({"requests": reqs})


def write_how_to_use(sh):
    ws = _get_or_create(sh, "How to Use", 80, 3)
    lines = [
        [f"News Signals: how to use this sheet  (playbook: {CFG.PLAYBOOK_DATA.get('name', CFG.PLAYBOOK)})", ""],
        ["", ""],
        ["What it is", "Every morning the engine scans business news (RSS feeds and Google News searches) and lists companies showing a buying trigger: funding, IPO filing, M&A, a new CXO, hiring or expansion, a new plant, a contract win, and more. Newest signals are at the top of the Signals tab."],
        ["What it is not", "A verified lead list. Each row is a prompt to research. Open the Link and check the source before any outreach."],
        ["", ""],
        ["How to work it", "1. Filter by Trigger, Band or Company using a Filter view (Data > Filter views) so you do not change what others see."],
        ["", "2. Take a row: set Owner and Status, add Next Action and Notes. Those columns are never overwritten by the daily refresh."],
        ["", "3. Check Hot Accounts first. A company with two or more different triggers is the warmest call."],
        ["", "4. If a row is wrong or useless, set Status to Not Relevant and say why in Notes. That feedback tunes the engine."],
        ["", "Please do not delete, rename or reorder columns, and keep the header row. The refresh depends on them."],
        ["", ""],
        ["Band", "Meaning"],
    ]
    legend_start = len(lines)
    lines += [[b, BAND_MEANING[b]] for b in "ABCDX"]
    lines += [["", ""], ["Trigger", "Why now"]]
    trig_start = len(lines)
    lines += [[CFG.TRIGGER_LABELS[t], CFG.TRIGGER_PITCH[t]] for t in CFG.TRIGGERS]
    ws.clear()
    ws.resize(rows=len(lines) + 5, cols=2)
    ws.update(range_name="A1", values=lines, value_input_option="RAW")
    sid = ws.id
    reqs = _clear_rules(sh, sid) + [
        {"repeatCell": {"range": _rng(sid, 0, 2, 0, len(lines) + 5), "cell": {"userEnteredFormat": {
            "textFormat": {"fontFamily": "Arial", "fontSize": 10}, "verticalAlignment": "TOP", "wrapStrategy": "WRAP"}},
            "fields": "userEnteredFormat(textFormat,verticalAlignment,wrapStrategy)"}},
        {"repeatCell": {"range": _rng(sid, 0, 1, 0, 1), "cell": {"userEnteredFormat": {
            "textFormat": {"bold": True, "fontSize": 14, "fontFamily": "Arial", "foregroundColor": _rgb(NAVY)}}},
            "fields": "userEnteredFormat.textFormat"}},
        {"repeatCell": {"range": _rng(sid, 0, 1, 2, len(lines) + 5), "cell": {"userEnteredFormat": {
            "textFormat": {"bold": True, "fontFamily": "Arial", "fontSize": 10}}}, "fields": "userEnteredFormat.textFormat"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": 0, "endIndex": 1},
                                       "properties": {"pixelSize": 170}, "fields": "pixelSize"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": 1, "endIndex": 2},
                                       "properties": {"pixelSize": 760}, "fields": "pixelSize"}},
    ]
    for r0 in (legend_start - 1, trig_start - 1):
        reqs.append({"repeatCell": {"range": _rng(sid, 0, 2, r0, r0 + 1), "cell": {"userEnteredFormat": {
            "backgroundColor": _rgb(NAVY), "textFormat": {"foregroundColor": _rgb("FFFFFF"), "bold": True,
                                                           "fontFamily": "Arial", "fontSize": 10}}},
            "fields": "userEnteredFormat(backgroundColor,textFormat)"}})
    for i, b in enumerate("ABCDX"):
        f, g = BAND_COLORS[b]
        reqs.append({"repeatCell": {"range": _rng(sid, 0, 1, legend_start + i, legend_start + i + 1), "cell": {"userEnteredFormat": {
            "backgroundColor": _rgb(f), "textFormat": {"foregroundColor": _rgb(g), "bold": True}, "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"}})
    for i, t in enumerate(CFG.TRIGGERS):
        f, g = TRIGGER_COLORS[t]
        reqs.append({"repeatCell": {"range": _rng(sid, 0, 1, trig_start + i, trig_start + i + 1), "cell": {"userEnteredFormat": {
            "backgroundColor": _rgb(f), "textFormat": {"foregroundColor": _rgb(g), "bold": True}}},
            "fields": "userEnteredFormat(backgroundColor,textFormat)"}})
    sh.batch_update({"requests": reqs})


# ---------------------------------------------------------------- sync entry points

def _open(log):
    if not CFG.GSHEET_ID:
        log("Google Sheet sync skipped - GSHEET_ID is not set")
        return None, None
    import gspread
    if CFG.GSHEET_CREDENTIALS_JSON:
        gc = gspread.service_account_from_dict(json.loads(CFG.GSHEET_CREDENTIALS_JSON))
    else:
        creds_path = CFG.GSHEET_CREDENTIALS
        if not os.path.isabs(creds_path):
            creds_path = os.path.join(CFG.BASE_DIR, creds_path)
        if not os.path.exists(creds_path):
            log(f"Google Sheet sync skipped - no GSHEET_CREDENTIALS_JSON and no key file at {creds_path}")
            return None, None
        gc = gspread.service_account(filename=creds_path)
    sh = gc.open_by_key(CFG.GSHEET_ID)
    return sh, sh.get_worksheet_by_id(CFG.GSHEET_TAB_GID)


def _collect_team_edits(values):
    """From the sheet's current contents (any layout with a 'Signal ID' header), return
    {signal_id: {Status, Owner, Next Action, Notes}} for rows the team actually touched."""
    if not values:
        return {}
    h = values[0]
    if "Signal ID" not in h:
        return {}
    ix = {n: h.index(n) for n in ("Signal ID",) + TEAM_COLS if n in h}
    edits = {}
    for row in values[1:]:
        def cell(n):
            i = ix.get(n)
            return row[i].strip() if i is not None and i < len(row) else ""
        sid = cell("Signal ID")
        if not sid:
            continue
        status, notes = cell("Status"), cell("Notes")
        touched = (status not in ("", "New", "DO NOT PITCH") or cell("Owner") or cell("Next Action")
                   or (notes and not notes.startswith(ENGINE_NOTE_PREFIXES + ("BLOCKED:",))))
        if touched:
            edits[sid] = {"Status": status or "New", "Owner": cell("Owner"), "Next Action": cell("Next Action"),
                          "Notes": notes}
    return edits


def team_edited_ids(log=print):
    """Signal IDs the team has already worked in the live sheet (used to protect them on cleanup)."""
    try:
        sh, ws = _open(log)
        return set(_collect_team_edits(ws.get_all_values())) if ws else set()
    except Exception as e:
        log(f"Could not read team edits from the sheet: {type(e).__name__}: {e}")
        raise


def sync_signals(rows: list[dict], log, all_rows: bool = False, rebuild: bool = False) -> int:
    """Insert new rows at the top (newest first). rebuild=True clears the Signals tab and rewrites it
    from `rows`, re-applying any team edits found in the sheet. Never raises: a Sheets problem must
    not fail the run that already saved the workbook."""
    try:
        sh, ws = _open(log)
        if ws is None:
            return 0
        if ws.title != "Signals":
            ws.update_title("Signals")

        if rebuild:
            edits = _collect_team_edits(ws.get_all_values())
            for r in rows:
                e = edits.get(r.get("Signal ID"))
                if e:
                    r.update(e)
            ws.clear()
            ws.resize(rows=max(len(rows) + 500, 1000), cols=len(HEADERS))
            ws.update(range_name="A1", values=[HEADERS], value_input_option="RAW")
            log(f"Google Sheet rebuild: preserved team edits on {len(edits)} rows")

        headers = ws.row_values(1)
        if not headers and not ws.get_all_values():
            # Brand-new, empty sheet: lay down the header row once.
            ws.resize(rows=max(ws.row_count, 1000), cols=len(HEADERS))
            ws.update(range_name="A1", values=[HEADERS], value_input_option="RAW")
            headers = HEADERS
            log("Google Sheet: empty sheet initialised with the Signals header row")
        if headers != HEADERS:
            log("Google Sheet sync skipped - header row differs from the expected layout. "
                "Run: python run.py --sync-only --rebuild-sheet")
            return 0
        have = set(ws.col_values(HEADERS.index("Signal ID") + 1)[1:])

        cutoff = datetime.now() - timedelta(days=CFG.GSHEET_CATCHUP_DAYS)
        fresh = []
        for r in rows:
            sid = r.get("Signal ID")
            if not sid or sid in have:
                continue
            added = r.get("Date Added")
            if not (all_rows or rebuild) and isinstance(added, datetime) and added < cutoff:
                continue
            fresh.append(r)
        fresh.sort(key=_newest_first, reverse=True)

        added_n = 0
        if fresh:
            out = [_sheet_row(r) for r in fresh]
            # RAW, not USER_ENTERED: scraped headlines must never be parsed as formulas.
            for i in range(0, len(out), 500):
                ws.insert_rows(out[i:i + 500], row=2 + i, value_input_option="RAW")
            added_n = len(out)
            log(f"Google Sheet sync: added {added_n} rows at the top (newest first)")
        else:
            log("Google Sheet sync: nothing new to add")

        format_signals(sh, ws)
        write_hot_accounts(sh, rows)
        write_how_to_use(sh)
        return added_n
    except Exception as e:
        log(f"Google Sheet sync FAILED (workbook is saved; will retry next run): {type(e).__name__}: {e}")
        return 0
