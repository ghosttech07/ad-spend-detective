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
