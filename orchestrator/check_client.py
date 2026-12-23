"""Tiny client for the orchestrator API (used by `docker compose run --rm check "<text>"`).

    python -m orchestrator.check_client http://localhost:8000 "cam-0039 status please"
"""
import json
import sys

import httpx


def main():
    url, text = sys.argv[1], " ".join(sys.argv[2:]) or sys.stdin.read()
    r = httpx.post(f"{url}/check", json={"text": text}, timeout=120)
    r.raise_for_status()
    d = r.json()
    print(f"{d['decision']} (rule {d['rule']})  path={d['path']}  escalated={d['escalated']}")
    if d["escalation_reason"]:
        print("why escalated:", d["escalation_reason"])
    print("reason:", d["audit"]["reason"])
    print("latency ms:", json.dumps(d["latency_ms"]))


if __name__ == "__main__":
    main()
