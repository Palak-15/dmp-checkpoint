"""Train child 3 (Record): flan-t5-small on the parent's one-line reasons.

    python -m children.record.train [--epochs 3]
"""
import argparse
import json
import random

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

from children.data import device, free_cache, load_labeled, split
from children.record.model import BASE, OUT_DIR, reason_body, source_text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--bs", type=int, default=4)  # 16 runs out of memory on an 8 GB Mac
    ap.add_argument("--accum", type=int, default=4)  # effective batch 16
    ap.add_argument("--lr", type=float, default=5e-4)
    a = ap.parse_args()
    torch.manual_seed(0)
    dev = device()

    train, val = split(load_labeled())
    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForSeq2SeqLM.from_pretrained(BASE).to(dev)

    def pairs(rs):
        return [(source_text(r["text"], r["parent"]["decision"], r["parent"]["rule"], r["parent"]["intent"]),
                 reason_body(r["parent"]["reason"])) for r in rs]
    tr, va = pairs(train), pairs(val)

    def collate(chunk):
        x = tok([s for s, _ in chunk], padding=True, truncation=True, max_length=384, return_tensors="pt")
        y = tok([t for _, t in chunk], padding=True, truncation=True, max_length=64, return_tensors="pt").input_ids
        y[y == tok.pad_token_id] = -100
        return {k: v.to(dev) for k, v in x.items()}, y.to(dev)

    opt = torch.optim.AdamW(model.parameters(), lr=a.lr)
    n_batches = (len(tr) + a.bs - 1) // a.bs
    total = a.epochs * ((n_batches + a.accum - 1) // a.accum)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=total, pct_start=0.1)
    log = []
    print(f"train {len(tr)} val {len(va)} device {dev}")
    for ep in range(a.epochs):
        random.Random(ep).shuffle(tr)
        model.train()
        for b in range(n_batches):
            x, y = collate(tr[b * a.bs:(b + 1) * a.bs])
            (model(**x, labels=y).loss / a.accum).backward()
            if (b + 1) % a.accum == 0 or b + 1 == n_batches:
                opt.step(); sched.step(); opt.zero_grad()
            free_cache(dev)
            if (b + 1) % 100 == 0:
                print(f"ep {ep} batch {b + 1}/{n_batches}", flush=True)
        model.eval()
        with torch.no_grad():
            vl = [model(**x, labels=y).loss.item() for x, y in (collate(va[i:i + 8]) for i in range(0, len(va), 8))]
        log.append({"epoch": ep, "val_loss": round(sum(vl) / len(vl), 4)})
        print(log[-1], flush=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(OUT_DIR); tok.save_pretrained(OUT_DIR)
    (OUT_DIR / "train_log.json").write_text(json.dumps({"args": vars(a), "log": log, "n_train": len(tr)}, indent=1))
    print("saved", OUT_DIR)


if __name__ == "__main__":
    main()
