from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from analytics import pr_review

PATCH = "diff --git a/app/example.py b/app/example.py\n+return True"
PASS = '{"verdict":"pass","findings":[]}'


def pull_request() -> dict:
    return {
        "number": 1,
        "baseRefName": "staging",
        "headRefName": "agent/codex/DF-1-impl",
        "headRefOid": "abc",
        "baseRefOid": "def",
        "body": "Acceptance:\n- Return True",
        "state": "OPEN",
        "isDraft": False,
        "isCrossRepository": False,
        "mergeable": "MERGEABLE",
        "changedFiles": 1,
        "files": [{"path": "app/example.py"}],
        "statusCheckRollup": [
            {"name": f"gates ({system}-latest)", "conclusion": "SUCCESS"}
            for system in ("ubuntu", "windows")
        ],
    }


@pytest.mark.parametrize(
    "change",
    [
        {"isDraft": True},
        {"isCrossRepository": True},
        {"statusCheckRollup": []},
        {"changedFiles": 2},
        {"mergeable": "UNKNOWN"},
    ],
)
def test_incomplete_review_never_calls_model(tmp_path: Path, change: dict) -> None:
    with patch.object(pr_review, "run") as runner:
        result = pr_review.review(tmp_path, pull_request() | change, "claude", "codex")
    assert result.verdict == "hold"
    runner.assert_not_called()


@pytest.mark.parametrize(
    "output",
    ["ok", '{"verdict":"changes","findings":[]}', '{"verdict":"pass","findings":["broken"]}'],
)
def test_invalid_verdict_is_rejected(output: str) -> None:
    with patch.object(pr_review, "run", return_value=output), pytest.raises(ValueError):
        pr_review.assess("prompt", "codex")


@pytest.mark.parametrize(
    "change",
    [
        {"baseRefName": "main"},
        {"files": [{"path": "tools/gate.py"}]},
        {"body": ""},
    ],
)
def test_sensitive_change_needs_person_even_after_pass(tmp_path: Path, change: dict) -> None:
    with patch.object(pr_review, "run", side_effect=[PATCH, PASS]):
        result = pr_review.review(tmp_path, pull_request() | change, "claude", "codex")
    assert result.verdict == "hold"


def test_reuses_review_only_while_commit_matches(tmp_path: Path) -> None:
    pull = pull_request()
    listing = json.dumps([pull])
    with (
        patch.object(pr_review, "snapshot", return_value=pull),
        patch.object(
            pr_review, "run", side_effect=[listing, PATCH, PASS, listing, listing, PATCH, PASS]
        ) as runner,
    ):
        pr_review.queue(tmp_path, False, "", False)
        pr_review.queue(tmp_path, False, "", False)
        assert runner.call_count == 4
        pull["headRefOid"] = "new"
        pr_review.queue(tmp_path, False, "", False)
    row = pr_review.read_reviews(tmp_path)[0]
    assert (row["head"], row["reviewer"], row["verdict"]) == ("new", "claude", "pass")


def test_changed_head_during_review_discards_pass(tmp_path: Path) -> None:
    pull = pull_request()
    with (
        patch.object(pr_review, "snapshot", side_effect=[pull, pull | {"headRefOid": "new"}]),
        patch.object(pr_review, "run", side_effect=[json.dumps([pull]), PATCH, PASS]),
    ):
        pr_review.queue(tmp_path, False, "", False)
    assert pr_review.read_reviews(tmp_path)[0]["verdict"] == "hold"
