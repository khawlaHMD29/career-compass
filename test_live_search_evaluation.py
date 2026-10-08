"""Offline checks for the human-reviewed live evaluation format."""

import json

import pytest

from live_search_evaluation import review_snapshot, score_snapshot


def _snapshot(label=True, reason="Title directly matches the query.") -> dict:
    return {
        "collected_at": "2026-10-06T00:00:00+00:00",
        "reviewer": "offline-test",
        "cases": [{
            "query": "Python jobs",
            "results": [{"relevant": label, "review_reason": reason}],
        }],
    }


def test_reviewed_live_snapshot_reports_precision() -> None:
    report = score_snapshot(_snapshot())
    assert report["reviewed_results"] == 1
    assert report["precision_at_5"] == 1.0


@pytest.mark.parametrize(
    ("reviewer", "label", "reason"),
    [("", True, "ok"), ("reviewer", None, "ok"), ("reviewer", True, "")],
)
def test_unreviewed_snapshot_cannot_claim_precision(reviewer, label, reason) -> None:
    snapshot = _snapshot(label, reason)
    snapshot["reviewer"] = reviewer
    with pytest.raises(ValueError):
        score_snapshot(snapshot)


def test_interactive_review_labels_and_saves_result(tmp_path, monkeypatch) -> None:
    path = tmp_path / "review.json"
    snapshot = _snapshot(label=None, reason="")
    snapshot["reviewer"] = ""
    snapshot["cases"][0]["results"][0].update({
        "title": "Python Developer",
        "company": "Fixture Co",
        "location": "Remote",
        "source": "Fixture Board",
        "url": "https://example.com/job",
    })
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    answers = iter(["y", "Python is explicit in the title."])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    review_snapshot(path, "Owner")

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["reviewer"] == "Owner"
    assert saved["cases"][0]["results"][0]["relevant"] is True
    assert score_snapshot(saved)["precision_at_5"] == 1.0
