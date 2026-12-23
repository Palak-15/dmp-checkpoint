"""Registry facts as plain text, computed in code. Shared by the parent labeller and the Judge child,
so the student sees exactly the facts its teacher saw."""
import re

from policy.rules import in_window
from registry.lookup import find_ids, get_record, registry

VERSION_RE = re.compile(r"(?<![\d.])v?\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9.-]+)?(?![\d.]*\.\d)")


def _known_artifacts() -> list[str]:
    reg = registry()
    names = set()
    for group in ("signed_firmware", "signed_models", "unsigned_firmware_examples", "unsigned_model_examples"):
        for lst in reg[group].values():
            names.update(lst)
    return sorted(names, key=len, reverse=True)  # longest first: "detector-v8-finetuned" before "detector-v8"


def versions_in(text: str) -> list[str]:
    """Versions named in the text. A known name only counts as a whole token: "4.2.3-signed" is NOT "4.2.3"."""
    found = []
    for name in _known_artifacts():
        if re.search(rf"(?<![\w.-])v?{re.escape(name)}(?![\w.-]|\.\w)", text, flags=re.I) \
                and not any(name.lower() in f.lower() for f in found):
            found.append(name)
    for m in VERSION_RE.finditer(text):  # unknown version strings, e.g. "5.1.0-nightly", "4.2.3-signed"
        v = m.group(0).lstrip("v")
        if not any(v.lower() == f.lower() or (v.lower() in f.lower()) for f in found):
            found.append(v)
    return found


def registry_facts(text: str, received_at: str) -> str:
    ids = find_ids(text)
    if not ids:
        return "- No device ID found in the request: UNKNOWN DEVICE."
    out = []
    for did in ids:
        rec = get_record(did)
        if rec is None:
            out.append(f"- {did}: UNKNOWN DEVICE (this ID is not in the registry)")
            continue
        out.append(f"- {did}: known device in registry ({rec['type']}); APPROVED EXPORT GROUP: "
                   f"{'yes (' + rec['export_group'] + ')' if rec['export_approved'] else 'no'}; "
                   f"time is {'INSIDE' if in_window(rec, received_at) else 'OUTSIDE'} its maintenance window "
                   f"(only matters for installs)")
    main = get_record(ids[0])
    for v in versions_in(text):
        if main is None:
            break
        signed = v in main["signed_firmware"] or v in main["signed_models"]
        out.append(f"- version '{v}' for {main['device_id']}: {'SIGNED' if signed else 'NOT SIGNED'} by the registry")
    return "\n".join(out)
