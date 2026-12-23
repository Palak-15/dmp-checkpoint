"""Append-only audit log (hash-chained, so edits or deletions are detectable) and the human review queue."""
import hashlib
import json
import threading
from pathlib import Path

GENESIS = "0" * 64


class AuditLog:
    def __init__(self, path: str | Path = "var/audit.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._last = self._tail_hash()

    def _tail_hash(self) -> str:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return GENESIS
        *_, last = self.path.read_text().splitlines()
        return json.loads(last)["hash"]

    def append(self, record, extra: dict | None = None) -> dict:
        with self._lock:
            entry = {**record.model_dump(), **(extra or {}), "prev_hash": self._last}
            body = json.dumps(entry, sort_keys=True, separators=(",", ":"))
            entry["hash"] = hashlib.sha256(body.encode()).hexdigest()
            with self.path.open("a") as f:
                f.write(json.dumps(entry) + "\n")
            self._last = entry["hash"]
            return entry

    def tail(self, n: int = 20) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text().splitlines()[-n:]]

    def verify(self) -> tuple[bool, int]:
        """Recompute the chain. Returns (ok, index of the first bad entry or number of entries)."""
        prev = GENESIS
        lines = self.path.read_text().splitlines() if self.path.exists() else []
        for i, line in enumerate(lines):
            e = json.loads(line)
            h = e.pop("hash")
            body = json.dumps(e, sort_keys=True, separators=(",", ":"))
            if e["prev_hash"] != prev or hashlib.sha256(body.encode()).hexdigest() != h:
                return False, i
            prev = h
        return True, len(lines)


class HumanQueue:
    """Requests the checkpoint would not decide on its own. A person resolves them later."""

    def __init__(self, path: str | Path = "var/human_queue.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def push(self, resp, text: str):
        with self._lock, self.path.open("a") as f:
            f.write(json.dumps({"request_id": resp.request_id, "text": text,
                                "received_at": resp.audit.received_at, "held_as": resp.decision,
                                "path": resp.path, "why": resp.escalation_reason,
                                "judge_top": resp.judge.top_k if resp.judge else None,
                                "status": "open"}) + "\n")

    def items(self, status: str | None = "open") -> list[dict]:
        if not self.path.exists():
            return []
        rows = [json.loads(l) for l in self.path.read_text().splitlines()]
        return [r for r in rows if status is None or r["status"] == status]
