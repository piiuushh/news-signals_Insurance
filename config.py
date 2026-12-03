"""
News Signals - config.py
Every tunable constant lives here. What a trigger *means* for your sales motion
(offer, buyer, talking point) lives in a playbook JSON under playbooks/, so the
same engine serves any B2B team without code changes.
"""

import json
import os
import re

VERSION = "2.0.0"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# Run settings. Anything secret or deployment-specific comes from the environment.
# ---------------------------------------------------------------------------

DEFAULT_WORKBOOK = os.environ.get("SIGNALS_STATE_FILE", os.path.join(BASE_DIR, "data", "signals_state.xlsx"))
RAW_RETENTION_DAYS = 45                 # Raw tab rows older than this are dropped each run
SIGNAL_DEDUPE_DAYS = 30                 # suppress a repeat (entity, trigger) within this window

GSHEET_ID = os.environ.get("GSHEET_ID", "")                    # target Google Sheet; empty = no sync
GSHEET_TAB_GID = int(os.environ.get("GSHEET_TAB_GID", "0"))    # tab (gid in the URL) that receives Signals
GSHEET_CREDENTIALS = os.environ.get("GSHEET_CREDENTIALS", "service_account.json")  # key file path
GSHEET_CREDENTIALS_JSON = os.environ.get("GSHEET_CREDENTIALS_JSON", "")            # or the key itself (CI)
GSHEET_CATCHUP_DAYS = 7                 # if a sync fails, rows from the last N days are retried next run

PLAYBOOK = os.environ.get("SIGNALS_PLAYBOOK", "general")       # playbooks/<name>.json
REGION_GATE = os.environ.get("SIGNALS_REGION_GATE", "IN").upper()  # "IN" = India-relevance filter, "OFF" = none
NEWS_LOCALE = dict(hl="en-IN", gl="IN", ceid="IN:en")         # Google News edition for query feeds

DEDUPE_WINDOW_HOURS = 72                # near-duplicate clustering window
JACCARD_THRESHOLD = 0.55                # 3-shingle title similarity to treat as the same story
WORD_JACCARD_THRESHOLD = 0.7            # content-word (stopwords stripped) Jaccard fallback
HTTP_TIMEOUT_S = 15
HTTP_RETRIES = 3
REQUEST_DELAY_S = 0.4                   # politeness delay between HTTP requests
USER_AGENT = "Mozilla/5.0 (compatible; NewsSignals/2.0; news research bot)"

# ---------------------------------------------------------------------------
# Trigger taxonomy: base weight 1-10 per event type. STARTING POINTS -
# back-test against closed-won accounts and retune.
# ---------------------------------------------------------------------------

TRIGGER_WEIGHTS = {
    "IPO_DRHP": 9, "FUNDING": 8, "MA": 9, "LEADERSHIP_HR": 8, "LEADERSHIP_FIN": 8,
    "LEADERSHIP_RISK": 7, "HIRING_EXPANSION": 7, "CAPEX_PROJECT": 8, "TENDER_WIN": 7,
    "INCIDENT": 6, "REGULATORY": 6, "GCC_SETUP": 8, "RESTRUCTURING": 4,
}


def load_playbook(name: str) -> dict:
    path = name if name.endswith(".json") else os.path.join(BASE_DIR, "playbooks", f"{name}.json")
    with open(path, encoding="utf-8") as f:
        pb = json.load(f)
    missing = set(TRIGGER_WEIGHTS) - set(pb.get("triggers", {}))
    if missing:
        raise ValueError(f"playbook {path} is missing triggers: {sorted(missing)}")
    return pb


PLAYBOOK_DATA = load_playbook(PLAYBOOK)
TRIGGERS = {
    t: dict(w=w, products=PLAYBOOK_DATA["triggers"][t]["offer"], entry=PLAYBOOK_DATA["triggers"][t]["buyer"])
    for t, w in TRIGGER_WEIGHTS.items()
}

AUTHORITY_MULT = {"A": 1.0, "B": 0.85, "C": 0.7}
RECENCY_HALFLIFE_DAYS = 14
RECENCY_FLOOR = 0.3

BANDS = [
    (75, "A", "Act this week"),
    (60, "B", "Act this month"),
    (40, "C", "Nurture"),
    (0,  "D", "Thin data - verify entity and source first"),
]

# ---------------------------------------------------------------------------
# Rule-based classifier: keyword patterns per trigger type.
# Used (a) as the PRIMARY signal for generic RSS feed items, and
# (b) as a confirming check for Google-News-query items, which already carry
#     a trigger type from the query itself.
# Patterns are lowercase, matched against lowercase title+snippet.
# ---------------------------------------------------------------------------

TRIGGER_PATTERNS = {
    "IPO_DRHP": [
        r"\bdrhp\b", r"red herring prospectus", r"files for (an )?ipo",
        r"\bipo\b.*(files|filing|filed)", r"public issue", r"\brhp\b",
        r"draft (red herring|papers)", r"sebi (nod|approval|go-ahead)", r"\bipo\b",
    ],
    "FUNDING": [
        r"raises? \$?\d", r"funding round", r"series [a-e]\b", r"\bfunding\b",
        r"\bvaluation\b", r"secures? \$?\d", r"investment (of|worth)",
        r"\braise[sd]?\b.{0,40}(crore|\bcr\b|million|\bmn\b|billion|\bbn\b|\$|₹|\brs\b)",
        r"\bnets?\b.{0,20}(\$|₹|\brs\b|million|\bmn\b)", r"pre-?seed|seed round",
    ],
    "MA": [
        r"\bacqui(res|red|ring|re)\b", r"\bmerger\b", r"stake sale",
        r"\bacquisition\b", r"buys? (a |majority )?stake", r"to merge with",
        r"\btakeover\b", r"\bdemerger\b", r"\bbuys\b.{0,40}(crore|\bcr\b|million|\bmn\b|₹|\brs\b)",
    ],
    "LEADERSHIP_HR": [
        r"\bchro\b", r"chief human resources", r"chief people officer", r"\bcpo\b",
    ],
    "LEADERSHIP_FIN": [
        r"\bcfo\b", r"chief financial officer",
    ],
    "LEADERSHIP_RISK": [
        r"chief risk officer", r"\bcro\b", r"general counsel", r"chief legal officer",
        r"head of (risk|legal|ehs|compliance)",
    ],
    "HIRING_EXPANSION": [
        r"to hire \d", r"new office", r"expands? headcount", r"hiring spree",
        r"plans to hire", r"adds? \d+.{0,15}(jobs|employees|headcount)",
        r"\bto hire\b", r"\bhiring\b", r"recruit(s|ing|ment drive)", r"creat\w+ .{0,25}\bjobs\b",
    ],
    "CAPEX_PROJECT": [
        r"new plant", r"greenfield", r"\bcapex\b", r"manufacturing facility",
        r"crore.{0,20}(plant|facility|project)", r"new (factory|unit)",
        r"(set|setting) up .{0,70}(plant|facility|factory|unit|line)",
        r"to invest .{0,25}(crore|\bcr\b|billion|\bbn\b|₹|\brs\b|\$)", r"manufacturing (plant|unit)",
    ],
    "TENDER_WIN": [
        r"wins order", r"bags (the )?contract", r"awarded (the )?contract",
        r"\bl1 bidder\b", r"lowest bidder", r"wins (the )?tender",
        r"(secures?|bags?|wins?|receives?) .{0,30}\b(orders?|contracts?)\b",
    ],
    "INCIDENT": [
        r"\bfire\b", r"data breach", r"ransomware", r"\bexplosion\b",
        r"cyber ?attack", r"factory (fire|blast)", r"\bblast\b",
    ],
    "REGULATORY": [
        r"sebi (order|probe|penalty)", r"show cause notice", r"penalty imposed",
        r"class action", r"regulatory action", r"\bfined\b", r"non-?compliance",
        r"\bpenalt(y|ies)\b", r"sebi (bars|bans|orders)",
    ],
    "GCC_SETUP": [
        r"global capability centre", r"\bgccs?\b", r"captive (centre|center)",
        r"global capability center",
    ],
    "RESTRUCTURING": [
        r"\blayoffs?\b", r"restructuring", r"job cuts", r"lays off",
    ],
}
_COMPILED_PATTERNS = {t: [re.compile(p) for p in ps] for t, ps in TRIGGER_PATTERNS.items()}

# Filler/structural words stripped only for the word-Jaccard dedupe measure -
# "X appoints Y as Z" vs "Y named Z at X" should read as near-identical.
DEDUPE_STOPWORDS = {
    "as", "at", "in", "on", "of", "to", "for", "from", "by", "the", "a", "an",
    "and", "is", "was", "named", "appoints", "appointed", "joins", "elevated",
    "new", "india", "s",
}

# Words that must never reach a role field even though they look like titles
ROLE_KEYWORDS = [
    "Chief Financial Officer", "CFO", "Chief Human Resources Officer", "CHRO",
    "Chief People Officer", "CPO", "Chief Risk Officer", "CRO",
    "General Counsel", "Head of Risk", "Head of Legal", "Head of EHS",
    "Head of Compliance", "Chief Legal Officer", "Chief Executive Officer", "CEO",
]

EXTERNAL_HIRE_PATTERNS = [
    re.compile(r"joins? from"), re.compile(r"hired from"),
    re.compile(r"previously (was |served as )?.*? at"), re.compile(r"moves? from"),
]
INTERNAL_MOVE_PATTERNS = [
    re.compile(r"\belevated\b"), re.compile(r"\bpromoted\b"), re.compile(r"internal promotion"),
]

# Stopwords excluded from the capitalised-phrase fallback for company extraction
LEADING_STOPWORDS = {
    "the", "a", "an", "this", "after", "in", "on", "with", "as", "for",
    "india", "how", "why", "what", "why", "amid", "new", "top", "why",
}

# ---------------------------------------------------------------------------
# Quality gate (quality.py). Anything failing these is dropped, not published.
# ---------------------------------------------------------------------------

# Headlines that are market chatter, listicles or content-farm pages, never a trigger.
NOISE_TITLE = re.compile(
    r"share price|stocks? to (buy|watch)|target price|\bgmp\b|subscription status|allotment status|"
    r"listing (gains?|day)|board meeting|top gainers|top losers|\bsensex\b|\bnifty\b|stock market|"
    r"plant setup in|project report|market size|market (report|research|share)|cost and revenue|"
    r"business plan|\bhow to\b|\bwhat is\b|\bwhy\b|webinar|conclave|summit|\bawards?\b|campus (placement|pay|hiring|recruit\w*)|"
    r"championship|\btips\b|box office|\bipl\b|cricket|horoscope|gold rate|petrol price|"
    r"jobless|unemployment|h-?1b|\bvisa\b|opens? fire|under fire|fire chief|firing|gunmen|"
    r"ceasefire|fire sale|fire in (his|her|their)|missile|\bwhistleblower\b|"
    r"\bq[1-4]\b|\bresults?\b|\bprofit\b|net sales|\bearnings\b|\bpodcast\b|\bopinion\b|\bexplained\b|"
    r"acquires? [\d.,]+ ?(lakh |crore )?(equity )?shares|shares worth|bulk deal|block deal|\bshares? (fall|rise|jump|surge|slip|gain|drop)\w*|"
    r"recovery (certificate|proceedings)|notice of demat|\bdelisting\b|^\d+ (best|top|ways|things|reasons)",
    re.I,
)

# Pure content-farm / stock-tip outlets (matched as lowercase substring of the publisher).
BLOCKED_SOURCES = [
    "imarc", "konsulteer", "latestly", "tipranks", "gurufocus", "sahi", "equitybulls",
    "marketscreener", "curly tales", "auto india daily", "stocktwits", "investing.com",
]

# Words/phrases that are never a company name.
JUNK_ENTITIES = {
    "indian", "indians", "india", "americans", "stocks", "stock", "report", "reports", "business news",
    "govt", "government", "year", "years", "months", "month", "oil", "defence", "premium", "deadly",
    "council", "mounting", "unknown", "french", "german", "chinese", "russian", "american", "british",
    "ind as", "sensex", "nifty", "markets", "market", "india inc", "company commander", "breaking",
    "exclusive", "update", "updates", "live", "today", "this", "these", "that", "why", "how", "what",
    "who", "companies", "company", "firms", "startups", "startup", "brands", "investors",
    "business standard", "economic times", "times of india", "moneycontrol", "livemint", "mint",
    "the economic times", "the times of india", "reuters", "bloomberg", "pti", "ani",
    "sebi", "rbi", "irdai", "nclt", "supreme court", "high court", "ministry", "centre", "union",
    # places
    "delhi", "mumbai", "bengaluru", "bangalore", "hyderabad", "chennai", "kolkata", "pune", "ahmedabad",
    "gujarat", "maharashtra", "karnataka", "kerala", "punjab", "haryana", "rajasthan", "bihar", "odisha",
    "assam", "goa", "tamil nadu", "telangana", "uttar pradesh", "madhya pradesh", "west bengal",
    "ganga", "navi mumbai", "abu dhabi", "dubai", "sydney", "london", "new york", "singapore", "italy",
    "france", "germany", "china", "japan", "australia", "canada", "russia", "ukraine", "pakistan",
    "nepal", "bangladesh", "sri lanka", "usa", "us", "uk", "uae", "europe", "asia", "africa",
    "himachals nalagarh", "nalagarh", "chhatral", "mainpuri", "iit", "iim", "nit",
}

# At least one of these in the headline (or a known account) is needed to treat news as India-relevant.
INDIA_MARKERS = re.compile(
    r"\bindia\b|\bindian\b|\bbharat\b|₹|\brs\.? ?\d|\binr\b|\bcrores?\b|\bcr\b|\blakhs?\b|\bsebi\b|"
    r"\bnse\b|\bbse\b|\brbi\b|\birdai\b|\bnclt\b|\bmca\b|\bgst\b|\bmumbai\b|\bdelhi\b|\bbengaluru\b|"
    r"\bbangalore\b|\bhyderabad\b|\bchennai\b|\bpune\b|\bkolkata\b|\bgurugram\b|\bgurgaon\b|\bnoida\b|"
    r"\bahmedabad\b|\bgujarat\b|\bmaharashtra\b|\bkarnataka\b|\btamil nadu\b|\btelangana\b|\bkerala\b|"
    r"\brajasthan\b|\buttar pradesh\b|\bodisha\b|\bandhra\b|\bjaipur\b|\blucknow\b|\bkochi\b|"
    r"\bcoimbatore\b|\bnagpur\b|\bindore\b|\bsurat\b|\bchandigarh\b|\bharyana\b|\bpunjab\b|\bbihar\b",
    re.I,
)
# Publisher names that are Indian outlets: enough to accept a headline that has a clearly corporate name.
INDIA_SOURCE_HINTS = [
    "india", "economic times", "times of india", "mint", "business standard", "businessline", "the hindu",
    "free press", "inc42", "hrtoday", "people matters", "hrworld", "upturn", "moneycontrol", "ndtv",
    "bw ", "cnbc", "rediff", "tribune", "hindustan", "financial express", "kalkine", "scanx", "adgully",
    "dd news", "news18", "zee", "first india", "bharat", "newsbytes", "startup", "siliconindia", "yourstory",
    "entrackr", "et ", "et-", "etn", "pib", "sebi", "indiatimes", "mediabrief", "prop news", "marksmen",
    "katha", "dq", "investywise", "oneindia", "livelaw", "firstpost", "outlook business", "construction week",
]
CORP_WORDS = re.compile(
    r"\b(limited|ltd|pvt|private|industries|technologies|technology|tech|services|solutions|bank|finance|"
    r"financial|capital|group|pharma|pharmaceuticals|motors|energy|power|infra|infrastructure|systems|labs|"
    r"foods|retail|airlines|telecom|cements?|steel|chemicals|insurance|holdings|enterprises|healthcare|"
    r"hospitals?|logistics|media|networks|ventures|realty|estates|projects|renewables|global|software|"
    r"consulting|electric|electronics|motors|auto|automotive|textiles|sugar|paper|oil|gas|petroleum|mining)\b",
    re.I,
)

# Foreign legal forms and global brands: not accepted on the strength of an Indian outlet alone.
FOREIGN_FORM = re.compile(r"\b(inc\.?|nl|llc|plc|gmbh|ag|sa|pty|corp\.?|co\.|bv|nv|ab|oyj|s\.?p\.?a)$", re.I)
GLOBAL_BRANDS = {
    "pinterest", "amazon", "google", "alphabet", "microsoft", "meta", "apple", "openai", "tesla",
    "nvidia", "netflix", "uber", "walmart", "oracle", "ibm", "cisco", "intel", "salesforce", "adobe", "paypal",
    "jack henry", "disney", "boeing", "airbus", "toyota", "samsung", "sony", "bmw", "volkswagen", "nestle",
}

# Display labels for the team-facing sheet.
TRIGGER_LABELS = {
    "IPO_DRHP": "IPO / DRHP", "FUNDING": "Funding", "MA": "M&A", "LEADERSHIP_HR": "New HR Head",
    "LEADERSHIP_FIN": "New CFO", "LEADERSHIP_RISK": "New Risk / Legal Head",
    "HIRING_EXPANSION": "Hiring / Expansion", "CAPEX_PROJECT": "Capex / New Plant",
    "TENDER_WIN": "Order / Tender Win", "INCIDENT": "Incident", "REGULATORY": "Regulatory",
    "GCC_SETUP": "GCC Setup", "RESTRUCTURING": "Restructuring",
}
TRIGGER_PITCH = {t: PLAYBOOK_DATA["triggers"][t]["why_now"] for t in TRIGGER_WEIGHTS}

# ---------------------------------------------------------------------------
# Entity normalisation: legal suffixes stripped from the END only.
# Deliberately conservative - Technologies/Services/Solutions are KEPT because
# stripping them merges distinct companies.
# ---------------------------------------------------------------------------

SUFFIXES = [
    "private limited", "pvt limited", "private ltd", "pvt ltd", "pvt",
    "limited", "ltd", "llp", "incorporated", "inc", "corporation", "corp",
    "co", "company", "plc",
]

# ---------------------------------------------------------------------------
# PII guard - standing rule: no personal mobiles, no inferred emails, ever.
# ---------------------------------------------------------------------------

PII_PATTERNS = [
    re.compile(r"\b(?:\+91[\-\s]?)?[6-9]\d{9}\b"),                      # Indian mobile
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),    # any email
]

# ---------------------------------------------------------------------------
# Seed data. Edit freely on the Feeds / Queries / Groups / Blocklist tabs
# after first run - this only seeds an EMPTY workbook.
# ---------------------------------------------------------------------------

SEED_FEEDS = [
    # id,   name,                         url,                                                              authority, active
    ("F001", "SEBI - press/orders/circulars", "https://www.sebi.gov.in/sebirss.xml", "A", True),
    ("F002", "PIB - releases", "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3", "A", True),
    ("F003", "Economic Times - default", "https://economictimes.indiatimes.com/rssfeedsdefault.cms", "B", True),
    ("F004", "ET - Industry", "https://economictimes.indiatimes.com/industry/rssfeeds/13352306.cms", "B", True),
    ("F005", "Business Standard - Companies", "https://www.business-standard.com/rss/companies-101.rss", "B", True),
    ("F006", "Mint - Companies", "https://www.livemint.com/rss/companies", "B", True),
    ("F007", "Moneycontrol - Business", "https://www.moneycontrol.com/rss/business.xml", "B", True),
    ("F008", "Financial Express", "https://www.financialexpress.com/feed/", "B", True),
    ("F009", "BusinessLine - Companies", "https://www.thehindubusinessline.com/companies/feeder/default.rss", "B", True),
    ("F010", "Inc42", "https://inc42.com/feed/", "B", True),
    ("F011", "Entrackr", "https://entrackr.com/feed/", "B", True),
    ("F012", "YourStory", "https://yourstory.com/feed", "B", True),
]

SEED_QUERIES = [
    # id,    trigger,            query string,                                                                 window, authority, active
    ("Q001", "IPO_DRHP",         '(DRHP OR "red herring prospectus" OR "files for IPO") India', "2d", "B", True),
    ("Q002", "FUNDING",          '(raises OR "funding round" OR "Series B" OR "Series C" OR "Series D") India startup', "2d", "B", True),
    ("Q003", "MA",               '(acquires OR acquisition OR merger OR "stake sale") Indian company', "2d", "B", True),
    ("Q004", "LEADERSHIP_HR",    '(appoints OR "joins as" OR elevated) (CHRO OR "Chief People Officer" OR "Chief Human Resources") India', "3d", "B", True),
    ("Q005", "LEADERSHIP_FIN",   '(appoints OR "joins as" OR elevated) (CFO OR "Chief Financial Officer") India', "3d", "B", True),
    ("Q006", "LEADERSHIP_RISK",  '(appoints OR "joins as") ("Chief Risk Officer" OR "General Counsel" OR "Head of EHS") India', "3d", "B", True),
    ("Q007", "HIRING_EXPANSION", '("to hire" OR "hiring" OR "new office" OR "expands headcount") India employees', "2d", "B", True),
    ("Q008", "CAPEX_PROJECT",    '("new plant" OR "greenfield" OR "capex" OR "manufacturing facility") India crore', "2d", "B", True),
    ("Q009", "TENDER_WIN",       '("wins order" OR "bags contract" OR "awarded contract") India crore', "2d", "B", True),
    ("Q010", "INCIDENT",         '(fire OR "data breach" OR ransomware OR explosion) factory OR plant OR company India', "2d", "B", True),
    ("Q011", "GCC_SETUP",        '("global capability centre" OR "GCC" OR "captive centre") India opens OR launches', "3d", "B", True),
    ("Q012", "REGULATORY",       '(SEBI OR "show cause" OR "penalty imposed" OR "class action") company India', "3d", "B", True),
]

# Group -> entity map. THIS IS THE ACCURACY LEVER. Extend it with your real
# account universe before trusting the output.
SEED_GROUPS = [
    # group, entity, aliases(pipe-sep), domain, scale, conflict, relationship, renewal_month
    ("Tata", "Tata Consultancy Services", "TCS|Tata Consultancy", "tcs.com", "Large", "", "", ""),
    ("Tata", "Tata Motors", "", "tatamotors.com", "Large", "", "", ""),
    ("Tata", "Tata Electronics", "", "tataelectronics.co.in", "Large", "", "", ""),
    ("Aditya Birla", "Grasim Industries", "", "grasim.com", "Large", "", "", ""),
    ("Mahindra", "Mahindra & Mahindra", "M&M|Mahindra and Mahindra", "mahindra.com", "Large", "", "", ""),
    ("Reliance", "Reliance Industries", "RIL", "ril.com", "Large", "", "", ""),
    ("Adani", "Adani Enterprises", "", "adanienterprises.com", "Large", "", "", ""),
]

SEED_BLOCKLIST = [
    # entity, reason, verified_on, source
    # Put existing customers, partners and competitors here. Matches are banded X ("do not pitch").
    ("Example Competitor Pvt Ltd", "Example row - replace with your own competitors / partners", "", ""),
]

# ---------------------------------------------------------------------------
# Sheet column schemas
# ---------------------------------------------------------------------------

COLS = {
    "Feeds":    ["Feed ID", "Name", "URL", "Authority", "Active", "Last Fetch", "Last Status", "Items Last Run", "Consecutive Empty", "Notes"],
    "Queries":  ["Query ID", "Trigger Type", "Google News Query", "Window", "Authority", "Active", "Notes"],
    "Raw":      ["Raw ID", "Fetched At", "Source ID", "Source Name", "Authority", "Title", "Link", "Published", "Snippet", "Cluster ID", "Status", "Trigger Type", "Company Guess", "Confidence"],
    "Signals":  ["Signal ID", "Date Added", "Group", "Entity", "Trigger Type", "Trigger Summary", "Trigger Date",
                 "Product Fit", "Entry Point", "Band", "Score", "Confidence", "Flag Basis",
                 "Source Name", "Source Authority", "Source URL", "Article Count",
                 "Named Person", "Person Role", "Status", "Owner", "Next Action", "Notes"],
    "Groups":   ["Group", "Entity", "Aliases (pipe-separated)", "Domain", "Scale", "Conflict", "Existing Relationship", "Renewal Month"],
    "Blocklist": ["Entity", "Reason", "Verified On", "Source"],
    "RunLog":   ["Timestamp", "Stage", "Status", "Counts", "Message"],
}
