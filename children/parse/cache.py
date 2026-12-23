"""Run the trained Parse child over every labelled request and cache its intents for Judge training.

    python -m children.parse.cache
"""
import json
from pathlib import Path

from tqdm import tqdm

from children.data import load_labeled
from children.parse.model import Parser

OUT = Path("children/judge/parse_cache.jsonl")


def main():
    done = {json.loads(l)["id"] for l in OUT.open()} if OUT.exists() else set()
    parser = Parser()
    with OUT.open("a") as f:
        for r in tqdm([r for r in load_labeled() if r["id"] not in done], desc="parse-cache"):
            res = parser(r["text"])
            f.write(json.dumps({"id": r["id"], "intent": res.intent.model_dump() if res.intent else None,
                                "confidence": res.confidence}) + "\n")


if __name__ == "__main__":
    main()
