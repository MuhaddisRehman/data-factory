"""The data science on the factory's own logs: load runs, compare conditions, rank lanes.

Pure functions on pandas DataFrames, so each is unit-tested without files or a UI.

Pass rates are small samples here (a few runs per lane), so a raw rate like 1/1 = 100% would
overclaim. Each lane's pass rate is a Beta-Binomial posterior: start from Beta(1, 1) (every rate
equally likely), add the passes and failures seen. Its mean (passes + 1) / (runs + 2) shrinks
toward 50% when there is little evidence. Expected cost per success = mean cost per run divided by
that posterior pass rate: the cost of the runs it takes, on average, to get one ticket through.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

PASSING_OUTCOMES = ("review", "built", "passed")
PRIOR_PASSES = 1
PRIOR_FAILURES = 1
TOKEN_FIELDS = ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens")
VENDORS = ("claude", "codex")
DRY_SUFFIX = "-dry"


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_results(results_dir: Path, include_dry_runs: bool = False) -> pd.DataFrame:
    """One row per experiment run (data/bench/results.jsonl), with its hidden-test score."""
    rows = read_jsonl(results_dir / "results.jsonl")
    if include_dry_runs:
        rows += read_jsonl(results_dir / "results-dry.jsonl")
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["hidden_score"] = frame["hidden_passed"] / frame["hidden_total"]
    return frame


def load_ticket_runs(results_dir: Path, include_dry_runs: bool = False) -> pd.DataFrame:
    """One row per ticket run of every experiment run, tagged with its run id and condition."""
    rows = []
    for path in sorted((results_dir / "runs").glob("*.jsonl")):
        run_id = path.stem
        if run_id.endswith(DRY_SUFFIX) and not include_dry_runs:
            continue
        condition = run_id.removesuffix(DRY_SUFFIX).rsplit("-", 1)[-1]
        rows += [{**row, "run_id": run_id, "condition": condition} for row in read_jsonl(path)]
    return pd.DataFrame(rows)


def vendor_of(lane_name: str) -> str:
    """Lanes are named after their CLI (claude, claude-2, codex); the vendor is the first part."""
    return next((vendor for vendor in VENDORS if lane_name.startswith(vendor)), lane_name)


def condition_summary(results: pd.DataFrame) -> pd.DataFrame:
    """Per condition: runs, mean hidden-test score, mean cost, time, gate failures, tokens by vendor."""
    if results.empty:
        return pd.DataFrame()
    token_columns = [f"{vendor}_{field}" for vendor in VENDORS for field in TOKEN_FIELDS]
    present = [name for name in token_columns if name in results.columns]
    grouped = results.groupby("condition")
    summary = pd.DataFrame({
        "runs": grouped.size(),
        "hidden_score": grouped["hidden_score"].mean(),
        "cost_usd": grouped["cost_usd"].mean(),
        "seconds": grouped["seconds"].mean(),
        "gate_failures": grouped["gate_failures"].mean(),
        "attempts": grouped["attempts"].mean(),
    })
    for vendor in VENDORS:  # tokens are never added across vendors: different tokenisers
        columns = [name for name in present if name.startswith(f"{vendor}_")]
        per_run = results[columns].fillna(0).sum(axis=1) if columns else pd.Series(0, index=results.index)
        summary[f"{vendor}_tokens"] = per_run.groupby(results["condition"]).mean()
    return summary.reset_index()


def posterior_pass_rate(passes: int, runs: int) -> float:
    """Mean of the Beta(1 + passes, 1 + failures) posterior."""
    return (passes + PRIOR_PASSES) / (runs + PRIOR_PASSES + PRIOR_FAILURES)


def lane_summary(ticket_runs: pd.DataFrame) -> pd.DataFrame:
    """Per lane vendor: runs, passes, raw and posterior pass rate, cost, expected cost per success.

    Runs that ended on a usage limit are left out: they say nothing about the lane's quality.
    Sorted by expected cost per success, cheapest first; lanes with no known cost go last."""
    if ticket_runs.empty:
        return pd.DataFrame()
    worked = ticket_runs[ticket_runs["outcome"] != "quota"].copy()
    worked["vendor"] = worked["lane"].map(vendor_of)
    worked["is_pass"] = worked["outcome"].isin(PASSING_OUTCOMES)
    worked["tokens"] = worked[[f for f in TOKEN_FIELDS if f in worked.columns]].fillna(0).sum(axis=1)
    grouped = worked.groupby("vendor")
    summary = pd.DataFrame({
        "runs": grouped.size(),
        "passes": grouped["is_pass"].sum(),
        "gate_failures": grouped["gate_failures"].sum(),
        "mean_tokens": grouped["tokens"].mean().round(),
        "mean_cost_usd": grouped["cost_usd"].mean(),
        "runs_with_cost": grouped["cost_usd"].count(),
    })
    summary["pass_rate"] = summary["passes"] / summary["runs"]
    summary["posterior_pass_rate"] = [posterior_pass_rate(int(p), int(n))
                                      for p, n in zip(summary["passes"], summary["runs"])]
    summary["cost_per_success_usd"] = summary["mean_cost_usd"] / summary["posterior_pass_rate"]
    summary = summary.sort_values("cost_per_success_usd", na_position="last")
    return summary.reset_index()


def recommendation(lanes: pd.DataFrame) -> str:
    """One sentence naming the lane with the lowest expected cost per success, and its evidence."""
    priced = lanes.dropna(subset=["cost_per_success_usd"]) if not lanes.empty else lanes
    if priced.empty:
        return "No lane has both runs and a known cost yet."
    best = priced.iloc[0]
    return (f"Cheapest per finished ticket: {best['vendor']} "
            f"(${best['cost_per_success_usd']:.3f} expected per success, "
            f"{int(best['passes'])}/{int(best['runs'])} runs passed). "
            f"Based on {int(best['runs'])} run(s): treat it as a hint, not a verdict.")
