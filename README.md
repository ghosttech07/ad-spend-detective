# Ad Spend Detective

[![tests](https://github.com/ghosttech07/ad-spend-detective/actions/workflows/ci.yml/badge.svg)](https://github.com/ghosttech07/ad-spend-detective/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.9%2B-blue) ![fastapi](https://img.shields.io/badge/FastAPI-SQLite-009688)

**A deterministic ad-report checker that tells a small seller which campaign to review first, shows the numbers behind it, and uses an LLM only to rephrase, never to decide.**

**The seller problem.** A small online seller has an ad report and wants to know: *where am I spending money without getting orders, and what should I review first?*
This demo answers that for one campaign at a time, shows the numbers behind the answer, and lets the seller save an edited next step as a draft.
All data is fictional. Nothing connects to an ad account or changes a campaign.

| Flagged: evidence and draft on one screen | Low data: the tool holds off |
|---|---|
| ![Flagged campaign](docs/flagged.png) | ![Low-data sample](docs/low-data.png) |

## How it works
```mermaid
flowchart LR
  CSV[Upload CSV or sample] --> P[parse_csv: validate columns and numbers]
  P --> A[analyze: metrics + threshold rule]
  A --> UI[One screen: recommendation, evidence meters, editable draft]
  UI -->|Save| DB[(SQLite draft)]
  UI -->|Explain, optional| E[explain: Sarvam gemma4]
  E --> G{grounded in the evidence?}
  G -->|yes| UI
  G -->|no or error| F[plain-language fallback] --> UI
```
Everything that decides is plain Python (`app/analysis.py`); the model only rephrases.

## What this demonstrates
- **Rules decide, the model explains.** Metrics and the flag come from plain, tested Python with an explicit evidence threshold, so the output is reproducible.
- **Guarded LLM output.** The optional Sarvam explanation is shown only if it adds no numbers beyond the campaign's own evidence, no links and no excess length; any failure falls back to deterministic text. The CSV campaign name is treated as untrusted input.
- **Honest failure handling.** Missing columns, bad numbers, empty files and zero orders give specific messages. A failed Explain or Save never wipes the analysis or the seller's edited text.
- **Verified, not assumed.** Unit and API tests, a repeatable real-browser smoke check on a throwaway database, and one recorded live Sarvam call.

## Setup and run
Requires Python 3.9+.
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000      # open http://127.0.0.1:8000
```
Drafts are stored in `data/drafts.db` (SQLite, created on first save, git-ignored).

## Tests
```bash
.venv/bin/python -m pytest -q                    # unit + API tests (no browser needed)

# Browser smoke check (real Chrome via Playwright; needs Google Chrome installed)
.venv/bin/pip install -r requirements-smoke.txt
.venv/bin/python tests/smoke_e2e.py              # exits non-zero on any failure
```
The smoke check starts its own server on a free port with a temporary SQLite database (`ASD_DB_PATH`) and no Sarvam config,
so every run starts clean, uses the offline fallback, and never reads or modifies `data/drafts.db` (it verifies that by hash).

## CSV format
Header row with these columns (any order, case-insensitive): `campaign, spend, clicks, orders`.
`spend` is in rupees (`₹` and thousands commas are accepted); `clicks` and `orders` are whole numbers; none can be negative.
Missing columns, non-numeric or negative values, empty files and header-only files return a clear message with the row number.
Samples: `samples/sample_flagged.csv`, `samples/sample_low_data.csv`, `samples/invalid_demo.csv`.

## Recommendation rule (a demo assumption)
Metrics are computed in `app/analysis.py`, never by an LLM. Cost per order = spend / orders, and is shown as undefined at 0 orders.
A campaign is flagged for review only if **orders = 0, clicks ≥ 50 and spend ≥ ₹500**; if several qualify, the highest spend is shown.
Zero orders below that threshold → "too little evidence to suggest a change". The thresholds are chosen for the demo, not derived from real data.
The suggested next step is review-first (check product page, price, targeting); it never proposes a pause automatically.

## Optional AI explanation (Sarvam Token Factory)
Off by default. The app runs fully without it and shows a plain-language fallback.
To enable, put these in the project-root `.env` (git-ignored; any working directory works), or point `DOTENV_PATH` at another dotenv file. Shell variables override the file:
```
SARVAM_TOKEN_FACTORY_ENDPOINT=https://api.sarvam.ai/v2   # base URL; the app appends /chat/completions
SARVAM_API_KEY=<key>
SARVAM_MODEL=gemma4              # also the code default; sarvam-m returned HTTP 404 in a prior check
```
**Guardrail:** model text is shown only if it passes `grounded()` in `app/explain.py`: no numbers outside the campaign's own evidence, no links, at most 700 characters. Anything else falls back to the deterministic text. The CSV campaign name is untrusted input, so it is truncated and labelled as data in the prompt, and the UI renders it as text, never HTML.
The key is read server-side only; it is never sent to the browser or logged. Only the fictional campaign numbers go in the prompt.
**Live verification (1 Dec 2026):** one real request through the running app (upload `samples/sample_flagged.csv`, click *Explain in plain language*) with `SARVAM_MODEL=gemma4` and the `/v2` base URL returned HTTP 200 from `api.sarvam.ai`, and the UI showed the text labelled "AI-generated". Only that single request was made; error, timeout and missing-config paths fall back to the plain-language text (tested against a local mock).

## Design trade-off
Rules decide, the LLM only rephrases. That makes the flag deterministic and testable, at the cost of a rigid threshold that ignores
product price or margin. `/api/explain` and `/api/draft` validate their input and accept only raw rows; metrics and the recommendation
are recomputed server-side, so the client can't forge them.

## Limitations and next steps
- The threshold (50 clicks, ₹500) is a demo assumption; a real version would scale it with product price and margin.
- One report, one flagged campaign, one saved draft. No accounts, history or multi-report comparison.
- Nothing connects to an ad platform and nothing is executed; the draft is only text.
- Next: per-seller thresholds, a ranked list of campaigns to review, and an eval set for the explanation guardrail.

## Files
`app/analysis.py` parsing + rule · `app/explain.py` optional AI · `app/main.py` API + SQLite draft · `static/index.html` UI ·
`samples/` CSVs · `tests/` pytest + `smoke_e2e.py` · `docs/` screenshots · `.github/workflows/ci.yml` pytest on push.

## 60-second demo script
1. **(0–10s) Load the ₹900 sample.** "A seller asks where ad money isn't producing orders." Click **Try sample report**.
2. **(10–25s) Explain why it deserves review.** Handmade Candles spent ₹900 across 120 clicks and got 0 orders, so cost per order is undefined. That clears the stated threshold (50+ clicks and ₹500+ spend). Click **Explain in plain language**; with no key it shows the offline fallback.
3. **(25–40s) Edit and save the draft.** The proposed change is review-first, not a pause. Edit the text, click **Save draft**, and "Draft saved." appears.
4. **(40–48s) Reload.** Refresh the page: the same text and the same evidence come back from SQLite.
5. **(48–60s) Show why it holds off.** Click **Try low-data sample**: New Tote Bag Launch has 0 orders but only 4 clicks and ₹60, so the tool says there is too little evidence and suggests no change.
