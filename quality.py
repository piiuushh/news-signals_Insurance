"""
News Signals - quality.py
Pure functions that decide whether a headline is a usable signal: clean the
title, find the subject company, and reject noise. Everything here errs on the
side of dropping a row - a sales team trusts a short list, not a long one.
"""

import html
import re

import config as CFG

_PUB_SUFFIX = re.compile(r"\s[-–—|]\s([^-–—|]{2,60})$")
_CONNECT = {"of", "and", "&", "the", "for", "de", "du", "la", "von", "van", "bin"}

_VERBS = (
    r"to acquire|to buy|to merge with|to raise|to hire|to expand|to open|to launch|to invest|to set up|"
    r"plans to|in talks|sets? up|setting up|takes over|steps down|gears up|"
    r"raises?|raised|secures?|secured|bags?|nets?|gets?|files?|filed|acquires?|acquired|acquiring|buys?|bought|"
    r"appoints?|appointed|names?|named|elevates?|elevated|promotes?|promoted|hires?|hired|picks?|wins?|won|"
    r"awarded|plans?|launches|launched|opens?|opened|inks|completes|completed|signs|merges?|announces?|"
    r"expands?|expanding|invests?|receives?|reports?|faces?|shelves|confirms|discloses|calls|moots|joins|"
    r"returns|resigns?|quits|exits|approves?|considering|mulls?|eyes|targets|commissions|clinches|lands|suffers|hit by|struck by|reels"
)
_SUBJ_SPLIT = re.compile(r"\s(?:" + _VERBS + r")\b", re.I)
_DESCRIPTORS = re.compile(
    r"\b(?:startup|start-up|parent|maker|makers|provider|brand|platform|firm|giant|major|unicorn|soonicorn|"
    r"lender|fintech|edtech|healthtech|manufacturer|company|conglomerate|operator|developer|player|arm|"
    r"subsidiary|retailer|chain)\s+",
    re.I,
)
_PREFIX = re.compile(r"^(?:india[’']?s|india-based|[A-Za-z]+-based|[A-Za-z]+-bound|state-owned|state-run|listed|former|homegrown)\s+", re.I)
_BACKED = re.compile(r"^.*?-backed\s+", re.I)
_LABEL = re.compile(r"^(?:upcoming ipo|ipo (?:alert|news|watch|update)|[\w ]{0,20}news|exclusive|breaking(?: news)?|watch|just in|top story|stock (?:alert|watch)|ipo)\s*[:|]\s*", re.I)
_TRAIL = re.compile(r"\s+(?:ipo|fpo|drhp|to|in|and|for|is|are|will|set|may|likely|now|amid|after|says|said)$", re.I)

_APPOINT = re.compile(
    r"\b(appoint\w*|named|names|elevat\w*|promot\w*|joins?|takes? over|steps? down|resign\w*|quits?|exits?|"
    r"picks?|hires?|inducts?|returns?|moves? to|new)\b", re.I)
_ROLE = {
    "LEADERSHIP_HR": re.compile(r"\bchro\b|chief human resources|chief people officer|\bcpo\b|head of (hr|human resources|people)|\bhr head\b", re.I),
    "LEADERSHIP_FIN": re.compile(r"\bcfo\b|chief financial officer|head of finance|finance head", re.I),
    "LEADERSHIP_RISK": re.compile(r"chief risk officer|\bcro\b|general counsel|chief legal officer|head of (risk|legal|ehs|compliance)", re.I),
}
_JOINS = re.compile(r"\b(?i:joins|returns to|moves to|appointed to|elevated to)\s+((?:[A-Z][\w&.\-]*\s+){0,4}[A-Z][\w&.\-]*)\s+(?i:as)\b")
_ROLE_CUT = re.compile(r"\s(?:CFO|CHRO|CRO|CPO|CEO|MD|Chief|Director)\b.*$")
_ROLE_OF_COMPANY = re.compile(
    r"\b(?:CFO|CHRO|CRO|CPO|Chief [A-Za-z ]{3,30} Officer|General Counsel)\b[,]?\s+(?:of|at)\s+"
    r"([A-Z][A-Za-z0-9&.\-]*(?:\s+[A-Z][A-Za-z0-9&.\-]*){0,4})")

_INCIDENT_TERMS = re.compile(r"\bfire\b|\bblast\b|explosion|data breach|ransomware|cyber ?attack|\bbreach\b", re.I)
_INCIDENT_CONTEXT = re.compile(
    r"factory|plant|\bunit\b|warehouse|godown|refinery|\bmill\b|facility|company|\bltd\b|limited|"
    r"\bbank\b|hospital|showroom|\bmall\b|tower|building|\bport\b|depot|servers?|systems?|customers?|data|"
    r"\bit\b|network|chemical|pharma|industr", re.I)
_GULF = re.compile(r"gulf|\buae\b|saudi|bahrain|\boman\b|qatar|kuwait|\barab|delegation|cooperation council|emirates|abu dhabi|dubai", re.I)
_GCC_CONTEXT = re.compile(r"capability|captive|india|\bcentre\b|\bcenter\b|\bhub\b|\boffice\b", re.I)
_IPO_WORD = re.compile(r"\bipo\b|drhp|\brhp\b|prospectus|public issue|draft papers|\bfpo\b", re.I)
_AT_COMPANY = re.compile(
    r"\b(?:at|in|of)\s+((?:[A-Z][\w&.\-]*\s+){0,4}(?:Ltd|Limited|Industries|Chemicals|Pharma|Pharmaceuticals|Steel|Cements?|"
    r"Refinery|Motors|Power|Energy|Technologies|Foods|Textiles|Bank|Finance))\b")
_HIRING_OK = re.compile(r"\bhir\w*|recruit\w*|\bjobs\b|employees|headcount|workforce|\boffice\b", re.I)

_AMOUNT = re.compile(
    r"(?P<cur>₹|rs\.?|inr|us\$|\$|usd)?\s?(?P<num>\d[\d,]*(?:\.\d+)?)\s?"
    r"(?P<unit>lakh crore|crore|cr\b|lakh|million|mn\b|billion|bn\b)",
    re.I,
)
_USD_TO_CRORE_PER_MN = 8.8


def clean_title(title: str) -> tuple[str, str]:
    """Unescape HTML, drop the trailing ' - Publisher' that Google News adds.
    Returns (clean_title, publisher)."""
    t = re.sub(r"\s+", " ", html.unescape(title or "")).strip()
    pub = ""
    for _ in range(2):
        m = _PUB_SUFFIX.search(t)
        if not m:
            break
        if not pub:
            pub = m.group(1).strip()
        t = t[: m.start()].strip()
    return t, pub


def is_noise(title: str, publisher: str, source_name: str) -> bool:
    if CFG.NOISE_TITLE.search(title):
        return True
    src = f"{publisher} {source_name}".lower()
    return any(b in src for b in CFG.BLOCKED_SOURCES)


def trigger_ok(trigger: str, title: str) -> bool:
    """The trigger's own keywords must appear in the TITLE, plus trigger-specific sanity checks."""
    pats = CFG._COMPILED_PATTERNS.get(trigger, [])
    low = title.lower()
    if not any(p.search(low) for p in pats):
        return False
    if trigger.startswith("LEADERSHIP_"):
        return bool(_ROLE[trigger].search(title)) and bool(_APPOINT.search(title))
    if trigger == "IPO_DRHP":
        return bool(_IPO_WORD.search(title))
    if trigger == "INCIDENT":
        return bool(_INCIDENT_TERMS.search(title)) and bool(_INCIDENT_CONTEXT.search(title))
    if trigger == "GCC_SETUP":
        return not _GULF.search(title) and bool(_GCC_CONTEXT.search(title))
    if trigger == "HIRING_EXPANSION":
        return bool(_HIRING_OK.search(title))
    return True


def _clean_subject(s: str) -> str:
    s = _LABEL.sub("", s.strip())
    if "|" in s:
        s = s.split("|")[-1].strip()
    if ":" in s:
        before, after = s.rsplit(":", 1)
        s = before if re.search(r"\b(?:ipo|drhp|fpo)$", before.strip(), re.I) else after
    s = _BACKED.sub("", s.strip())
    s = re.split(r"\s(?:who|which|that|whose|amid|after|as|with)\s|,\s|;|\s[-–]\s|\(", s, maxsplit=1)[0].strip()
    s = re.split(r"[’']s\s+(?=.*[\d₹$])", s, maxsplit=1)[0].strip()
    for _ in range(3):
        n = _PREFIX.sub("", s)
        if n == s:
            break
        s = n
    parts = _DESCRIPTORS.split(s)
    if len(parts) > 1:
        tail = parts[-1].strip()
        if tail.split(" ")[0].lower() in _CONNECT:
            tail = parts[0].strip()
        if tail[:1].isupper() and len(tail) >= 3:
            s = tail
    for _ in range(3):
        n = _TRAIL.sub("", s).strip()
        if n == s:
            break
        s = n
    s = re.sub(r"[’']s?$", "", s).strip(" ,.-:;'\"")
    return s


def valid_entity(name: str) -> bool:
    n = (name or "").strip()
    if not (3 <= len(n) <= 60):
        return False
    toks = n.split()
    if len(toks) > 6:
        return False
    for i, t in enumerate(toks):
        if i > 0 and t.lower() in _CONNECT:
            continue
        if not (t[0].isupper() or t[0].isdigit()):
            return False
    low = n.lower()
    if low in CFG.JUNK_ENTITIES or toks[0].lower() in _CONNECT:
        return False
    if re.search(r"[₹$%]|\b(?:rs|inr|crore|lakh|million|billion)\b", low):
        return False
    if all(t.lower() in CFG.JUNK_ENTITIES or t.lower() in _CONNECT for t in toks):
        return False
    if toks[0].lower() in CFG.LEADING_STOPWORDS:
        return False
    if re.fullmatch(r"[\d\W]+", n):
        return False
    return True


def extract_subject(title: str, trigger: str) -> str:
    """The company a headline is about: the text before the first action verb."""
    if trigger.startswith("LEADERSHIP_"):
        for rx in (_JOINS, _ROLE_OF_COMPANY):
            m = rx.search(title)
            if m and valid_entity(_clean_subject(m.group(1))):
                return _clean_subject(m.group(1))
        m = _ROLE_OF_COMPANY.search(title)
        if m and valid_entity(_clean_subject(m.group(1))):
            return _clean_subject(m.group(1))
    if trigger == "INCIDENT":
        m = _AT_COMPANY.search(title)
        if m and valid_entity(_clean_subject(m.group(1))):
            return _clean_subject(m.group(1))
    m = _SUBJ_SPLIT.search(title)
    if not m:
        return ""
    cand = _clean_subject(title[: m.start()])
    if trigger.startswith("LEADERSHIP_"):
        cand = _ROLE_CUT.sub("", cand).strip()
    return cand if valid_entity(cand) else ""


def india_ok(text: str, publisher: str, source_name: str, entity: str, matched: bool, trigger: str = "") -> bool:
    if CFG.REGION_GATE == "OFF":
        return True
    if matched or CFG.INDIA_MARKERS.search(text):
        return True
    if entity.lower() in CFG.GLOBAL_BRANDS or CFG.FOREIGN_FORM.search(entity):
        return False
    src = f"{publisher} {source_name}".lower()
    if not any(h in src for h in CFG.INDIA_SOURCE_HINTS):
        return False
    return trigger.startswith("LEADERSHIP_") or bool(CFG.CORP_WORDS.search(entity))


def extract_amount(text: str) -> tuple[str, float]:
    """First money figure in a headline. Returns (display, value_in_rupee_crore) or ('', 0)."""
    m = _AMOUNT.search(text or "")
    if not m:
        return "", 0.0
    cur = (m.group("cur") or "").lower()
    unit = m.group("unit").lower().rstrip(".")
    if not cur and unit in ("million", "mn", "billion", "bn"):
        return "", 0.0
    try:
        num = float(m.group("num").replace(",", ""))
    except ValueError:
        return "", 0.0
    usd = cur in ("$", "us$", "usd")
    if unit == "lakh crore":
        crore = num * 100000
    elif unit in ("crore", "cr"):
        crore = num
    elif unit == "lakh":
        crore = num / 100
    elif unit in ("million", "mn"):
        crore = num * _USD_TO_CRORE_PER_MN
    else:
        crore = num * _USD_TO_CRORE_PER_MN * 1000
    short = {"crore": "Cr", "cr": "Cr", "lakh crore": "Lakh Cr", "lakh": "Lakh", "million": "Mn", "mn": "Mn",
             "billion": "Bn", "bn": "Bn"}[unit]
    sym = "$" if usd else "₹"
    return f"{sym}{m.group('num')} {short}", crore
