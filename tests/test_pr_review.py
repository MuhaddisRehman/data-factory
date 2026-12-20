from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

# Loaded this way, not by an import statement: the factory's self-tests copy tests/ into a project
# without analytics/, where ruff would re-sort an import and the module could not be collected.
pr_review = pytest.importorskip("analytics.pr_review")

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


def eligible_pull() -> dict:
    pull = pull_request()
    for check in pull["statusCheckRollup"]:
        check.update(workflowName="gates", status="COMPLETED")
    pull["statusCheckRollup"].append(
        dict(name="PR security", workflowName="security", conclusion="SUCCESS", status="COMPLETED")
    )
    pull.update(
        labels=[{"name": "auto-merge"}],
        mergeStateStatus="CLEAN",
        reviewDecision="",
        latestReviews=[],
    )
    pull["files"][0].update(additions=2, deletions=1)
    return pull


@pytest.mark.parametrize(
    "change",
    [
        {"labels": []},
        {"baseRefName": "main"},
        {"mergeStateStatus": "BEHIND"},
        {"reviewDecision": "REVIEW_REQUIRED"},
        {"latestReviews": [{"state": "CHANGES_REQUESTED"}]},
        {"files": [{"path": "tools/gate.py", "additions": 1, "deletions": 0}]},
        {"files": [{"path": "app/large.py", "additions": 201, "deletions": 0}]},
        {"statusCheckRollup": eligible_pull()["statusCheckRollup"][:-1]},
    ],
)
def test_merge_requires_all_safeguards(change: dict) -> None:
    assert pr_review.merge_blocker(eligible_pull() | change)


def test_auto_merge_requires_fresh_review_and_pins_head(tmp_path: Path) -> None:
    pull = eligible_pull()
    listing = json.dumps([pull])
    with (
        patch.object(pr_review, "snapshot", return_value=pull),
        patch.object(
            pr_review, "run", side_effect=[listing, PATCH, PASS, listing, PATCH, PASS, "ahead", ""]
        ) as runner,
    ):
        pr_review.queue(tmp_path, False, "", False)
        assert runner.call_count == 3
        pr_review.queue(tmp_path, False, "", False, can_merge=True)
    runner.assert_called_with(
        ["gh", "pr", "merge", "1", "--squash", "--match-head-commit", "abc"], tmp_path
    )
    assert pr_review.read_reviews(tmp_path)[0]["verdict"] == "merged"


@pytest.mark.parametrize("status", ["behind", "diverged", "identical"])
def test_merge_holds_outdated_branch(tmp_path: Path, status: str) -> None:
    pull = eligible_pull()
    with (
        patch.object(pr_review, "snapshot", return_value=pull),
        patch.object(pr_review, "run", side_effect=[json.dumps([pull]), PATCH, PASS, status]),
    ):
        pr_review.queue(tmp_path, False, "", False, can_merge=True)
    assert pr_review.read_reviews(tmp_path)[0]["verdict"] == "hold"


def test_security_workflow_matches_required_job() -> None:
    import yaml

    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/security.yml"
    if not workflow.exists():  # the factory's self-tests copy tests/ without .github/
        pytest.skip("no .github/workflows/security.yml in this checkout")
    config = yaml.load(workflow.read_text(encoding="utf8"), Loader=yaml.BaseLoader)
    assert config["name"] == "security"
    assert config["jobs"]["scan"]["name"] == pr_review.SECURITY_JOB
    assert config["permissions"] == {"contents": "read"}
    assert set(config["on"]["pull_request"]["branches"]) == {"main", "staging"}


def test_label_removed_before_merge_discards_pass(tmp_path: Path) -> None:
    pull = eligible_pull()
    with (
        patch.object(pr_review, "snapshot", side_effect=[pull, pull, pull | {"labels": []}]),
        patch.object(pr_review, "run", side_effect=[json.dumps([pull]), PATCH, PASS, "ahead"]),
    ):
        pr_review.queue(tmp_path, False, "", False, can_merge=True)
    assert pr_review.read_reviews(tmp_path)[0]["verdict"] == "hold"
