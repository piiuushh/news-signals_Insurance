"""
News Signals - workbook.py
The .xlsx IS the database. No hidden state, no separate config files - open
it, edit Feeds/Queries/Groups/Blocklist by hand, run again.

Formatting: navy header (#1F3864), Arial 10pt, band colour fills, frozen panes,
autofilter, band tally on READ ME.
"""

import os
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.filters import AutoFilter

import config as CFG

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(name="Arial", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Arial", size=10)
BAND_FILLS = {
    "A": PatternFill("solid", fgColor="C6EFCE"),
    "B": PatternFill("solid", fgColor="FFEB9C"),
    "C": PatternFill("solid", fgColor="DDEBF7"),
    "D": PatternFill("solid", fgColor="E7E6E6"),
    "X": PatternFill("solid", fgColor="FFC7CE"),
}


def open_or_create(path: str) -> Workbook:
    if os.path.exists(path):
        return load_workbook(path)
    wb = Workbook()
    wb.remove(wb.active)
    for name, cols in CFG.COLS.items():
        ws = wb.create_sheet(name)
        _write_header(ws, cols)
    wb.create_sheet("READ ME", 0)
    _seed(wb)
    _write_readme(wb)
    return wb


def _write_header(ws, cols: list[str]):
    ws.append(cols)
    for c in range(1, len(cols) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}1"


def _seed(wb: Workbook):
    ws = wb["Feeds"]
    for row in CFG.SEED_FEEDS:
        fid, name, url, authority, active = row
        ws.append([fid, name, url, authority, active, "", "", "", 0, ""])

    ws = wb["Queries"]
    for row in CFG.SEED_QUERIES:
        qid, trig, q, window, authority, active = row
        ws.append([qid, trig, q, window, authority, active, ""])

    ws = wb["Groups"]
    for row in CFG.SEED_GROUPS:
        ws.append(list(row))

    ws = wb["Blocklist"]
    for row in CFG.SEED_BLOCKLIST:
        ws.append(list(row))


def read_table(wb: Workbook, sheet: str) -> list[dict]:
    ws = wb[sheet]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = rows[0]
    out = []
    for r in rows[1:]:
        if all(v is None for v in r):
            continue
        out.append({headers[i]: r[i] for i in range(len(headers))})
    return out


def clear_body(wb: Workbook, sheet: str):
    """Delete all rows below the header. Used before rewriting Raw/Feeds status."""
    ws = wb[sheet]
    if ws.max_row > 1:
        ws.delete_rows(2, ws.max_row - 1)


def write_rows(wb: Workbook, sheet: str, rows: list[list]):
    ws = wb[sheet]
    for r in rows:
        ws.append(r)


def apply_signals_formatting(wb: Workbook):
    ws = wb["Signals"]
    cols = CFG.COLS["Signals"]
    band_col = cols.index("Band") + 1
    band_letter = get_column_letter(band_col)
    last_col = get_column_letter(len(cols))
    max_row = max(ws.max_row, 1000)

    for band, fill in BAND_FILLS.items():
        ws.conditional_formatting.add(
            f"A2:{last_col}{max_row}",
            FormulaRule(formula=[f'${band_letter}2="{band}"'], fill=fill),
        )
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:{last_col}{max(ws.max_row, 1)}"
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = BODY_FONT
            cell.alignment = Alignment(wrap_text=True, vertical="top")


def _write_readme(wb: Workbook, band_counts: dict | None = None):
    ws = wb["READ ME"]
    ws.delete_rows(1, ws.max_row)
    ws.column_dimensions["A"].width = 100
    band_counts = band_counts or {"A": 0, "B": 0, "C": 0, "D": 0, "X": 0}
    lines = [
        (f"NEWS SIGNALS - v{CFG.VERSION}", True, 14),
        ("", False, 10),
        (f"Last run: {datetime.now().strftime('%Y-%m-%d %H:%M')}", False, 10),
        ("", False, 10),
        ("What this is", True, 11),
        ("Trigger-event lead signals from business news, for any B2B sales team.", False, 10),
        (f"Playbook: {CFG.PLAYBOOK_DATA.get('name', CFG.PLAYBOOK)}. Run `python run.py` to fetch, classify, score", False, 10),
        ("and append rows to the Signals tab below. No LLM and no paid API.", False, 10),
        ("", False, 10),
        ("Rule-based classifier", True, 11),
        ("Classification is RULE-BASED: keyword", False, 10),
        ("matching for trigger type, known-entity lookup + capitalised-phrase fallback for", False, 10),
        ("company name, regex for person/role. This is materially weaker than an LLM at", False, 10),
        ("spotting companies you have never tracked before. It is strong at monitoring the", False, 10),
        ("account list on the Groups tab and at catching leadership-move language anywhere.", False, 10),
        ("Keep Groups current — it is the single biggest lever on output quality.", False, 10),
        ("", False, 10),
        ("What it is NOT", True, 11),
        ("Not a verified lead sheet. Every Signals row is a PROMPT to research, not a fact", False, 10),
        ("to pitch on. Offer and Buyer come from the playbook, not the article. Check the", False, 10),
        ("source URL before any outreach.", False, 10),
        ("", False, 10),
        ("Standing data rules enforced in code", True, 11),
        ("- No LinkedIn. No personal mobile numbers. No inferred email addresses.", False, 10),
        ("  redact_pii() strips both patterns before anything is written.", False, 10),
        ("- No BSE/NSE scraping. Both exchanges prohibit automated collection in their ToS.", False, 10),
        ("- Every row carries a Flag Basis: VERIFIED / OBSERVED / ANALYST JUDGMENT — unverified.", False, 10),
        ("- Exclusion screen runs against Blocklist before anything reaches Signals.", False, 10),
        ("", False, 10),
        ("Tabs", True, 11),
        ("Feeds      — RSS sources. Set Active=FALSE to disable one.", False, 10),
        ("Queries    — Google News search strings, one per trigger type.", False, 10),
        ("Groups     — group/entity/alias map. Extend this constantly.", False, 10),
        ("Blocklist  — customers, partners, competitors. Matches are banded X (do not pitch).", False, 10),
        ("Raw        — every fetched item, rewritten fresh each run, purged after 45 days. Diagnostic only.", False, 10),
        ("Signals    — the output. Work this tab. Your edits (Status/Owner/Next Action) are never overwritten.", False, 10),
        ("RunLog     — one line per run. Check here first when something looks wrong.", False, 10),
        ("", False, 10),
        ("Bands", True, 11),
        ("A  75+   Act this week", False, 10),
        ("B  60-74 Act this month", False, 10),
        ("C  40-59 Nurture", False, 10),
        ("D  <40   Thin data — verify entity and source first", False, 10),
        ("X        Excluded — do not pitch", False, 10),
        ("", False, 10),
        ("Band tally (as of last run — plain values, not a live formula, so this file", True, 11),
        ("needs no Excel recalculation step)", False, 10),
        (f"A: {band_counts.get('A', 0)}   B: {band_counts.get('B', 0)}   C: {band_counts.get('C', 0)}   "
         f"D: {band_counts.get('D', 0)}   X: {band_counts.get('X', 0)}", False, 10),
    ]
    for text, bold, size in lines:
        ws.append([text])
        cell = ws.cell(row=ws.max_row, column=1)
        cell.font = Font(name="Arial", size=size, bold=bold)


def update_feed_status(wb: Workbook, feed_status: dict[str, dict]):
    """Update Last Fetch / Last Status / Items Last Run / Consecutive Empty in place,
    by Feed ID. Never touches Name/URL/Authority/Active/Notes - those are the user's."""
    ws = wb["Feeds"]
    cols = CFG.COLS["Feeds"]
    c_id = cols.index("Feed ID") + 1
    c_fetch = cols.index("Last Fetch") + 1
    c_status = cols.index("Last Status") + 1
    c_items = cols.index("Items Last Run") + 1
    c_empty = cols.index("Consecutive Empty") + 1

    for row in ws.iter_rows(min_row=2):
        fid = row[c_id - 1].value
        if fid not in feed_status:
            continue
        st = feed_status[fid]
        prev_empty = row[c_empty - 1].value or 0
        row[c_fetch - 1].value = datetime.now()
        row[c_status - 1].value = st["status"]
        row[c_items - 1].value = st["count"]
        row[c_empty - 1].value = 0 if st["count"] > 0 else int(prev_empty) + 1


def next_signal_id(existing_ids: set, seed: str) -> str:
    from util import sha_id
    sid = "S" + sha_id(seed, length=10)
    return sid
