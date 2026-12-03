"""
Offline smoke test - proves the pipeline works end to end WITHOUT any network
access: no live fetch happens here, only the local logic (dedupe, entity resolution,
classification, scoring, workbook I/O).

Run from the project root:
    python tests/test_pipeline.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fetch
import mock_data
fetch.fetch_all = mock_data.fake_fetch_all

import run

TEST_FILE = os.path.join(os.path.dirname(__file__), "_smoke_test_output.xlsx")


def main():
    if os.path.exists(TEST_FILE):
        os.remove(TEST_FILE)
    sys.argv = ["run.py", "--file", TEST_FILE, "--no-sheet"]
    run.main()

    from openpyxl import load_workbook
    wb = load_workbook(TEST_FILE)
    ws = wb["Signals"]
    n = ws.max_row - 1
    assert n >= 3, f"expected at least 3 signals, got {n}"

    headers = [c.value for c in ws[1]]
    rows = [dict(zip(headers, r)) for r in ws.iter_rows(min_row=2, values_only=True)]

    blocked = [r for r in rows if r["Band"] == "X"]
    assert blocked, "expected the blocklist screen to band at least one row X"
    assert "BLOCKED" in blocked[0]["Notes"], "X-banded row should explain why in Notes"

    tcs = [r for r in rows if r["Entity"] == "Tata Consultancy Services"]
    assert tcs, "expected the known-entity match for Tata Consultancy Services"
    assert tcs[0]["Article Count"] >= 2, "the two TCS headlines should have clustered as one story"

    for r in rows:
        assert "@" not in str(r["Trigger Summary"]), "PII guard failed: email leaked into summary"

    print(f"PASS - {n} signals published, {len(blocked)} blocked, dedupe/entity/scoring all correct.")
    os.remove(TEST_FILE)


if __name__ == "__main__":
    main()
