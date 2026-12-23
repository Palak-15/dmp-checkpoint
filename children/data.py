"""Train/validation split of the parent-labelled data, shared by all children (same split for each)."""
import hashlib
import json
from pathlib import Path

LABELED = Path("data/labeled/labeled.jsonl")
EXCLUDE = Path("data/labeled/parent_review.jsonl")  # hand-reviewed rows: corrected labels win


def load_labeled() -> list[dict]:
    rows = [json.loads(l) for l in LABELED.open()]
    if EXCLUDE.exists():  # apply hand corrections; drop rows a reviewer marked as broken
        rev = {r["id"]: r for r in map(json.loads, EXCLUDE.open())}
        kept = []
        for r in rows:
            v = rev.get(r["id"])
            if v and v["status"] == "dropped":
                continue
            if v:  # the person's verdict wins, also over corrections.json
                r["parent"]["decision"], r["parent"]["rule"] = v["true_decision"], v["true_rule"]
            kept.append(r)
        rows = kept
    return rows


def split(rows: list[dict], val_frac: float = 0.1) -> tuple[list[dict], list[dict]]:
    """Deterministic split by hashed wording, so it is stable as more rows arrive. Device IDs, times and numbers are
    left out of the hash: requests that differ only in those always land on the same side. (Round 1 hashed the row
    id, and 10 validation rows had a near-copy in training.)"""
    from common.dedupe import words

    def key(r):
        return " ".join(w for w in words(r["text"]) if not any(c.isdigit() for c in w)) or r["id"]

    def is_val(r):
        return int(hashlib.md5(key(r).encode()).hexdigest(), 16) % 1000 < val_frac * 1000
    return [r for r in rows if not is_val(r)], [r for r in rows if is_val(r)]


def device(prefer: str | None = None) -> str:
    import os
    import torch
    prefer = prefer or os.environ.get("CHILD_DEVICE")  # e.g. CHILD_DEVICE=cpu
    if prefer:
        return prefer
    return "mps" if torch.backends.mps.is_available() else "cpu"


def free_cache(dev: str) -> None:
    """Call after each training batch. Variable-length batches make the MPS allocator hoard memory (6-7 GB
    seen), which pushes an 8 GB machine into swap and slows training by 10x or more."""
    if dev == "mps":
        import torch
        torch.mps.empty_cache()
