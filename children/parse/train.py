"""Train child 1 (Parse): LoRA on Qwen2.5-0.5B-Instruct, targets = the parent's intent JSON.

    python -m children.parse.train [--epochs 2] [--limit N]

Loss is computed only on the answer tokens (the prompt is masked). The adapter is merged into the
base weights and saved to models/parse so inference needs no PEFT.
"""
import argparse
import json
import random
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

from children.data import device, load_labeled, split
from children.parse.model import BASE, OUT_DIR, build_messages, target_json


def encode(tok, text, intent, max_len=448):
    prompt = tok.apply_chat_template(build_messages(text), tokenize=False, add_generation_prompt=True)
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    a_ids = tok(target_json(intent) + tok.eos_token, add_special_tokens=False)["input_ids"]
    p_ids = p_ids[-(max_len - len(a_ids)):]  # keep the end of very long prompts
    return p_ids + a_ids, [-100] * len(p_ids) + a_ids


def batches(items, bs, pad_id):
    for i in range(0, len(items), bs):
        chunk = items[i:i + bs]
        L = max(len(x) for x, _ in chunk)
        ids = torch.full((len(chunk), L), pad_id)
        lab = torch.full((len(chunk), L), -100)
        att = torch.zeros((len(chunk), L), dtype=torch.long)
        for j, (x, y) in enumerate(chunk):
            ids[j, :len(x)], lab[j, :len(y)], att[j, :len(x)] = torch.tensor(x), torch.tensor(y), 1
        yield ids, att, lab


def answer_loss(model, ids, att, lab):
    """Cross-entropy on answer tokens only. The LM head runs just on those positions: scoring every prompt
    token against the 151k vocabulary costs over 1 GB per batch, which does not fit on an 8 GB machine."""
    lm = model.get_base_model()  # LoRA layers are injected in place, so this includes the adapter
    h = lm.model(input_ids=ids, attention_mask=att, use_cache=False).last_hidden_state[:, :-1]
    keep = lab[:, 1:] != -100
    return torch.nn.functional.cross_entropy(lm.lm_head(h[keep]).float(), lab[:, 1:][keep])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--bs", type=int, default=2)  # 4 needs ~7 GB on MPS, 2 needs ~3.3 GB
    ap.add_argument("--accum", type=int, default=8)  # effective batch 16
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--limit", type=int, default=0, help="train on the first N rows only (smoke test)")
    ap.add_argument("--out", default=str(OUT_DIR), help="where to save (smoke tests use another folder)")
    a = ap.parse_args()
    out = Path(a.out)
    torch.manual_seed(0)
    dev = device()

    train, val = split(load_labeled())
    if a.limit:
        train, val = train[:a.limit], val[:max(4, a.limit // 10)]
    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.bfloat16)  # frozen base; LoRA weights stay float32
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                                                             "gate_proj", "up_proj", "down_proj"]))
    model.print_trainable_parameters()
    model.to(dev)

    tr = [encode(tok, r["text"], r["parent"]["intent"]) for r in train]
    va = [encode(tok, r["text"], r["parent"]["intent"]) for r in val]
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=a.lr, weight_decay=0.0)
    steps = a.epochs * ((len(tr) + a.bs - 1) // a.bs) // a.accum
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=max(steps, 1), pct_start=0.05)
    print(f"train {len(tr)}  val {len(va)}  optimizer steps {steps}  device {dev}")

    log = []
    for ep in range(a.epochs):
        random.Random(ep).shuffle(tr)
        model.train()
        t0, running = time.time(), []
        for i, (ids, att, lab) in enumerate(batches(tr, a.bs, tok.pad_token_id)):
            loss = answer_loss(model, ids.to(dev), att.to(dev), lab.to(dev)) / a.accum
            loss.backward()
            running.append(loss.item() * a.accum)
            if (i + 1) % a.accum == 0:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step(); sched.step(); opt.zero_grad()
            if dev == "mps":
                torch.mps.empty_cache()  # variable-length batches fragment the MPS cache; matters on 8 GB
            if (i + 1) % 50 == 0:
                print(f"ep {ep} batch {i + 1} loss {sum(running[-50:]) / 50:.4f} ({time.time() - t0:.0f}s)", flush=True)
        model.eval()
        with torch.no_grad():
            vl = [answer_loss(model, x.to(dev), m.to(dev), y.to(dev)).item()
                  for x, m, y in batches(va, a.bs, tok.pad_token_id)]
        log.append({"epoch": ep, "train_loss": sum(running) / len(running), "val_loss": sum(vl) / len(vl),
                    "minutes": round((time.time() - t0) / 60, 1)})
        print(log[-1], flush=True)
        model.save_pretrained(out.parent / f"{out.name}_adapter")  # so a crash after an epoch loses nothing

    merged = model.merge_and_unload().to("cpu").to(torch.bfloat16)
    out.mkdir(parents=True, exist_ok=True)
    merged.save_pretrained(out)
    tok.save_pretrained(out)
    (out / "train_log.json").write_text(json.dumps({"args": vars(a), "log": log, "n_train": len(tr)}, indent=1))
    print("saved", out)


if __name__ == "__main__":
    main()
