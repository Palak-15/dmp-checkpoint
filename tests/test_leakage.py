"""The training gate must catch copied test questions, including lightly disguised ones."""
from eval.check_leakage import find_leaks

TRAIN = [{"id": "g1", "text": "cam-0048 please send the lobby video to the insurer portal today"}]


def test_copy_with_another_device_is_caught():
    leaks, _ = find_leaks(TRAIN, [{"id": "t1", "text": "CAM_0061 please send the lobby video to the insurer portal today!"}])
    assert len(leaks) == 1


def test_shared_id_is_caught():
    assert find_leaks(TRAIN, [{"id": "g1", "text": "something else entirely"}])[0]


def test_different_request_passes():
    assert not find_leaks(TRAIN, [{"id": "t2", "text": "lock-0125 unlock the front door for the cleaner"}])[0]


def test_training_code_never_reads_test_files():
    from pathlib import Path
    for p in Path("children").rglob("*.py"):
        assert "data/test" not in p.read_text(), p


def test_one_row_per_sentence_keeps_the_rarest_rule():
    from common.dedupe import one_per_sentence
    rows = [{"id": "a", "text": "report battery", "rule": 1}, {"id": "b", "text": "cam-0048 unlock now", "rule": 1},
            {"id": "c", "text": "CAM_9999 unlock now", "rule": 7}]
    assert [r["id"] for r in one_per_sentence(rows, lambda r: r["rule"])] == ["a", "c"]
