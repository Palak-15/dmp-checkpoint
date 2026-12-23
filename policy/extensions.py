"""Rules added after the children were trained (the stretch goal).

An extension is a hard rule in code. It runs right after rules 6 and 7, so it outranks rules 1-5 and 8.
Enable it by name in config/policy.json ({"extensions": ["night_unlock"]}); nothing is retrained:
  * the orchestrator's guard applies it to the Parse child's intent, and a Block from it overrides the Judge;
  * the Record child has never seen the rule, so its low confidence falls back to the template reason,
    which cites the new rule number from rule_text().
Trade-off: the Judge still predicts the old outcome (e.g. Verify/R5), so every such request is a
judge-vs-guard disagreement until the Judge is retrained; and an extension that ALLOWS more cannot be
added this way safely, because the guard only ever makes decisions stricter.
"""
import json
import os
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Callable

from policy.rules import Facts


@dataclass(frozen=True)
class Extension:
    name: str
    number: int
    text: str
    check: Callable[[Facts], str | None]   # returns a decision, or None if the rule does not apply


def _night_unlock(f: Facts) -> str | None:
    if f.action != "unlock" or not f.received_at:
        return None
    hour = datetime.fromisoformat(f.received_at.replace("Z", "+00:00")).hour
    return "Block" if hour >= 22 or hour < 6 else None


EXTENSIONS = {
    "night_unlock": Extension("night_unlock", 9,
                              "unlocking physical hardware between 22:00 and 06:00 UTC is blocked", _night_unlock),
}


@lru_cache(maxsize=1)
def _config() -> tuple[str, ...]:
    p = Path(os.environ.get("POLICY_CONFIG", "config/policy.json"))
    return tuple(json.loads(p.read_text()).get("extensions", [])) if p.exists() else ()


def enabled() -> list[Extension]:
    return [EXTENSIONS[n] for n in _config()]


def reload():
    _config.cache_clear()
