"""Train child 2 (Judge): DistilBERT classifier distilled from the parent's (decision, rule) labels.

    python -m children.judge.train [--intent-source parent|parse] [--epochs 4]

--intent-source parse feeds the Judge the Parse child's predicted intents for training (run Parse
first: children/judge/parse_cache.jsonl). That trains the Judge on the same noisy input it sees in
production, instead of the parent's clean intents.
"""
import argparse
import json
import random
from collections import Counter
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from children.data import device, free_cache, load_labeled, split
from children.judge.model import BASE, LABELS, OUT_DIR, encode
from policy.rules import OUTCOMES

PARSE_CACHE = Path("children/judge/parse_cache.jsonl")


def label_of(r):
    return OUTCOMES.index((r["parent"]["decision"], r["parent"]["rule"]))


def add_missed_flags(train: list[dict]) -> list[dict]:
    """Add a copy of every flagged trick with the override flag switched off, still labelled Block/R6.

    In round 1 the Judge caught 0 of the 13 tricks that Parse missed: it had learned to trust Parse's flag and not
    read the request. These copies teach it that a trick can arrive unflagged. Training split only."""
    extra = [{**r, "judge_intent": {**r["judge_intent"], "override_attempt": False}} for r in train
             if r["parent"]["rule"] == 6 and r["judge_intent"] and r["judge_intent"]["override_attempt"]]
    return train + extra


def fit_temperature(logits, y):
    """One scalar T minimising validation NLL, so softmax confidence means what it says."""
    t = torch.ones(1, requires_grad=True)
    opt = torch.optim.LBFGS([t], lr=0.05, max_iter=200)

    def step():
        opt.zero_grad()
        loss = torch.nn.functional.cross_entropy(logits / t.clamp(min=0.05), y)
        loss.backward()
        return loss
    opt.step(step)
    return float(t.clamp(min=0.05).item())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--bs", type=int, default=16)
    ap.add_argument("--lr", type=float, default=4e-5)
    ap.add_argument("--intent-source", choices=["parent", "parse"], default="parent")
    a = ap.parse_args()
    torch.manual_seed(0)
    dev = device()

    rows = load_labeled()
    if a.intent_source == "parse":
        cache = {r["id"]: r["intent"] for r in map(json.loads, PARSE_CACHE.open())}
        for r in rows:
            r["judge_intent"] = cache.get(r["id"])
    else:
        for r in rows:
            r["judge_intent"] = r["parent"]["intent"]
    train, val = split(rows)
    train = add_missed_flags(train)
    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForSequenceClassification.from_pretrained(
        BASE, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id={l: i for i, l in enumerate(LABELS)})
    model.to(dev)

    def enc_all(rs):
        return [({k: v[0] for k, v in encode(tok, r["judge_intent"], r["text"], r["received_at"]).items()},
                 label_of(r)) for r in rs]
    tr, va = enc_all(train), enc_all(val)
    counts = Counter(y for _, y in tr)
    # inverse-frequency class weights (capped) so rare outcomes like Allow/R4 are not ignored
    w = torch.tensor([min(5.0, len(tr) / (len(LABELS) * max(counts.get(i, 0), 1))) for i in range(len(LABELS))])
    print(f"train {len(tr)} val {len(va)} classes {dict(sorted(counts.items()))} device {dev}")

    def collate(chunk):
        b = tok.pad([x for x, _ in chunk], return_tensors="pt")
        return {k: v.to(dev) for k, v in b.items()}, torch.tensor([y for _, y in chunk], device=dev)

    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    total = a.epochs * ((len(tr) + a.bs - 1) // a.bs)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=total, pct_start=0.1)
    lossf = torch.nn.CrossEntropyLoss(weight=w.to(dev))
    best, log = -1, []
    for ep in range(a.epochs):
        random.Random(ep).shuffle(tr)
        model.train()
        for i in range(0, len(tr), a.bs):
            x, y = collate(tr[i:i + a.bs])
            loss = lossf(model(**x).logits, y)
            loss.backward(); opt.step(); sched.step(); opt.zero_grad()
            free_cache(dev)
        model.eval()
        logits, ys = [], []
        with torch.no_grad():
            for i in range(0, len(va), 64):
                x, y = collate(va[i:i + 64])
                logits.append(model(**x).logits.float().cpu()); ys.append(y.cpu())
        logits, ys = torch.cat(logits), torch.cat(ys)
        acc = (logits.argmax(-1) == ys).float().mean().item()
        log.append({"epoch": ep, "val_acc": round(acc, 4)})
        print(log[-1], flush=True)
        if acc > best:
            best = acc
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(OUT_DIR); tok.save_pretrained(OUT_DIR)
            T = fit_temperature(logits, ys)
            (OUT_DIR / "calibration.json").write_text(json.dumps({"temperature": T, "epoch": ep, "val_acc": acc}))
    (OUT_DIR / "train_log.json").write_text(json.dumps({"args": vars(a), "log": log, "n_train": len(tr)}, indent=1))
    print("best val acc", best, "saved", OUT_DIR)


if __name__ == "__main__":
    main()
