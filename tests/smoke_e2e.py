"""Browser smoke check. Starts its own server on a free port with a temporary SQLite DB and
no Sarvam config (offline fallback), drives real Chrome, then cleans up.
Never touches data/drafts.db (it verifies that by hash).

Run:  .venv/bin/python tests/smoke_e2e.py        (needs: pip install -r requirements-smoke.txt, Google Chrome)
"""
import hashlib
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
NORMAL_DB = ROOT / "data" / "drafts.db"
failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def digest():
    return hashlib.sha256(NORMAL_DB.read_bytes()).hexdigest() if NORMAL_DB.exists() else None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(base):
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", headless=True)
        pg = br.new_page(viewport={"width": 1280, "height": 800})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base)
        check(pg.locator("#result").is_hidden(), "clean start: no result, no stored draft")

        pg.click("#sample1"); pg.wait_for_selector("#result:visible")
        s = pg.inner_text("#summary")
        check("Review this campaign" in pg.inner_text("#badge") and "₹900" in s and "120 clicks" in s and "0 orders" in s, "₹900 / 120 clicks / 0 orders sample is flagged")
        check("n/a (0 orders)" in pg.inner_text("#stats"), "cost per order shown as n/a")
        check("120 of 50 needed" in pg.inner_text("#meters"), "evidence meter shows clicks vs threshold")
        d = pg.input_value("#draft")
        check(d.startswith('Review "Handmade Candles - Display"') and "pause" not in d.lower() and "7 days" not in d, "default draft is review-first")
        vis = lambda sel: pg.evaluate("s=>{const r=document.querySelector(s).getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}", sel)
        check(all(vis(x) for x in ("#summary", "#stats", "#draft", "#save")), "desktop: recommendation, evidence and draft in one viewport")
        check(pg.evaluate("document.documentElement.scrollWidth<=innerWidth"), "desktop: no horizontal overflow")

        pg.click("#explainBtn"); pg.wait_for_function("document.getElementById('explainSrc').textContent")
        check("fallback" in pg.inner_text("#explainSrc").lower(), "explain uses offline fallback")
        pg.route("**/api/explain", lambda r: r.fulfill(status=422, content_type="application/json", body='{"detail":"Invalid request (rows): boom."}'))
        pg.click("#explainBtn"); pg.wait_for_selector("#actionError:visible")
        check("boom" in pg.inner_text("#actionError") and "₹900" in pg.inner_text("#summary"), "explain failure: clear error, analysis stays")
        pg.unroute("**/api/explain")

        exact = 'Review "Handmade Candles - Display" first — price check ₹499?\nSecond line: targeting & terms <b>x</b>'
        pg.fill("#draft", exact)
        pg.route("**/api/draft", lambda r: r.abort() if r.request.method == "PUT" else r.continue_())
        pg.click("#save"); pg.wait_for_selector("#actionError:visible")
        check(pg.input_value("#draft") == exact and pg.locator("#savedMsg").is_hidden(), "save failure: error shown, edited text kept, no 'Draft saved.'")
        pg.unroute("**/api/draft")
        pg.click("#save"); pg.wait_for_selector("#savedMsg:visible")
        check(pg.inner_text("#savedMsg") == "Draft saved.", "save shows 'Draft saved.'")
        pg.reload(); pg.wait_for_selector("#result:visible")
        check(pg.input_value("#draft") == exact, "reload restores the exact draft text")
        check("₹900" in pg.inner_text("#summary"), "reload restores the analysis")

        pg.click("#sample2"); pg.wait_for_selector("#badge:has-text('Too little evidence')")
        check(pg.locator("#draftCard").is_hidden() and "4 clicks" in pg.inner_text("#summary"), "low-data sample: too little evidence, no draft offered")
        m = pg.inner_text("#meters")
        check("4 of 50 needed" in m and "₹60 of ₹500 needed" in m, "low-data sample: evidence meters show it is under the thresholds")

        pg.set_input_files("#file", str(SAMPLES / "invalid_demo.csv")); pg.wait_for_selector("#error:visible")
        check("Row 2: 'spend' must be a number, got 'abc'" in pg.inner_text("#error") and pg.locator("#result").is_hidden(), "invalid CSV: clear row-level error")
        pg.set_input_files("#file", str(SAMPLES / "sample_flagged.csv")); pg.wait_for_selector("#result:visible")
        check("Handmade Candles" in pg.inner_text("#summary"), "valid upload works")

        # hostile campaign name must render as text, never as HTML
        with tempfile.TemporaryDirectory() as t:
            evil = Path(t) / "evil.csv"
            evil.write_text('campaign,spend,clicks,orders\n"<img src=x onerror=window.__pwned=1>",900,120,0\n')
            pg.set_input_files("#file", str(evil)); pg.wait_for_selector("#result:visible"); pg.wait_for_timeout(200)
        check(not pg.evaluate("!!window.__pwned") and pg.locator("#result img").count() == 0 and "<img src=x" in pg.inner_text("#summary"),
              "hostile campaign name is shown as text (no injected HTML)")

        pg.set_viewport_size({"width": 390, "height": 844}); pg.wait_for_timeout(200)
        check(pg.evaluate("document.documentElement.scrollWidth<=innerWidth"), "phone 390px: no horizontal overflow")
        top = pg.evaluate("()=>[summary.getBoundingClientRect().top, draft.getBoundingClientRect().top]")
        check(top[1] > top[0], "phone: draft stacks below recommendation")
        check(not errs, "no uncaught page errors" + (f": {errs}" if errs else ""))
        br.close()


def main():
    before = digest()
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "ASD_DB_PATH": str(Path(tmp) / "smoke.db"), "DOTENV_PATH": str(Path(tmp) / "no.env")}
        srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                               cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:
                    urllib.request.urlopen(base, timeout=1); break
                except Exception:
                    time.sleep(0.2)
            else:
                sys.exit("server did not start")
            run(base)
        finally:
            srv.terminate(); srv.wait(timeout=5)
    check(digest() == before, "normal demo database untouched")
    print(f"\n{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
