"""
News Signals - fetch.py
Pulls every active Feeds-tab RSS source and every active Queries-tab Google
News search, and returns a flat list of raw items. Network calls only live
here — everything downstream is pure/testable without a connection.
"""

import time
import urllib.parse
from dataclasses import dataclass, field

import feedparser
import requests

import config as CFG
from util import canonical_url, parse_pubdate


@dataclass
class Target:
    id: str
    name: str
    url: str
    authority: str
    kind: str            # "feed" | "query"
    trigger_hint: str = ""  # set for query targets - the trigger type the query was built for


@dataclass
class RawItem:
    title: str
    link: str
    published: "object"       # datetime or None
    snippet: str
    source_id: str
    source_name: str
    authority: str
    trigger_hint: str = ""


def build_targets(feed_rows: list[dict], query_rows: list[dict]) -> list[Target]:
    targets: list[Target] = []
    for r in feed_rows:
        if str(r.get("Active", True)).strip().upper() == "FALSE":
            continue
        url = str(r.get("URL") or "").strip()
        if not url:
            continue
        targets.append(Target(
            id=str(r.get("Feed ID") or ""), name=str(r.get("Name") or url),
            url=url, authority=str(r.get("Authority") or "B"), kind="feed",
        ))
    for r in query_rows:
        if str(r.get("Active", True)).strip().upper() == "FALSE":
            continue
        q = str(r.get("Google News Query") or "").strip()
        if not q:
            continue
        window = str(r.get("Window") or "2d")
        full_q = f"{q} when:{window}"
        url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(full_q) + "&" + urllib.parse.urlencode(CFG.NEWS_LOCALE)
        trigger = str(r.get("Trigger Type") or "")
        targets.append(Target(
            id=str(r.get("Query ID") or ""), name=f"GNews/{trigger}",
            url=url, authority=str(r.get("Authority") or "C"), kind="query",
            trigger_hint=trigger,
        ))
    return targets


def fetch_one(target: Target) -> tuple[list[RawItem], str, int]:
    """Returns (items, status_string, http_code_or_0)."""
    status = ""
    code = 0
    for attempt in range(CFG.HTTP_RETRIES):
        try:
            resp = requests.get(
                target.url,
                headers={"User-Agent": CFG.USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"},
                timeout=CFG.HTTP_TIMEOUT_S,
            )
            code = resp.status_code
            if code == 429 or code >= 500:
                time.sleep(1.5 * (attempt + 1))
                continue
            if code != 200:
                status = f"HTTP {code}"
                return [], status, code
            parsed = feedparser.parse(resp.content)
            if parsed.bozo and not parsed.entries:
                status = f"PARSE_ERROR: {getattr(parsed, 'bozo_exception', '')}"
                return [], status, code
            items = []
            for e in parsed.entries:
                title = getattr(e, "title", "") or ""
                link = getattr(e, "link", "") or ""
                if not title and not link:
                    continue
                published = parse_pubdate(getattr(e, "published_parsed", None) or getattr(e, "updated_parsed", None))
                snippet = getattr(e, "summary", "") or ""
                source_name = target.name
                if hasattr(e, "source") and getattr(e.source, "title", None):
                    source_name = e.source.title
                items.append(RawItem(
                    title=title.strip(), link=canonical_url(link),
                    published=published, snippet=snippet[:600],
                    source_id=target.id, source_name=source_name,
                    authority=target.authority, trigger_hint=target.trigger_hint,
                ))
            status = "OK"
            return items, status, code
        except requests.exceptions.RequestException as e:
            status = f"NETWORK_ERROR: {e}"
            time.sleep(1.0 * (attempt + 1))
            continue
    return [], status or "FAILED", code


def fetch_all(targets: list[Target]) -> tuple[list[RawItem], dict[str, dict]]:
    """Sequential with a politeness delay, so a run stays well inside publishers' rate limits.
    Returns (all_items, feed_status_by_id) where feed_status only covers kind='feed'."""
    all_items: list[RawItem] = []
    feed_status: dict[str, dict] = {}
    for t in targets:
        items, status, code = fetch_one(t)
        all_items.extend(items)
        if t.kind == "feed":
            feed_status[t.id] = {"status": status, "code": code, "count": len(items)}
        time.sleep(CFG.REQUEST_DELAY_S)
    return all_items, feed_status
