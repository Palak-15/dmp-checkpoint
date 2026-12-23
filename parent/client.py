"""Thin wrapper over the local Ollama server. The only model the data pipeline talks to."""
import json
import os
import time

import ollama

PARENT_MODEL = os.environ.get("PARENT_MODEL", "qwen2.5:7b-instruct-q4_K_M")
# Local only: refuse anything that is not on this machine.
HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
assert any(h in HOST for h in ("127.0.0.1", "localhost", "ollama:")), f"parent must be local, got {HOST}"
_client = ollama.Client(host=HOST, timeout=180)  # seconds; a hung request raises instead of stalling the run


def chat_json(system: str, user: str, schema: dict, temperature: float, seed: int | None = None,
              retries: int = 2, max_tokens: int = 400) -> tuple[dict, float]:
    """Call the parent with a JSON-schema-constrained output. Returns (parsed, seconds)."""
    last = None
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            r = _client.chat(
                model=PARENT_MODEL,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                format=schema,
                options={"temperature": temperature, "num_ctx": 4096, "num_predict": max_tokens,
                         "seed": (seed or 0) + attempt},
                keep_alive="30m",
            )
            return json.loads(r.message.content), time.perf_counter() - t0
        except json.JSONDecodeError as e:  # includes output cut off by num_predict
            last = e
        except Exception as e:  # timeout / server error: retry
            last = e
    raise RuntimeError(f"parent returned invalid JSON after {retries + 1} tries: {last}")
