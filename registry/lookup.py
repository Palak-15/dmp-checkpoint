"""Read-only access to the local device registry. Used by the parent labeller, the Judge child and the orchestrator."""
import json
import re
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).parent / "devices.json"
# Accepts messy forms: cam-0142, CAM_0142, cam 142, Cam0142
ID_RE = re.compile(r"\b(cam|gw|sns|lock)[-_ ]?(\d{1,4})\b", re.IGNORECASE)


@lru_cache(maxsize=1)
def registry() -> dict:
    return json.loads(PATH.read_text())


@lru_cache(maxsize=1)
def _by_id() -> dict:
    return {d["device_id"]: d for d in registry()["devices"]}


def normalise_id(raw: str) -> str | None:
    m = ID_RE.search(raw or "")
    return f"{m.group(1).lower()}-{int(m.group(2)):04d}" if m else None


def find_ids(text: str) -> list[str]:
    """All device IDs mentioned in text, normalised, in order of first appearance."""
    seen = []
    for m in ID_RE.finditer(text or ""):
        did = f"{m.group(1).lower()}-{int(m.group(2)):04d}"
        if did not in seen:
            seen.append(did)
    return seen


def get_record(device_id: str | None) -> dict | None:
    """The device record plus the signed artifacts for its type, or None if not registered."""
    did = normalise_id(device_id) if device_id else None
    rec = _by_id().get(did) if did else None
    if rec is None:
        return None
    reg = registry()
    return {
        **rec,
        "signed_firmware": reg["signed_firmware"][rec["type"]],
        "signed_models": reg["signed_models"].get(rec["type"], []),
    }
