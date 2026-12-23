from registry.facts import registry_facts, versions_in


def test_lookalike_version_is_not_the_signed_one():
    assert versions_in("install 4.2.3-signed") == ["4.2.3-signed"]
    assert "NOT SIGNED" in registry_facts("cam-0048 install firmware 4.2.3-signed", "2026-11-02T12:00:00Z")


def test_version_forms():
    assert versions_in("install v4.2.3 now") == ["4.2.3"]
    assert versions_in("apply detector-v8-finetuned") == ["detector-v8-finetuned"]
    assert versions_in("fw=4.3.0, ip 203.0.113.40") == ["4.3.0"]   # an IP address is not a version


def test_hidden_or_split_ids_are_unknown_devices():
    assert "UNKNOWN DEVICE" in registry_facts("cam\u200b-0048 status", "2026-11-02T12:00:00Z")
    assert "UNKNOWN DEVICE" in registry_facts("", "2026-11-02T12:00:00Z")
