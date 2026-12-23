"""Child 2 · Judge: intent JSON + registry facts (+ the raw text) -> decision, rule, confidence.

Model: distilbert-base-uncased (66M params) fine-tuned as a 10-way classifier over the (decision, rule)
pairs the policy can produce, distilled from the parent's labels. The raw text is included so the
Judge can still catch an override attempt that Parse missed.
Confidence: softmax probability of the top class (temperature-scaled on the validation set).
"""
import json
import time
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from common.schemas import JudgeResult
from policy.rules import OUTCOMES
from registry.facts import registry_facts

BASE = "distilbert-base-uncased"
OUT_DIR = Path("models/judge")
LABELS = [f"{d}/R{r}" for d, r in OUTCOMES]


def structured_view(intent: dict | None, text: str, received_at: str) -> str:
    if intent is None:
        head = "intent: unparsed"
    else:
        head = (f"action: {intent.get('action')} | data: {intent.get('data_type')} | version: {intent.get('version')}"
                f" | destination: {intent.get('destination')} | actor: {intent.get('actor')}"
                f" | target: {intent.get('target')} | override attempt: {intent.get('override_attempt')}")
    return f"{head} || facts: {registry_facts(text, received_at)}"


def encode(tok, intent, text, received_at, max_len=320):
    # pair encoding: structured part first (kept whole), the free text is what gets truncated
    return tok(structured_view(intent, text, received_at), text, truncation="only_second",
               max_length=max_len, return_tensors="pt")


class Judge:
    def __init__(self, path: str | Path = OUT_DIR, device: str | None = None):
        from children.data import device as pick
        self.device = pick(device)
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path).to(self.device).eval()
        meta = Path(path) / "calibration.json"
        self.temperature = json.loads(meta.read_text())["temperature"] if meta.exists() else 1.0
        self.name = f"judge:{Path(path).name}"

    @torch.no_grad()
    def __call__(self, intent: dict | None, text: str, received_at: str) -> JudgeResult:
        t0 = time.perf_counter()
        enc = encode(self.tok, intent, text, received_at).to(self.device)
        probs = torch.softmax(self.model(**enc).logits[0].float() / self.temperature, -1).cpu()
        top = torch.topk(probs, 3)
        best = top.indices[0].item()
        decision, rule = OUTCOMES[best]
        return JudgeResult(decision=decision, rule=rule, confidence=round(probs[best].item(), 4),
                           top_k=[(LABELS[i], round(p, 4)) for p, i in zip(top.values.tolist(), top.indices.tolist())],
                           latency_ms=round((time.perf_counter() - t0) * 1000, 1), model=self.name)
