"""
News Signals - dedupe.py
Clusters near-duplicate headlines (same story, many outlets) within a rolling
window. Exact URL duplicates are excluded earlier, at ingest into Raw.
"""

from datetime import datetime

import config as CFG
from util import shingles, jaccard, days_between


def cluster_titles(rows: list[dict], now: datetime) -> dict[int, str]:
    """rows: list of dicts with 'title_norm', 'fetched_at' (datetime), used positionally.
    Returns {row_index: cluster_id}.

    Two measures, either sufficient: 3-shingle Jaccard (catches near-verbatim
    syndication) OR unigram/bag-of-words Jaccard (catches the same story
    reworded or reordered by a different outlet)."""
    candidates = []
    for i, r in enumerate(rows):
        fetched = r.get("fetched_at")
        if not fetched:
            continue
        if days_between(now, fetched) * 24 > CFG.DEDUPE_WINDOW_HOURS:
            continue
        title_norm = r["title_norm"]
        content_words = {w for w in title_norm.split(" ") if w and w not in CFG.DEDUPE_STOPWORDS}
        candidates.append({
            "idx": i, "title": title_norm,
            "shingles": shingles(title_norm, 3),
            "words": content_words,
        })

    clusters: dict[int, str] = {}
    for i, a in enumerate(candidates):
        if a["idx"] in clusters:
            continue
        cid = f"C{abs(hash(a['title'])) % (10**10):010d}"
        clusters[a["idx"]] = cid
        for b in candidates[i + 1:]:
            if b["idx"] in clusters:
                continue
            same_story = (
                jaccard(a["shingles"], b["shingles"]) >= CFG.JACCARD_THRESHOLD
                or jaccard(a["words"], b["words"]) >= CFG.WORD_JACCARD_THRESHOLD
            )
            if same_story:
                clusters[b["idx"]] = cid
    return clusters


def cluster_counts(cluster_ids: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for c in cluster_ids:
        if not c:
            continue
        counts[c] = counts.get(c, 0) + 1
    return counts
