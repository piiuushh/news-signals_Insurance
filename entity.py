"""
News Signals - entity.py
Resolves a raw company string against the Groups tab; screens against Blocklist.
"""

from dataclasses import dataclass, field

import config as CFG
from util import norm_entity


@dataclass
class EntityMatch:
    group: str = ""
    entity: str = ""
    scale: str = ""
    relationship: str = ""
    renewal_month: str = ""
    matched: bool = False
    blocked: bool = False
    block_reason: str = ""


class EntityResolver:
    """Built fresh each run from the workbook's Groups / Blocklist tabs."""

    def __init__(self, group_rows: list[dict], block_rows: list[dict]):
        self._index: dict[str, dict] = {}
        for r in group_rows:
            entity = str(r.get("Entity") or "").strip()
            if not entity:
                continue
            rec = {
                "group": str(r.get("Group") or "").strip(),
                "entity": entity,
                "scale": str(r.get("Scale") or "").strip(),
                "relationship": str(r.get("Existing Relationship") or "").strip(),
                "renewal_month": str(r.get("Renewal Month") or "").strip(),
                "conflict": str(r.get("Conflict") or "").strip(),
            }
            keys = [entity] + str(r.get("Aliases (pipe-separated)") or "").split("|")
            for k in keys:
                nk = norm_entity(k)
                if nk:
                    self._index[nk] = rec

        self._block: dict[str, str] = {}
        for r in block_rows:
            nk = norm_entity(r.get("Entity"))
            if nk:
                self._block[nk] = str(r.get("Reason") or "Excluded")

    def resolve(self, name: str) -> EntityMatch:
        norm = norm_entity(name)
        out = EntityMatch(entity=(name or "").strip())
        if not norm:
            return out

        if norm in self._block:
            out.blocked = True
            out.block_reason = self._block[norm]
        else:
            for bk, reason in self._block.items():
                if len(bk) > 4 and bk in norm:
                    out.blocked = True
                    out.block_reason = reason
                    break

        rec = self._index.get(norm) or self._fuzzy(norm)
        if rec:
            out.matched = True
            out.group = rec["group"]
            out.entity = rec["entity"]
            out.scale = rec["scale"]
            out.relationship = rec["relationship"]
            out.renewal_month = rec["renewal_month"]
            if rec["conflict"]:
                out.blocked = True
                out.block_reason = rec["conflict"]
        return out

    def _fuzzy(self, norm: str):
        """Conservative: same first token, token-set Jaccard >= 0.8, clear winner."""
        first = norm.split(" ")[0] if norm else ""
        if len(first) < 3:
            return None
        target = set(norm.split(" "))
        best, best_score, runner_up = None, 0.0, 0.0
        for k, rec in self._index.items():
            if k.split(" ")[0] != first:
                continue
            kt = set(k.split(" "))
            inter = len(target & kt)
            union = len(target | kt)
            score = inter / union if union else 0.0
            if score > best_score:
                runner_up = best_score
                best_score = score
                best = rec
            elif score > runner_up:
                runner_up = score
        if best_score >= 0.8 and (best_score - runner_up) >= 0.15:
            return best
        return None

    def all_known_entities(self) -> list[tuple[str, str]]:
        """(normalised_key, canonical_entity_name) pairs, longest key first —
        used by classify.py to find a known company inside a headline."""
        pairs = [(k, v["entity"]) for k, v in self._index.items()]
        pairs.sort(key=lambda p: -len(p[0]))
        return pairs
