"""
Unit tests for the classifier and quality gate: what becomes a signal, and what is dropped.
Run with `python tests/test_quality.py` (or pytest). No network.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config as CFG
import quality as Q
from classify import classify_item
from entity import EntityResolver

EMPTY = EntityResolver([], [])
KNOWN = EntityResolver(
    [{"Group": "Tata", "Entity": "Tata Consultancy Services", "Aliases (pipe-separated)": "TCS"}],
    [{"Entity": "Example Competitor", "Reason": "Competitor"}],
)


def _c(title, resolver=EMPTY, source="Economic Times"):
    return classify_item(title, "", "", resolver, source)


def test_accepts_real_triggers():
    cases = {
        "Infosys appoints Jayesh Sanghrajka as CFO": ("LEADERSHIP_FIN", "Infosys"),
        "Ola Electric files DRHP with SEBI for Rs 5,500 crore IPO": ("IPO_DRHP", "Ola Electric"),
        "L&T bags order worth Rs 2,500 crore from NHAI": ("TENDER_WIN", "L&T"),
    }
    for title, (trigger, company) in cases.items():
        c = _c(title)
        assert (c.trigger, c.company) == (trigger, company), (title, c)


def test_rejects_market_noise_and_listicles():
    for title in [
        "Sensex jumps 500 points; Nifty above 24,000",
        "Why startups are hiring again",
        "Tata Motors share price target: stocks to buy today",
    ]:
        assert _c(title).trigger == "NONE", title


def test_rejects_foreign_global_brands():
    assert _c("Pinterest acquires AI startup").trigger == "NONE"


def test_known_account_match_raises_confidence():
    unknown = _c("Infosys appoints Jayesh Sanghrajka as CFO")
    known = _c("TCS appoints Priya Nair as CFO", KNOWN)
    assert known.company == "Tata Consultancy Services" and known.company_matched
    assert known.confidence > unknown.confidence


def test_exclusion_screen():
    m = KNOWN.resolve("Example Competitor Pvt Ltd")
    assert m.blocked and m.block_reason == "Competitor"


def test_amount_extraction():
    assert Q.extract_amount("raises $450 million")[0] == "$450 Mn"
    disp, crore = Q.extract_amount("Rs 5,500 crore IPO")
    assert crore == 5500 and disp.endswith("5,500 Cr")
    assert Q.extract_amount("adds 450 million users")[1] == 0  # no currency, not a deal size


def test_playbooks_cover_every_trigger():
    pb_dir = os.path.join(CFG.BASE_DIR, "playbooks")
    for name in os.listdir(pb_dir):
        pb = CFG.load_playbook(os.path.join(pb_dir, name))
        for t in CFG.TRIGGER_WEIGHTS:
            assert all(pb["triggers"][t].get(k) for k in ("offer", "buyer", "why_now")), (name, t)


def test_sheet_text_comes_from_playbook():
    for t in CFG.TRIGGER_WEIGHTS:
        assert CFG.TRIGGER_PITCH[t] == CFG.PLAYBOOK_DATA["triggers"][t]["why_now"]
        assert CFG.TRIGGERS[t]["products"] == CFG.PLAYBOOK_DATA["triggers"][t]["offer"]


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"PASS - {len(tests)} quality/classifier tests")
