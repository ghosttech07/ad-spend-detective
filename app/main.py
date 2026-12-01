import json
import os
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .analysis import CsvError, analyze, build_row, parse_csv
from .explain import explain

ROOT = Path(__file__).resolve().parent.parent
# ASD_DB_PATH lets tests use a throwaway database; the default is the normal demo database.
DB = Path(os.environ.get("ASD_DB_PATH") or ROOT / "data" / "drafts.db")
SAMPLES = {"flagged": "sample_flagged.csv", "low_data": "sample_low_data.csv"}

app = FastAPI(title="Ad Spend Detective")


def db():
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS draft (id INTEGER PRIMARY KEY CHECK (id = 1), payload TEXT)")
    return con


class CsvIn(BaseModel):
    csv: str


class RowIn(BaseModel):
    campaign: str = Field(min_length=1, max_length=200)
    spend: float = Field(ge=0, le=1e9)
    clicks: int = Field(ge=0, le=1_000_000_000)
    orders: int = Field(ge=0, le=1_000_000_000)


class AnalysisIn(BaseModel):
    """Only the raw numbers are accepted; metrics and the recommendation are recomputed server-side."""
    rows: list[RowIn] = Field(min_length=1, max_length=500)


class DraftIn(BaseModel):
    analysis: AnalysisIn
    text: str = Field(max_length=2000)


def recompute(a: AnalysisIn):
    return analyze([build_row(r.campaign, r.spend, r.clicks, r.orders) for r in a.rows])


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc: RequestValidationError):
    first = exc.errors()[0]
    where = ".".join(str(x) for x in first["loc"] if x != "body")
    return JSONResponse({"detail": f"Invalid request ({where or 'body'}): {first['msg']}."}, status_code=422)


def run(text):
    try:
        return analyze(parse_csv(text))
    except CsvError as e:
        raise HTTPException(400, str(e))


@app.post("/api/analyze")
def analyze_upload(body: CsvIn):
    if len(body.csv) > 1_000_000:
        raise HTTPException(400, "File is too large for this demo (limit 1 MB).")
    return run(body.csv)


@app.get("/api/sample/{name}")
def sample(name: str):
    if name not in SAMPLES:
        raise HTTPException(404, "Unknown sample.")
    return run((ROOT / "samples" / SAMPLES[name]).read_text())


@app.post("/api/explain")
def explain_route(body: AnalysisIn):
    text, source = explain(recompute(body))
    return {"text": text, "source": source}


@app.put("/api/draft")
def save_draft(d: DraftIn):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO draft (id, payload) VALUES (1, ?)",
                    (json.dumps({"rows": [r.model_dump() for r in d.analysis.rows], "text": d.text}),))
    return {"saved": True}


@app.get("/api/draft")
def get_draft():
    row = db().execute("SELECT payload FROM draft WHERE id = 1").fetchone()
    if not row:
        return JSONResponse(None)
    saved = json.loads(row[0])
    return {"analysis": recompute(AnalysisIn(rows=saved["rows"])), "text": saved["text"]}


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
