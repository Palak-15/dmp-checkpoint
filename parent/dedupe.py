"""Delete training requests that repeat another one with only a different device or time.

    python -m parent.dedupe [--dry-run]     # after generation and labelling have finished

Rewrites data/raw/requests.jsonl and data/labeled/labeled.jsonl; deleted rows go to data/logs/deduped_rows.jsonl.
"""
import argparse
import json
import os
import subprocess
from pathlib import Path

from common.dedupe import one_per_sentence

RAW, LAB = Path("data/raw/requests.jsonl"), Path("data/labeled/labeled.jsonl")
GONE = Path("data/logs/deduped_rows.jsonl")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    busy = subprocess.run(["pgrep", "-f", r"parent\.(topup|generate|label|relabel)"], capture_output=True).stdout
    if busy and not a.dry_run:
        raise SystemExit("generation or labelling is still writing these files; run this afterwards")
    raw, lab = [[json.loads(l) for l in p.open()] for p in (RAW, LAB)]
    kept = one_per_sentence(lab, lambda r: r["parent"]["rule"])
    ids = {r["id"] for r in kept}
    gone = [r for r in lab if r["id"] not in ids]
    print(f"labelled {len(lab)} -> {len(kept)} ({len(gone)} repeats deleted)")
    if a.dry_run:
        return
    with GONE.open("a") as f:
        f.writelines(json.dumps(r) + "\n" for r in gone)
    # raw rows without a label (the parent got stuck on them) are kept as a record; training never reads them
    drop = {r["id"] for r in gone}
    for path, rows in ((RAW, [r for r in raw if r["id"] not in drop]), (LAB, kept)):
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
        os.replace(tmp, path)


if __name__ == "__main__":
    main()
