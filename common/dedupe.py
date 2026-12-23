"""Keep one row per sentence. Two requests are the same sentence if they differ only in device ID or time."""
import re
from collections import Counter, defaultdict


def words(text: str) -> list[str]:
    """Lower-case words with device IDs and timestamps replaced by placeholders."""
    t = re.sub(r"\b(cam|gw|sns|lock)[-_ ]?\d+\b", " device ", text.lower())
    t = re.sub(r"\d{4}-\d\d-\d\dt[\d:]+z", " time ", t)
    return re.sub(r"\W+", " ", t).split()


def sentence(text: str) -> str:
    return " ".join(words(text))


def one_per_sentence(rows: list[dict], rule_of) -> list[dict]:
    """The same sentence can have different right answers (unknown device, maintenance window). From each group keep
    the row whose rule is rarest among the rows kept so far, so no rule loses its coverage. Order is preserved."""
    groups = defaultdict(list)
    for r in rows:
        groups[sentence(r["text"])].append(r)
    keep, count = set(), Counter()
    for g in groups.values():
        if len(g) == 1:
            keep.add(g[0]["id"]); count[rule_of(g[0])] += 1
    for g in groups.values():
        if len(g) > 1:
            best = min(g, key=lambda r: count[rule_of(r)])
            keep.add(best["id"]); count[rule_of(best)] += 1
    return [r for r in rows if r["id"] in keep]
