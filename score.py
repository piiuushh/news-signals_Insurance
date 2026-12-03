"""
News Signals - score.py
Deterministic scoring: trigger weight x recency decay x source authority x
classifier confidence, plus bonuses for corroboration, deal size and account fit.
Weights are UNVALIDATED starting points - back-test against closed-won
accounts before trusting the bands as instructions.
"""

from dataclasses import dataclass
from datetime import datetime

import config as CFG
from util import days_between


@dataclass
class ScoreResult:
    score: int
    band: str
    parts: dict


def score_signal(trigger: str, trigger_date: datetime, authority: str, confidence: float,
                  article_count: int, scale: str, external: "bool | None",
                  relationship: str, renewal_soon: bool, deal_cr: float = 0.0) -> ScoreResult:
    t = CFG.TRIGGERS.get(trigger)
    if not t:
        return ScoreResult(score=0, band="D", parts={})

    base = t["w"] * 8

    age_days = days_between(datetime.now(trigger_date.tzinfo or None), trigger_date) if trigger_date else 3
    recency = max(0.5 ** (age_days / CFG.RECENCY_HALFLIFE_DAYS), CFG.RECENCY_FLOOR)

    authority_mult = CFG.AUTHORITY_MULT.get(authority, 0.7)
    conf = 0.6 + 0.4 * max(0.0, min(1.0, confidence or 0.5))

    score = base * recency * authority_mult * conf
    score += min(max((article_count or 1) - 1, 0), 4) * 3

    scale_l = (scale or "").lower()
    if "large" in scale_l:
        score += 8
    elif "mid" in scale_l:
        score += 4

    if deal_cr >= 1000:
        score += 8
    elif deal_cr >= 250:
        score += 5
    elif deal_cr >= 50:
        score += 2

    if external and trigger.startswith("LEADERSHIP_"):
        score += 8
    if relationship:
        score += 6
    if renewal_soon:
        score += 12

    score = max(0, min(100, round(score)))

    band = "D"
    for threshold, b, _label in CFG.BANDS:
        if score >= threshold:
            band = b
            break

    return ScoreResult(
        score=score, band=band,
        parts={"base": base, "recency": round(recency, 2), "authority": authority_mult, "conf": round(conf, 2), "articles": article_count},
    )


def renewal_soon(renewal_month: str) -> bool:
    if not renewal_month:
        return False
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    key = renewal_month.strip().lower()[:3]
    if key not in months:
        return False
    m = months.index(key)
    now_month = datetime.now().month - 1
    diff = (m - now_month) % 12
    return diff <= 3


def flag_basis(authority: str, matched: bool) -> str:
    if authority == "A":
        return "OBSERVED"
    if authority == "B" and matched:
        return "OBSERVED"
    return "ANALYST JUDGMENT - unverified"
