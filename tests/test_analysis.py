import pytest
from app.analysis import CsvError, analyze, parse_csv

def run(t): return analyze(parse_csv(t))

def test_flagged():
    a = run("campaign,spend,clicks,orders\nA,900,120,0\nB,100,10,2\n")
    assert a["status"] == "review" and a["campaign"]["campaign"] == "A"
    assert a["campaign"]["cost_per_order"] is None
    assert a["rows"][1]["cost_per_order"] == 50.0

def test_insufficient():
    assert run("campaign,spend,clicks,orders\nA,60,4,0\n")["status"] == "insufficient"

def test_boundary():
    assert run("campaign,spend,clicks,orders\nA,500,50,0\n")["status"] == "review"
    assert run("campaign,spend,clicks,orders\nA,499,50,0\n")["status"] == "insufficient"

def test_none():
    assert run("campaign,spend,clicks,orders\nA,100,10,1\n")["status"] == "none"

@pytest.mark.parametrize("text,msg", [
    ("", "empty"), ("campaign,spend\nA,1\n", r"Missing column\(s\): clicks, orders"),
    ("campaign,spend,clicks,orders\nA,abc,1,0\n", "Row 2: 'spend'"),
    ("campaign,spend,clicks,orders\nA,1,-3,0\n", "zero or more"),
    ("campaign,spend,clicks,orders\nA,1,1.5,0\n", "whole number"),
    ("campaign,spend,clicks,orders\n", "no campaign rows"),
])
def test_errors(text, msg):
    with pytest.raises(CsvError, match=msg):
        parse_csv(text)

def test_rupee_and_commas():
    assert parse_csv('campaign,spend,clicks,orders\nA,"₹1,200",5,1\n')[0]["spend"] == 1200


from pathlib import Path
SAMPLES = Path(__file__).resolve().parent.parent / "samples"

def test_sample_files_behave_as_documented():
    flagged = analyze(parse_csv((SAMPLES / "sample_flagged.csv").read_text()))
    assert flagged["status"] == "review" and (flagged["campaign"]["spend"], flagged["campaign"]["clicks"]) == (900, 120)
    assert analyze(parse_csv((SAMPLES / "sample_low_data.csv").read_text()))["status"] == "insufficient"
    with pytest.raises(CsvError):
        parse_csv((SAMPLES / "invalid_demo.csv").read_text())

def test_bom_crlf_blank_lines_and_column_case():
    rows = parse_csv("\ufeffCampaign,SPEND,Clicks,Orders\r\nA,10,5,1\r\n\r\nB,20,6,0\r\n")
    assert [r["campaign"] for r in rows] == ["A", "B"]

def test_highest_spend_eligible_campaign_wins():
    a = run("campaign,spend,clicks,orders\nSmall,600,60,0\nBig,2000,200,0\n")
    assert a["campaign"]["campaign"] == "Big"
