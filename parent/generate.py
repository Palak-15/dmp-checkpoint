"""Step 1: the parent writes request text for sampled scenarios.

    python -m parent.generate --n 2400

Appends to data/raw/requests.jsonl and resumes where it stopped (safe to Ctrl-C).
Each row keeps the hidden scenario spec, including the expected label, for later auditing.
"""
import argparse
import json
import random
import re
from pathlib import Path

from tqdm import tqdm

from parent.client import PARENT_MODEL, chat_json
from parent.prompts import GEN_SCHEMA, GEN_SYSTEM, gen_prompt
from parent.specs import sample_spec
from registry.lookup import find_ids

OUT = Path("data/raw/requests.jsonl")


def norm(t: str) -> str:
    return re.sub(r"\W+", " ", t.lower()).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2400, help="total requests wanted in the file")
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    Path("data/raw/.generation_done").unlink(missing_ok=True)
    done = [json.loads(l) for l in OUT.open()] if OUT.exists() else []
    seen = {norm(r["text"]) for r in done}
    rng = random.Random(args.seed)
    # Re-draw specs deterministically so a resumed run continues the same sequence.
    idx = 0
    specs_done = {r["id"] for r in done}
    bar = tqdm(total=args.n, initial=len(done), desc="generate")
    with OUT.open("a") as f:
        while len(done) < args.n:
            spec = sample_spec(rng, idx)
            idx += 1
            if spec["id"] in specs_done:
                continue
            try:
                out, secs = chat_json(GEN_SYSTEM, gen_prompt(spec), GEN_SCHEMA, temperature=0.9, seed=idx,
                                      max_tokens=300)
            except RuntimeError as e:
                tqdm.write(f"skip {spec['id']}: {e}")
                continue
            text = (out.get("text") or "").strip()
            if len(text) < 5 or norm(text) in seen:
                continue  # empty or exact duplicate: skip, the next spec replaces it
            if spec["device_id"] not in find_ids(text):
                continue  # the parent dropped or garbled the device ID: the text no longer matches its spec
            seen.add(norm(text))
            row = {"id": spec["id"], "text": text, "received_at": spec["received_at"],
                   "spec": spec, "gen_model": PARENT_MODEL, "gen_seconds": round(secs, 2)}
            f.write(json.dumps(row) + "\n")
            f.flush()
            done.append(row)
            bar.update(1)
    bar.close()
    Path("data/raw/.generation_done").write_text(str(len(done)))


if __name__ == "__main__":
    main()
