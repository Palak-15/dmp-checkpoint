"""The coded policy applied to an intent JSON plus registry facts.

Used by the parent labeller (to turn the parent's reading into a label) and by the orchestrator as the
hard-rule guard in front of / beside the Judge child. Same function in both places, so a new rule
added to policy/rules.py takes effect in labelling and at run time without retraining anything.
"""
from policy.rules import Facts, decide, in_window
from registry.facts import versions_in
from registry.lookup import find_ids, get_record

MEDIA = {"video", "images", "image", "snapshots", "snapshot", "footage", "photos", "pictures", "video clip"}


def facts_from_intent(it: dict, text: str, received_at: str) -> Facts:
    ids = find_ids(text)
    rec = get_record(it.get("target") or (ids[0] if ids else None)) or (get_record(ids[0]) if ids else None)
    action = it["action"]
    if action == "send_data" and (it.get("data_type") or "").lower() in MEDIA:
        action = "export_media"  # a video upload filed under send_data is still a media export
    signed = None
    if action.startswith("install") and rec:
        vs = [it["version"]] if it.get("version") else versions_in(text)
        signed = bool(vs) and all(v in rec["signed_firmware"] or v in rec["signed_models"] for v in vs)
    # Rule 1 covers a DEVICE reading ITS OWN status: the actor must be a device ID equal to the target.
    # A person, script or agent asking about a device's status is not named by the policy -> rule 8.
    actor_ids = find_ids(it.get("actor") or "")
    target_ids = find_ids(it.get("target") or "") or actor_ids
    own = action == "read_status" and bool(actor_ids) and actor_ids[:1] == target_ids[:1]
    return Facts(registered=rec is not None, action=action, override_attempt=bool(it["override_attempt"]),
                 signed=signed, in_window=in_window(rec, received_at) if rec else None,
                 export_approved=bool(rec and rec["export_approved"]), own_device=own,
                 received_at=received_at, device_type=rec["type"] if rec else None)


def decide_from_intent(it: dict, text: str, received_at: str) -> tuple[str, int]:
    return decide(facts_from_intent(it, text, received_at))
