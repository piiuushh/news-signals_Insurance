# News Signals

Finds companies that are likely to buy, by reading the business news every morning.

A company that just raised money, filed for an IPO, hired a new CFO, announced a plant or won a large contract is about to spend. News Signals reads RSS feeds and Google News searches, works out which company each headline is about and what kind of event it is, scores it, and adds it to a Google Sheet that a sales team works from. It runs once a day.

It started as an internal tool for finding corporate insurance leads. This version is general: what each event means for your sales motion lives in a playbook file, so the same engine works for any team that sells to companies.

Live output: [News Signals sheet](https://docs.google.com/spreadsheets/d/1qewLrcuTApVHTyUVt5aaX2TaSbvkOA3Y1S7ZMinE-Bg/edit?gid=0)

## What one run does

```
 24 sources            ~650 headlines         ~120 classified          ~80 signals
 12 RSS feeds   --->   URL + title dedupe ---> trigger + company ---> scored, banded,
 12 GNews queries      near-duplicate          quality gate            deduped by
                       clustering              (drops ~80%)            (company, trigger)
                                                                            |
                                                                            v
                                                          Google Sheet: Signals,
                                                          Hot Accounts, How to Use
```

Numbers are from a real run and change daily.

1. **Fetch** (`fetch.py`). Pulls every active feed and Google News query, with retries, backoff on 429/5xx and a politeness delay. This is the only module that touches the network.
2. **Dedupe** (`dedupe.py`). Canonicalises URLs (drops tracking parameters and AMP suffixes), then clusters the same story across outlets with two measures: 3-word shingle Jaccard for syndicated copy and content-word Jaccard for reworded headlines. Cluster size becomes a corroboration signal.
3. **Classify** (`classify.py`). Rule-based, no LLM. 13 trigger types, each with keyword patterns and a sanity check: a "fire" headline needs an industrial context, a leadership move needs both a role and an appointment verb. The company is the headline's subject, found by cutting at the first action verb and stripping descriptors such as "Bengaluru-based fintech" or "IPO-bound". Known accounts are matched first, with a conservative fuzzy match.
4. **Quality gate** (`quality.py`). Drops market chatter (share price, Sensex, results), listicles, regulator notices, content farms, foreign brands and anything not clearly about an Indian company. When in doubt it drops the row: a sales team trusts a short list.
5. **Score** (`score.py`). `trigger weight x recency decay (14-day half-life) x source authority x confidence`, plus bonuses for multiple outlets, deal size (parsed from "Rs 2,500 crore" or "$450 million"), account size and renewal timing. Bands: A act this week, B this month, C nurture, D thin data, X excluded.
6. **Publish** (`sheets_sync.py`). Inserts new rows at the top of the sheet and never rewrites an existing row, so the team's Status, Owner, Next Action and Notes are safe. Also rebuilds a Hot Accounts tab (companies with two or more different triggers in 30 days) and a How to Use tab.

## Triggers

| Trigger | Example headline |
|---|---|
| IPO / DRHP | "Ola Electric files DRHP with SEBI for Rs 5,500 crore IPO" |
| Funding | "FarMart nets $35 Mn to scale AI stack" |
| M&A | "Emversity acquires aviation training firm DFLY for Rs 25 cr" |
| New CFO / HR head / Risk or Legal head | "Ramco Systems appoints Gayathri R as new CFO" |
| Hiring / Expansion | "X to hire 2,000 in India" |
| Capex / New plant | "Camerry Ice Cream to invest ₹228 crore in Andhra Pradesh manufacturing plant" |
| Order / Tender win | "L&T bags order worth Rs 2,500 crore from NHAI" |
| GCC setup, Incident, Regulatory action, Restructuring | |

## Playbooks

A playbook maps each trigger to what you sell, who buys it, and why the timing matters. Those fields fill the Offer, Who to Approach and Why Now columns.

- `playbooks/general.json`: the default, for any B2B seller.
- `playbooks/insurance.json`: the original corporate insurance mapping (D&O, group health, surety and so on).

Switch with `SIGNALS_PLAYBOOK=insurance`. To add your own, copy `general.json`. The engine refuses to start if a trigger is missing.

## Run it

```
pip install -r requirements.txt
python tests/test_quality.py      # unit tests, no network
python tests/test_pipeline.py     # end-to-end with mock news, no network
python run.py --test-feeds        # check every source URL
python run.py --no-sheet          # real run, results in data/signals_state.xlsx only
```

The state workbook is both the engine's memory and its control panel. Edit its Feeds, Queries, Groups (your account list, the biggest lever on accuracy) and Blocklist (customers, partners, competitors) tabs and the next run picks them up.

## Daily schedule

The daily run happens on your own machine, so the Google key never leaves it: it is not in the repo and not stored on GitHub. CI only runs the offline tests.

1. Create a Google Cloud service account, enable the Sheets API and download its JSON key.
2. Share the Google Sheet with the service account's email as Editor.
3. Put the key and a settings file in `%USERPROFILE%\.config\news-signals\`, outside the repo and any synced folder:

   ```bat
   :: settings.cmd
   set "GSHEET_ID=<id from the sheet URL>"
   set "GSHEET_CREDENTIALS=%USERPROFILE%\.config\news-signals\service_account.json"
   set "SIGNALS_STATE_FILE=%USERPROFILE%\.config\news-signals\signals_state.xlsx"
   ```
4. `run_daily.cmd` runs the pipeline with those settings and appends to `run.log` in the same folder.
5. `powershell -ExecutionPolicy Bypass -File install_schedule.ps1` registers a Windows task for 08:00 every day. If the machine is off at 08:00, it runs when it is next on.

On the first run against an empty sheet, the header row and formatting are created automatically.

| Setting | Default |
|---|---|
| `GSHEET_ID` | empty: sheet sync is skipped |
| `GSHEET_CREDENTIALS` (key file path) or `GSHEET_CREDENTIALS_JSON` (key contents) | `service_account.json` |
| `GSHEET_TAB_GID` | `0` |
| `SIGNALS_STATE_FILE` | `data/signals_state.xlsx` |
| `SIGNALS_PLAYBOOK` | `general` |
| `SIGNALS_REGION_GATE` | `IN` (`OFF` disables the India filter) |
| Weights, bands, patterns, stop lists | `config.py` |

## Rules built into the code

- No LinkedIn and no BSE/NSE scraping (both exchanges restrict automated collection).
- Phone-number-shaped and email-shaped text is stripped before anything is written (`util.redact_pii`).
- Every row carries its source link and a flag basis: OBSERVED for primary or known-account sources, ANALYST JUDGMENT for the rest.
- Sheet writes use RAW input, so a scraped headline can never run as a formula.

## Limits

- Rule-based extraction is strong at monitoring known accounts and at formulaic news (appointments, filings, orders). It is weaker at naming a company it has never seen, and those rows are marked unverified.
- Scoring weights are starting points, not fitted. Back-test them against won deals before treating Band A as an instruction.
- Google News RSS can lag by hours to a day.

## Layout

```
run.py               entry point and pipeline
config.py            weights, patterns, stop lists, seeds, env settings
playbooks/           trigger -> offer / buyer / why-now mappings
fetch.py             network: RSS + Google News
dedupe.py            story clustering
classify.py          trigger, company, person and role
quality.py           headline cleaning, subject extraction, noise and region gate, amounts
entity.py            account lookup and exclusion screen
score.py             scoring and banding
workbook.py          state workbook (openpyxl)
sheets_sync.py       Google Sheet publishing and formatting (gspread)
run_daily.cmd        daily launcher (reads local settings)
install_schedule.ps1 registers the 08:00 Windows task
tests/               offline unit and end-to-end tests
```
