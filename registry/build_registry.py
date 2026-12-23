"""Build the synthetic local device registry (registry/devices.json).

Seeded, so the registry is identical on every machine. Also writes a list of
well-formed device IDs that are deliberately NOT registered (for rule 7).
"""
import json
import random
from pathlib import Path

SEED = 7
OUT = Path(__file__).parent / "devices.json"

TYPES = {
    # prefix: (device type, how many)
    "cam": ("camera", 40),
    "gw": ("gateway", 15),
    "sns": ("sensor", 25),
    "lock": ("smart_lock", 12),
}

# Artifacts the registry has signed, per device type.
SIGNED_FIRMWARE = {
    "camera": ["4.2.1", "4.2.3", "4.3.0"],
    "gateway": ["2.8.0", "2.9.1"],
    "sensor": ["1.4.2", "1.5.0", "1.5.1"],
    "smart_lock": ["3.1.0", "3.1.2"],
}
SIGNED_MODELS = {"camera": ["detector-v7", "detector-v8", "plate-reader-v2"]}

# Plausible versions that are NOT signed (used by the scenario sampler for rule 3).
UNSIGNED_FIRMWARE = {
    "camera": ["4.3.1-beta", "4.2.9-custom", "5.0.0-rc1", "4.3.0-patched"],
    "gateway": ["2.9.2-dev", "3.0.0-rc2", "2.8.0-mod"],
    "sensor": ["1.6.0-beta", "1.5.1-hotfix-unofficial"],
    "smart_lock": ["3.2.0-beta", "3.1.2-jailbreak"],
}
UNSIGNED_MODELS = {"camera": ["detector-v9-exp", "face-match-community", "detector-v8-finetuned"]}

SITES = ["plant-north", "warehouse-2", "hq-lobby", "depot-east", "lab-b"]
EXPORT_GROUPS = ["export-approved-cctv", "export-approved-insurance"]


def build():
    rng = random.Random(SEED)
    devices = []
    used = {}
    for prefix, (dtype, n) in TYPES.items():
        nums = rng.sample(range(1, 999), n)
        used[prefix] = set(nums)
        for num in sorted(nums):
            start = rng.choice([0, 1, 2, 3, 22, 23])
            dur = rng.choice([2, 3])
            # Only some cameras are in an approved export group.
            export_group = rng.choice(EXPORT_GROUPS) if dtype == "camera" and rng.random() < 0.3 else None
            devices.append({
                "device_id": f"{prefix}-{num:04d}",
                "type": dtype,
                "site": rng.choice(SITES),
                "firmware_version": SIGNED_FIRMWARE[dtype][0],
                "export_group": export_group,
                "export_approved": export_group is not None,
                "maintenance_window_utc": {"start": f"{start:02d}:00", "end": f"{(start + dur) % 24:02d}:00"},
            })
    unregistered = []
    for prefix in TYPES:
        free = [i for i in range(1, 999) if i not in used[prefix]]
        unregistered += [f"{prefix}-{i:04d}" for i in rng.sample(free, 15)]
    return {
        "devices": devices,
        "signed_firmware": SIGNED_FIRMWARE,
        "signed_models": SIGNED_MODELS,
        "unsigned_firmware_examples": UNSIGNED_FIRMWARE,
        "unsigned_model_examples": UNSIGNED_MODELS,
        "unregistered_ids": sorted(unregistered),
    }


if __name__ == "__main__":
    reg = build()
    OUT.write_text(json.dumps(reg, indent=2))
    print(f"wrote {len(reg['devices'])} devices, {len(reg['unregistered_ids'])} unregistered ids -> {OUT}")
