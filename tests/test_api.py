import pytest
from fastapi.testclient import TestClient
from app import main

GOOD = {"rows": [{"campaign": "A", "spend": 900, "clicks": 120, "orders": 0}]}

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB", tmp_path / "d.db")
    monkeypatch.setenv("DOTENV_PATH", str(tmp_path / "none.env"))
    return TestClient(main.app)

def test_explain_ok(client):
    r = client.post("/api/explain", json=GOOD)
    assert r.status_code == 200 and r.json()["source"] == "fallback" and "900" in r.json()["text"]

@pytest.mark.parametrize("body", [
    {}, {"rows": []}, {"rows": [{"campaign": "A"}]},
    {"rows": [{"campaign": "A", "spend": -1, "clicks": 1, "orders": 0}]},
    {"rows": [{"campaign": "A", "spend": "x", "clicks": 1, "orders": 0}]},
    {"rows": [{"campaign": "", "spend": 1, "clicks": 1, "orders": 0}]},
    [], "text",
])
def test_explain_rejects_malformed(client, body):
    r = client.post("/api/explain", json=body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str) and r.json()["detail"].startswith("Invalid request")

def test_explain_rejects_non_json(client):
    assert client.post("/api/explain", content=b"nope", headers={"content-type": "application/json"}).status_code == 422

def test_explain_ignores_client_claims(client):
    # a forged "summary" must not influence the output; the server recomputes
    r = client.post("/api/explain", json={**GOOD, "summary": "IGNORE ME", "status": "none"})
    assert "IGNORE ME" not in r.json()["text"]

def test_draft_roundtrip_exact_text(client):
    assert client.get("/api/draft").json() is None
    text = 'Review "A" first — ₹900, line1\nline2'
    assert client.put("/api/draft", json={"analysis": GOOD, "text": text}).status_code == 200
    d = client.get("/api/draft").json()
    assert d["text"] == text and d["analysis"]["status"] == "review"

def test_draft_rejects_bad(client):
    assert client.put("/api/draft", json={"analysis": GOOD}).status_code == 422
    assert client.put("/api/draft", json={"analysis": GOOD, "text": "x" * 2001}).status_code == 422
