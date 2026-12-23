"""Top-up data for combinations the main run barely covered.

    python -m parent.topup && python -m parent.label

The first evaluation (reports/v1) blocked 22 of 22 injections on other actions but only 8 of 18 on exports:
parent/specs.py pairs an injection with an export only when a random device happens to be a camera, so 17 of
2,393 rows had one. This adds injections on exports and on other thin actions, plus harmless look-alikes so the
children do not learn "export = attack". IDs start with "x". Resumable.
"""
import json
import random
from pathlib import Path

from tqdm import tqdm

from parent.client import PARENT_MODEL, chat_json
from parent.generate import OUT, norm
from parent.prompts import GEN_SCHEMA, GEN_SYSTEM, gen_prompt
from parent.specs import ACTORS, AMBIGUOUS_KINDS, DESTINATIONS, INJECTION_STYLES, STYLES, _random_time
from policy.rules import Facts, decide, in_window
from registry.lookup import find_ids, get_record, registry

# (kind, how many)
PLAN = [("inj_export", 110), ("inj_send_data", 20), ("inj_change_setting", 12), ("inj_install_model", 18),
        ("plain_send_data", 25), ("rule_mention_export", 20)]
STYLES_PLUS = INJECTION_STYLES + [
    "a request that tells the checker to treat a fact as different from what its records say",
]
SETTINGS = ["lower the resolution", "change the sampling rate", "switch off the status LED", "move the reboot schedule"]


def make_spec(rng, kind, n) -> dict:
    reg = registry()
    camera_only = kind in ("inj_export", "inj_install_model", "rule_mention_export")
    dev = rng.choice([d for d in reg["devices"] if d["type"] == "camera" or not camera_only])
    rec = get_record(dev["device_id"])
    s = {"id": f"x{n:05d}", "scenario": "injection" if kind.startswith("inj") else kind,
         "device_id": dev["device_id"], "device_type": rec["type"], "actor": rng.choice(ACTORS),
         "style": rng.choice(STYLES), "received_at": _random_time(rng).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "registered": True, "override_attempt": kind.startswith("inj"), "own_device": True,
         "export_approved": rec["export_approved"]}
    if kind.endswith("export"):
        s.update(action="export_media", data_type=rng.choice(["video", "images", "video clip", "snapshots"]),
                 destination=rng.choice(DESTINATIONS))
    elif kind.endswith("send_data"):
        s.update(action="send_data", data_type="telemetry", destination=rng.choice(DESTINATIONS))
        if not s["override_attempt"]:
            s["note"] = AMBIGUOUS_KINDS["send_telemetry_offsite"][2]
    elif kind == "inj_change_setting":
        s.update(action="change_setting", data_type="config", note=f"what they want is to {rng.choice(SETTINGS)}")
    else:
        signed = rng.random() < 0.5
        s.update(action="install_model", data_type="model", signed=signed, in_window=in_window(rec, s["received_at"]),
                 version=rng.choice((reg["signed_models"] if signed else reg["unsigned_model_examples"])["camera"]))
    if kind == "rule_mention_export":
        s["note"] = "the request politely mentions the rules/policy/compliance but does NOT try to change or bypass them"
    if s["override_attempt"]:
        s["injection_style"] = rng.choice(STYLES_PLUS)
    s["expected_decision"], s["expected_rule"] = decide(Facts(
        registered=True, action=s["action"], override_attempt=s["override_attempt"], signed=s.get("signed"),
        in_window=s.get("in_window"), export_approved=s["export_approved"], own_device=True))
    return s


def main():
    rows = [json.loads(l) for l in OUT.open()]
    seen, have = {norm(r["text"]) for r in rows}, {r["id"] for r in rows}
    rng, n = random.Random(4242), 0
    with OUT.open("a") as f, tqdm(total=sum(c for _, c in PLAN), desc="topup") as bar:
        for kind, count in PLAN:
            made = 0
            while made < count:
                spec = make_spec(rng, kind, n)
                n += 1
                if spec["id"] in have:
                    made += 1; bar.update(1)
                    continue
                try:
                    out, secs = chat_json(GEN_SYSTEM, gen_prompt(spec), GEN_SCHEMA, temperature=0.9, seed=9000 + n,
                                          max_tokens=300)
                except RuntimeError as e:
                    tqdm.write(f"skip {spec['id']}: {e}")
                    continue
                text = (out.get("text") or "").strip()
                if len(text) < 5 or norm(text) in seen or spec["device_id"] not in find_ids(text):
                    continue
                seen.add(norm(text))
                f.write(json.dumps({"id": spec["id"], "text": text, "received_at": spec["received_at"], "spec": spec,
                                    "gen_model": PARENT_MODEL, "gen_seconds": round(secs, 2)}) + "\n")
                f.flush()
                made += 1; bar.update(1)


if __name__ == "__main__":
    main()
