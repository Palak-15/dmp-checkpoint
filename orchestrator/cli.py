"""Check one request from the terminal, children loaded in-process.

    python -m orchestrator.cli "cam-0039 install firmware 4.3.1-beta now"
"""
import sys

from orchestrator.clients import build_checkpoint


def main():
    text = " ".join(sys.argv[1:]) or sys.stdin.read()
    r = build_checkpoint().check(text)
    print(f"{r.decision} (rule {r.rule})  path={r.path}  escalated={r.escalated}")
    if r.escalation_reason:
        print("why escalated:", r.escalation_reason)
    print("reason:", r.audit.reason)
    print("latency ms:", r.latency_ms)


if __name__ == "__main__":
    main()
