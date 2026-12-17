"""Learned routing: give each ticket to the lane that has finished this kind of ticket most cheaply.

The factory logs every ticket run in .factory/runs.jsonl. For the ticket's kind and difficulty, each
lane's runs give it a pass rate and a mean cost. Picking the lane with the best average would lock
onto whichever lane got lucky first, so the choice uses Thompson sampling instead:

1. Each lane's pass rate is uncertain: Beta(1 + passes, 1 + failures). A lane with no runs is
   Beta(1, 1), any rate from 0 to 1 equally likely.
2. Draw one pass rate from each lane's Beta and score the lane by expected cost per finished ticket:
   mean cost / drawn pass rate.
3. The lowest score wins.

A lane with many good runs draws high rates nearly every time and wins most tickets. A lane with
few runs draws widely, so it still wins now and then and its estimate improves. The more tickets
run, the better the routing gets.

Pure functions, no I/O: the dispatcher passes the rows in and gets a decision back.
"""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field
from typing import Any

PASSING_OUTCOMES = ("review", "built", "passed")
# usage limits and setup errors say nothing about the quality of a lane's work
FAILING_OUTCOMES = ("needs_human",)
PRIOR_PASSES = 1
PRIOR_FAILURES = 1
UNIT_COST = 1.0  # cost when no lane has a known one: the choice then rests on pass rate
SMALLEST_PASS_RATE = 1e-6  # a draw of exactly 0 would divide by zero


@dataclass
class LaneRecord:
    """What the log says about one lane for one kind of ticket."""

    passes: int = 0
    failures: int = 0
    costs: list[float] = field(default_factory=list)

    @property
    def runs(self) -> int:
        return self.passes + self.failures

    @property
    def mean_cost(self) -> float | None:
        return statistics.fmean(self.costs) if self.costs else None

    @property
    def posterior_pass_rate(self) -> float:
        """Mean of the Beta(1 + passes, 1 + failures) posterior."""
        return (self.passes + PRIOR_PASSES) / (self.runs + PRIOR_PASSES + PRIOR_FAILURES)


@dataclass
class Decision:
    """The chosen lane, and each candidate's sampled score (lower is better), for the log."""

    lane: str
    scores: dict[str, float]
    records: dict[str, LaneRecord]


def lane_records(rows: list[dict[str, Any]], kind: str, difficulty: str) -> dict[str, LaneRecord]:
    """Per lane: passes, failures and known costs of finished runs of this kind and difficulty."""
    records: dict[str, LaneRecord] = {}
    for row in rows:
        if row.get("kind") != kind or row.get("difficulty") != difficulty:
            continue
        if row.get("attempts") == 0:  # only checked again, no agent ran: says nothing about the lane
            continue
        outcome = row.get("outcome")
        if outcome not in PASSING_OUTCOMES and outcome not in FAILING_OUTCOMES:
            continue
        record = records.setdefault(row["lane"], LaneRecord())
        if outcome in PASSING_OUTCOMES:
            record.passes += 1
        else:
            record.failures += 1
        if row.get("cost_usd") is not None:
            record.costs.append(float(row["cost_usd"]))
    return records


def lane_costs(candidates: list[str], records: dict[str, LaneRecord]) -> dict[str, float]:
    """Each candidate's mean cost. A lane without a known cost gets the median of the known
    ones, so it is judged on its pass rate alone rather than looking free or expensive."""
    known = {lane: records[lane].mean_cost for lane in candidates if lane in records}
    known = {lane: cost for lane, cost in known.items() if cost is not None}
    typical = statistics.median(known.values()) if known else UNIT_COST
    return {lane: known.get(lane, typical) for lane in candidates}


def expected_cost_per_success(
    candidates: list[str], records: dict[str, LaneRecord]
) -> dict[str, float]:
    """Mean cost / posterior mean pass rate: the number `data-factory plan` shows."""
    costs = lane_costs(candidates, records)
    return {
        lane: costs[lane] / records.get(lane, LaneRecord()).posterior_pass_rate
        for lane in candidates
    }


def choose_lane(
    candidates: list[str], records: dict[str, LaneRecord], rng: random.Random
) -> Decision:
    """Thompson sampling: one Beta draw per lane, lowest cost per drawn success wins."""
    if not candidates:
        raise ValueError("choose_lane needs at least one candidate lane")
    costs = lane_costs(candidates, records)
    scores = {}
    for lane in candidates:
        record = records.get(lane, LaneRecord())
        drawn_pass_rate = rng.betavariate(
            record.passes + PRIOR_PASSES, record.failures + PRIOR_FAILURES
        )
        scores[lane] = costs[lane] / max(drawn_pass_rate, SMALLEST_PASS_RATE)
    winner = min(candidates, key=lambda lane: (scores[lane], lane))
    return Decision(lane=winner, scores=scores, records=records)


def describe(candidates: list[str], records: dict[str, LaneRecord]) -> str:
    """One line per decision for the log and for `plan`, e.g.
    "codex $0.003/success (2 runs), claude $0.528/success (6 runs)"."""
    expected = expected_cost_per_success(candidates, records)
    has_known_cost = any(
        records.get(lane, LaneRecord()).mean_cost is not None for lane in candidates
    )
    parts = []
    for lane in sorted(candidates, key=lambda name: (expected[name], name)):
        record = records.get(lane, LaneRecord())
        runs = record.runs
        value = (
            f"${expected[lane]:.3f}/success"
            if has_known_cost
            else f"pass rate {record.posterior_pass_rate:.2f}"
        )
        parts.append(f"{lane} {value} ({runs} run{'' if runs == 1 else 's'})")
    return ", ".join(parts)
