"""Isolated managed-agent smoke test. No production writes, no live mission data.
Run manually with an authorized free-tier key:
    python experiments/antigravity_probe.py
The environment variable ANTIGRAVITY_TEST_API_KEY must be provided by the operator.
"""
import json
import os
import sys
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

BASE = "https://generativelanguage.googleapis.com/v1beta/interactions"
AGENT = "antigravity-preview-09-2026"
MODEL = "gemini-4-hydrogen"
TERMINAL = {"completed", "failed", "incomplete", "cancelled", "canceled", "requires_action"}
PROMPT = (
    "Synthetic test of an audiovisual supervisor. A 60-second film has five scenes "
    "and 69.86 seconds of measured narration after a rate increase. Return only a "
    "compact JSON object with diagnosis, action, verification. Keep supported claims "
    "and all five scenes, avoid blind retries, and require actual TTS measurement. "
    "Do not access the web, execute code, use tools, or make changes."
)

def call(key, url, payload=None):
    req = Request(url, data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urlopen(req, timeout=30) as response:
        return json.load(response)

def run():
    key = os.getenv("ANTIGRAVITY_TEST_API_KEY")
    if not key:
        print("Missing ANTIGRAVITY_TEST_API_KEY. No request made.")
        return 2
    payload = {
        "agent": AGENT, "input": PROMPT, "background": True,
        "agent_config": {"type": "antigravity", "model": MODEL, "max_total_tokens": 2048},
        "environment": {"type": "remote", "network": "disabled"}, "tools": [],
    }
    try:
        result = call(key, BASE, payload)
        ident = result.get("id")
        for _ in range(24):
            status = result.get("status", "unknown")
            print(json.dumps({"status": status, "interaction_id": ident}))
            if status in TERMINAL:
                if status == "completed":
                    print(json.dumps({"steps": result.get("steps", []),
                                      "outputs": result.get("outputs", []),
                                      "usage": result.get("usage", {})}, ensure_ascii=False))
                    return 0
                return 1
            if not ident:
                return 1
            time.sleep(5)
            result = call(key, BASE + "/" + ident)
        print("Local polling limit reached. No retry or second interaction created.")
        return 1
    except HTTPError as exc:
        # Never print credentials, request headers, or raw upstream errors.
        print(json.dumps({"http_status": exc.code, "diagnosis": {
            400: "invalid_request", 401: "authentication_failed", 403: "access_denied",
            404: "agent_or_interaction_unavailable", 429: "quota_or_rate_limit"
        }.get(exc.code, "provider_error")}))
        return 1
    except (URLError, TimeoutError, ValueError):
        print("Network, timeout or response parsing error. No automatic retry.")
        return 1

if __name__ == "__main__":
    sys.exit(run())
