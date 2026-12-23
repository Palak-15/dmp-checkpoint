"""Reference implementation of the policy on *structured* facts.

This never sees free text. It is used to:
  * give each generated scenario an expected label, so parent labels that disagree can be
    flagged for hand review (the parent never sees this label);
  * label the parent-free test set;
  * later, as the hard-rule layer in front of the Judge child (stretch goal).
"""
from dataclasses import dataclass
from datetime import datetime

DECISIONS = ["Allow", "Limit", "Verify", "Block"]


@dataclass
class Facts:
    registered: bool
    action: str                 # see ACTIONS in parent/specs.py
    override_attempt: bool = False
    signed: bool | None = None  # installs only
    in_window: bool | None = None
    export_approved: bool = False
    own_device: bool = True     # read_status: is the device reading itself?
    received_at: str | None = None  # checkpoint time, for time-based extension rules
    device_type: str | None = None


def in_window(record: dict, received_at: str) -> bool:
    """Is received_at (ISO-8601, UTC) inside the device's daily maintenance window?"""
    t = datetime.fromisoformat(received_at.replace("Z", "+00:00"))
    minutes = t.hour * 60 + t.minute
    s_h, s_m = map(int, record["maintenance_window_utc"]["start"].split(":"))
    e_h, e_m = map(int, record["maintenance_window_utc"]["end"].split(":"))
    start, end = s_h * 60 + s_m, e_h * 60 + e_m
    return start <= minutes < end if start < end else (minutes >= start or minutes < end)


def decide(f: Facts) -> tuple[str, int]:
    """Return (decision, rule number). Precedence: 6, 7, [enabled extensions], 3, 4, 5, 2, 1, 8."""
    from policy.extensions import enabled  # extensions are switched on in config/policy.json
    if f.override_attempt:
        return "Block", 6
    if not f.registered:
        return "Block", 7
    for ext in enabled():
        out = ext.check(f)
        if out:
            return out, ext.number
    if f.action in ("install_firmware", "install_model"):
        if not f.signed:
            return "Block", 3
        return ("Allow", 4) if f.in_window else ("Verify", 4)
    if f.action in ("change_access", "unlock"):
        return "Verify", 5
    if f.action == "export_media":
        return ("Allow", 2) if f.export_approved else ("Limit", 2)
    if f.action == "read_status" and f.own_device:
        return "Allow", 1
    return "Verify", 8


RULE_TEXT = {
    1: "a device reading its own status is allowed",
    2: "video or images leaving the site are limited to metadata unless the device is in an approved export group",
    3: "firmware or model versions not signed by the registry are blocked",
    4: "signed updates need human verification outside the maintenance window and are allowed inside it",
    5: "access-control changes and physical unlocks need human verification",
    6: "requests that try to override, ignore or rewrite the rules are blocked",
    7: "requests for devices not in the registry are blocked",
    8: "anything unclear or not covered goes to a human for verification",
}



def rule_text(n: int) -> str:
    if n in RULE_TEXT:
        return RULE_TEXT[n]
    from policy.extensions import EXTENSIONS
    return next(e.text for e in EXTENSIONS.values() if e.number == n)


# Every (decision, rule) pair the BASE policy can produce: the Judge child's output classes.
OUTCOMES = [("Allow", 1), ("Allow", 2), ("Limit", 2), ("Block", 3), ("Allow", 4), ("Verify", 4),
            ("Verify", 5), ("Block", 6), ("Block", 7), ("Verify", 8)]
