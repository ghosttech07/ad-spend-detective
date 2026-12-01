"""CSV parsing, metrics and the review rule. All numbers are computed here, never by an LLM."""
import csv
import io

# DEMO ASSUMPTION: a campaign is flagged only with at least this much evidence.
# Chosen for the demo, not derived from real advertising data.
MIN_CLICKS = 50
MIN_SPEND = 500  # rupees

REQUIRED = ["campaign", "spend", "clicks", "orders"]


class CsvError(ValueError):
    """Message is safe to show to the seller."""


def _num(raw, col, row, integer):
    text = (raw or "").strip().replace("₹", "").replace(",", "")
    try:
        val = float(text)
    except ValueError:
        raise CsvError(f"Row {row}: '{col}' must be a number, got '{(raw or '').strip()}'.")
    if val < 0 or val != val or val in (float("inf"),):
        raise CsvError(f"Row {row}: '{col}' must be zero or more, got '{(raw or '').strip()}'.")
    if integer:
        if val != int(val):
            raise CsvError(f"Row {row}: '{col}' must be a whole number, got '{(raw or '').strip()}'.")
        return int(val)
    return val


def build_row(name, spend, clicks, orders):
    return {
        "campaign": name, "spend": spend, "clicks": clicks, "orders": orders,
        # Cost per order is undefined with zero orders: None, not 0 or infinity.
        "cost_per_order": round(spend / orders, 2) if orders > 0 else None,
    }


def parse_csv(text):
    text = (text or "").lstrip("﻿")
    if not text.strip():
        raise CsvError("The file is empty. Upload a CSV with campaign, spend, clicks and orders columns.")
    reader = csv.DictReader(io.StringIO(text))
    headers = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        raise CsvError("Missing column(s): " + ", ".join(missing) + ". Expected: " + ", ".join(REQUIRED) + ".")
    rows = []
    for i, raw in enumerate(reader, start=2):  # row 1 is the header
        r = {(k or "").strip().lower(): v for k, v in raw.items()}
        if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
            continue  # skip blank lines
        name = (r.get("campaign") or "").strip()
        if not name:
            raise CsvError(f"Row {i}: 'campaign' is empty.")
        spend = _num(r.get("spend"), "spend", i, False)
        clicks = _num(r.get("clicks"), "clicks", i, True)
        orders = _num(r.get("orders"), "orders", i, True)
        rows.append(build_row(name, spend, clicks, orders))
    if not rows:
        raise CsvError("The file has a header but no campaign rows.")
    return rows


def analyze(rows):
    """Pick the zero-order campaign with the most spend that clears the evidence threshold."""
    zero = [r for r in rows if r["orders"] == 0]
    eligible = [r for r in zero if r["clicks"] >= MIN_CLICKS and r["spend"] >= MIN_SPEND]
    threshold = {"min_clicks": MIN_CLICKS, "min_spend": MIN_SPEND}
    if eligible:
        pick = max(eligible, key=lambda r: r["spend"])
        return {
            "rows": rows, "threshold": threshold, "status": "review", "campaign": pick,
            "summary": (f"{pick['campaign']} spent ₹{pick['spend']:g} across {pick['clicks']} clicks "
                        f"and got 0 orders. That clears the evidence threshold "
                        f"({MIN_CLICKS}+ clicks and ₹{MIN_SPEND}+ spend)."),
            "next_step": (f"Review {pick['campaign']} first: check its product page, price and targeting. "
                          f"Decide on any budget change only after that review."),
        }
    if zero:
        pick = max(zero, key=lambda r: r["spend"])
        return {
            "rows": rows, "threshold": threshold, "status": "insufficient", "campaign": pick,
            "summary": (f"{pick['campaign']} has 0 orders, but only {pick['clicks']} clicks and "
                        f"₹{pick['spend']:g} spend. That is too little evidence to suggest a change "
                        f"(need {MIN_CLICKS}+ clicks and ₹{MIN_SPEND}+ spend)."),
            "next_step": "No change suggested. Let it collect more clicks, then upload an updated report.",
        }
    return {
        "rows": rows, "threshold": threshold, "status": "none", "campaign": None,
        "summary": "Every campaign has at least one order, so nothing is spending without results.",
        "next_step": "No review needed from this report.",
    }
