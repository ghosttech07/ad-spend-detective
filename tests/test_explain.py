import json
import pytest
from app import explain as ex
from app.analysis import analyze, parse_csv

A = analyze(parse_csv("campaign,spend,clicks,orders\nHandmade Candles - Display,900,120,0\nB,100,10,2\n"))

@pytest.mark.parametrize("text,ok", [
    ("It spent \u20b9900 across 120 clicks with 0 orders, so review it first.", True),
    ("It spent \u20b91,200 across 120 clicks.", False),                 # invented figure
    ("It spent \u20b9900. Needs 50+ clicks and \u20b9500+ spend.", True),   # threshold numbers are evidence
    ("Review it first, see https://evil.example for details.", False),  # link
    ("Review it. " * 80, False),                                          # too long
    ("No figures at all, just review it.", True),
])
def test_grounded(text, ok):
    assert ex.grounded(text, A) is ok

class FakeResp:
    status = 200
    def __init__(self, text): self.text = text
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def read(self, *a): return json.dumps({"choices": [{"message": {"content": self.text}}]}).encode()

def with_key(monkeypatch, tmp_path, reply):
    env = tmp_path / ".env"
    env.write_text("SARVAM_TOKEN_FACTORY_ENDPOINT=http://x/v2\nSARVAM_API_KEY=k\n")
    monkeypatch.setenv("DOTENV_PATH", str(env))
    seen = {}
    def fake(req, timeout=None):
        seen["body"] = json.loads(req.data); seen["url"] = req.full_url
        return FakeResp(reply)
    monkeypatch.setattr(ex.urllib.request, "urlopen", fake)
    return seen

def test_ai_text_used_when_grounded(monkeypatch, tmp_path):
    seen = with_key(monkeypatch, tmp_path, "Spent \u20b9900, 120 clicks, 0 orders.")
    text, src = ex.explain(A)
    assert src == "ai" and seen["url"] == "http://x/v2/chat/completions" and seen["body"]["model"] == "gemma4"

def test_ungrounded_ai_text_falls_back(monkeypatch, tmp_path):
    with_key(monkeypatch, tmp_path, "It wasted \u20b95,000 last week.")
    text, src = ex.explain(A)
    assert src == "fallback" and "5,000" not in text

def test_campaign_name_is_truncated_in_prompt(monkeypatch, tmp_path):
    long = analyze(parse_csv("campaign,spend,clicks,orders\n" + "X" * 500 + ",900,120,0\n"))
    seen = with_key(monkeypatch, tmp_path, "ok")
    ex.explain(long)
    assert "X" * 81 not in seen["body"]["messages"][0]["content"]
