# Architecture

## 1. Training time: the parent teaches the children

```mermaid
flowchart TB
    subgraph gen["Data generation (offline, local Ollama)"]
        SPEC["Scenario sampler<br/>parent/specs.py<br/><i>code picks what a request is about:<br/>class balance, 19% injections</i>"]
        P1["Parent · write<br/>Qwen2.5-7B-Instruct Q4_K_M<br/>7.6B params, 4.7 GB"]
        SPEC -- scenario --> P1
        P1 -- "request text (10 styles)" --> RAW[("data/raw<br/>2,605 requests")]
    end

    subgraph lab["Labelling"]
        REG[("Device registry<br/>92 devices")]
        FACTS["Registry facts<br/>registry/facts.py<br/><i>code: registered? signed?<br/>in window? export approved?</i>"]
        PA["Parent · read<br/>intent JSON"]
        PB["Parent · override check ×2<br/>yes/no + quoted evidence"]
        POL["Coded policy<br/>policy/engine.py<br/>rules 1-8 (+ extensions)"]
        PC["Parent · explain<br/>one-line reason 'Rule N: …'"]
        RAW --> PA & PB
        REG --> FACTS --> PA
        PA -- intent --> POL
        PB -- override_attempt --> POL
        FACTS --> POL
        POL -- "decision + rule" --> PC
        PC --> LAB[("data/labeled<br/>intent · decision · rule · reason")]
        POL --> LAB
    end

    HR{{"Hand review<br/>~150 parent labels<br/>→ parent error rate"}}
    LAB --> HR --> LAB

    subgraph kids["Children (trained here)"]
        C1["1 · Parse<br/>Qwen2.5-0.5B + LoRA<br/>text → intent"]
        C2["2 · Judge<br/>DistilBERT 66M<br/>intent + facts + text → outcome"]
        C3["3 · Record<br/>flan-t5-small 77M<br/>→ reason sentence"]
    end
    LAB -- "text → intent" --> C1
    C1 -. "predicted intents" .-> C2
    LAB -- "outcome labels" --> C2
    LAB -- "reasons" --> C3

    TEST[("Test sets · 121 + 80<br/>not written by the parent,<br/>never used for training,<br/>hand check pending")]
```

## 2. Run time: the checkpoint (fully offline)

```mermaid
flowchart TB
    IN(["Request text<br/>from a device, script, person or AI agent"]) --> O

    subgraph net["Docker network 'swarm' · internal: true · no route to the internet"]
        O["Orchestrator :8000<br/>stamps received_at · chains children · decides"]
        S1["Parse :8001"]
        S2["Judge :8002"]
        S3["Record :8003"]
        G["Policy guard (code)<br/>rules 1-8 + extensions<br/>on Parse's intent + registry"]
        O -- "{text}" --> S1 -- "ParseResult {intent, confidence}" --> O
        O -- "{intent, text, received_at}" --> S2 -- "JudgeResult {decision, rule, confidence, top_k}" --> O
        O --> G --> O
        O -- "{request, decision, rule, intent}" --> S3 -- "AuditRecord {reason 'Rule N: …'}" --> O
    end

    O --> D{"Decision logic"}
    D -- "Parse invalid / conf < T_parse" --> FB
    D -- "guard Block (rules 3, 6, 7, 9…)" --> BLK["Block"]
    D -- "Judge conf < T_judge" --> FB
    D -- "Judge = guard" --> OUT["Allow / Limit / Verify / Block"]
    D -- "Judge ≠ guard" --> STR["stricter of the two<br/>(never Allow) + flag"]
    FB["Fallback: Verify (rule 8)<br/>do not act"] --> Q[("Human queue")]
    FB -. "ESCALATE=parent (optional, local)" .-> PAR["Parent model"]
    STR --> Q
    BLK & OUT & STR & FB --> AUD[("Audit log<br/>append-only, SHA-256 hash chain")]
```

### What each arrow carries

All child ↔ orchestrator traffic is JSON validated against `common/schemas.py` on both sides
(a schema violation is rejected with HTTP 422). The children never talk to each other, to the
parent, or to anything outside the `swarm` network.

| Stage | Input | Output | Confidence |
|---|---|---|---|
| Parse | `{text}` | `ParseResult{intent, confidence}` | geometric mean of generated-token probabilities; 0 if not valid JSON |
| Judge | `{intent, text, received_at}` | `JudgeResult{decision, rule, confidence, top_k}` | softmax of the top class, temperature-calibrated on validation |
| Guard | intent + registry | `(decision, rule)` | deterministic |
| Record | `{request, decision, rule, intent, confidence}` | `AuditRecord{reason, reason_source, …}` | mean token probability; below threshold → template reason |
