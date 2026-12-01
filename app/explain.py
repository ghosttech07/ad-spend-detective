"""Optional AI explanation via Sarvam Token Factory (OpenAI-compatible). Always falls back."""
import json
import os
import urllib.request
from pathlib import Path


def _load_env():
    """Read ~/Desktop/.env (or DOTENV_PATH) into a dict. Values are never printed or logged."""
    path = Path(os.environ.get("DOTENV_PATH", Path.home() / "Desktop" / ".env"))
    out = {}
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.replace("export ", "").strip()] = v.strip().strip("\"'")
    except OSError:
        pass
    return out


def explain(analysis):
    """Return (text, source). source is 'ai' or 'fallback'."""
    fallback = analysis["summary"] + " " + analysis["next_step"]
    if analysis["status"] != "review":
        return fallback, "fallback"  # nothing to explain beyond the rule's own message
    env = {**_load_env(), **os.environ}
    base, key = env.get("SARVAM_TOKEN_FACTORY_ENDPOINT", ""), env.get("SARVAM_API_KEY", "")
    if not base or not key:
        return fallback, "fallback"
    c = analysis["campaign"]
    prompt = (f"A small online seller's fictional ad report: campaign '{c['campaign']}' spent "
              f"₹{c['spend']:g}, got {c['clicks']} clicks and 0 orders. In 2-3 plain sentences, explain why "
              f"this deserves review first. Use only these numbers; do not invent others or promise results.")
    body = json.dumps({
        "model": env.get("SARVAM_MODEL") or "sarvam-m",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 200,
    }).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions", data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = json.load(resp)["choices"][0]["message"]["content"].strip()
        return (text, "ai") if text else (fallback, "fallback")
    except Exception:  # network, HTTP, or shape errors: never leak details, just fall back
        return fallback, "fallback"
