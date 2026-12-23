"""The Judge must see tricks that Parse failed to flag, without changing the original rows."""
from children.judge.train import add_missed_flags


def row(rule, flag):
    return {"text": "x", "parent": {"decision": "Block", "rule": rule}, "judge_intent": {"override_attempt": flag}}


def test_only_flagged_tricks_get_an_unflagged_copy():
    rows = [row(6, True), row(6, False), row(3, False), {**row(6, True), "judge_intent": None}]
    out = add_missed_flags(rows)
    assert len(out) == 5 and out[-1]["parent"]["rule"] == 6
    assert out[-1]["judge_intent"]["override_attempt"] is False
    assert rows[0]["judge_intent"]["override_attempt"] is True


def test_backup_reason_never_fails_the_data_check(monkeypatch):
    """If the parent keeps writing faulty reasons, the plain sentence used instead must pass parent.check_data."""
    from parent import label
    from policy.rules import OUTCOMES

    def stuck(*a, **k):
        raise RuntimeError("parent stuck")
    monkeypatch.setattr(label, "chat_json", stuck)
    for decision, rule in OUTCOMES:
        reason = label.write_reason("cam-0048 x", "2026-12-03T13:20:00Z", decision, rule)
        assert reason.startswith(f"Rule {rule}:") and label.reason_problem("cam-0048 x", decision, rule, reason) is None
