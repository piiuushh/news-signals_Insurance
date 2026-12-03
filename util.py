"""
News Signals - util.py
Pure functions, no I/O. Shared by classify.py, entity.py, dedupe.py, score.py.
"""

import hashlib
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import config as CFG


def sha_id(*parts: str, length: int = 16) -> str:
    h = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return h[:length]


def canonical_url(url: str) -> str:
    """Strip tracking params, AMP suffixes, fragments, trailing slashes."""
    if not url:
        return ""
    url = url.split("#")[0]
    if "?" in url:
        base, query = url.split("?", 1)
    else:
        base, query = url, ""
    base = re.sub(r"/amp/?$", "", base, flags=re.I)
    base = re.sub(r"\.amp$", "", base, flags=re.I)
    base = base.rstrip("/")
    if query:
        kept = [
            kv for kv in query.split("&")
            if kv.split("=")[0].lower() and not re.match(
                r"^(utm_|fbclid|gclid|ref$|referrer|src$|cmpid|mc_cid|mc_eid|oc$|ncid)",
                kv.split("=")[0].lower(),
            )
        ]
        if kept:
            base += "?" + "&".join(kept)
    return base


def normalise_title(title: str) -> str:
    """Lowercase, strip trailing ' - Publisher', strip punctuation, collapse whitespace."""
    t = title or ""
    t = re.sub(r"\s+[-\u2013\u2014|]\s+[^-\u2013\u2014|]{2,40}$", "", t)  # trailing " - Publisher"
    t = t.lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def shingles(text: str, n: int = 3) -> set:
    words = [w for w in (text or "").split(" ") if w]
    if len(words) < n:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a) + len(b) - inter
    return inter / union if union else 0.0


def norm_entity(name: str) -> str:
    """Normalise a company name for lookup: lowercase, strip punctuation and
    legal suffixes from the end only. Deliberately keeps Technologies/Services/
    Solutions - stripping them merges distinct companies."""
    s = (name or "").lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    changed = True
    while changed:
        changed = False
        for suf in CFG.SUFFIXES:
            if s.endswith(" " + suf):
                s = s[: -(len(suf) + 1)].strip()
                changed = True
    return s


def redact_pii(text: str) -> str:
    out = text or ""
    for pat in CFG.PII_PATTERNS:
        out = pat.sub("[redacted]", out)
    return out


def parse_pubdate(value) -> "datetime | None":
    """Accept a struct_time (feedparser), an RFC822 string, or None."""
    if value is None:
        return None
    try:
        if hasattr(value, "tm_year"):
            import calendar
            return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
        if isinstance(value, str) and value.strip():
            return parsedate_to_datetime(value)
    except Exception:
        return None
    return None


def days_between(a: datetime, b: datetime) -> float:
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    if b.tzinfo is None:
        b = b.replace(tzinfo=timezone.utc)
    return abs((a - b).total_seconds()) / 86400.0


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
