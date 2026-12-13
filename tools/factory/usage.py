"""Reads token usage and cost from what a lane's CLI printed, so every run can be logged as data.

Each CLI reports usage in its own shape (checked against real runs, fixtures in tools/tests/fixtures/):

- `claude -p ... --output-format json` prints one JSON object. `usage.input_tokens` counts only the
  fresh input; cache reads and cache writes are separate fields. `total_cost_usd` is reported.
- `codex exec --json` prints one JSON event per line. Each `turn.completed` event has a `usage`
  block whose `input_tokens` INCLUDES `cached_input_tokens`. No cost and no model name are printed.
- `agy -p ... --output-format json` (Antigravity CLI 1.5.3) prints one JSON object with a `status`
  and a `usage` block. `input_tokens` INCLUDES `cache_read_tokens` (total_tokens = input + output),
  and `thinking_tokens` is reported beside output. No cost and no model name are printed.

Both are converted to one `Usage` with the same meaning for every field:
fresh input, cache reads, cache writes, output, reasoning (a part of output, kept for information).
Tokens from different vendors use different tokenisers, so compare cost, not raw tokens, across them.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

TOKENS_PER_PRICE_UNIT = 1_000_000  # prices in lane config are USD per million tokens


@dataclass
class Usage:
    input_tokens: int = 0         # fresh (uncached) input
    cached_tokens: int = 0        # input read from the prompt cache
    cache_write_tokens: int = 0   # input written to the prompt cache
    output_tokens: int = 0        # includes reasoning tokens
    reasoning_tokens: int = 0
    cost_usd: float | None = None
    cost_source: str | None = None  # "reported" by the CLI, "estimated" from lane prices, or None
    model: str | None = None
    found: bool = False           # False when the output held no usage at all (crash, timeout, ...)

    def __add__(self, other: Usage) -> Usage:
        """Sum of two attempts. Cost stays known only if both are known; "estimated" wins over
        "reported" so a total that is partly estimated is never shown as fully reported."""
        both_costed = self.cost_usd is not None and other.cost_usd is not None
        sources = {s for s in (self.cost_source, other.cost_source) if s}
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            cached_tokens=self.cached_tokens + other.cached_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            reasoning_tokens=self.reasoning_tokens + other.reasoning_tokens,
            cost_usd=round(self.cost_usd + other.cost_usd, 6) if both_costed else None,
            cost_source=("estimated" if "estimated" in sources else "reported") if both_costed else None,
            model=self.model or other.model,
            found=self.found or other.found,
        )

    def as_record(self) -> dict[str, Any]:
        """Fields for one runs.jsonl row."""
        return asdict(self)


def _json_lines(output: str) -> list[dict[str, Any]]:
    """Every line of the output that is a JSON object. Other lines (warnings on stderr) are skipped."""
    objects = []
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            objects.append(value)
    return objects


def _int(block: dict[str, Any], key: str) -> int:
    value = block.get(key)
    return value if isinstance(value, int) and value >= 0 else 0


def parse_claude(output: str) -> Usage:
    """Usage from `claude -p --output-format json`: the last object with "type": "result"."""
    results = [obj for obj in _json_lines(output) if obj.get("type") == "result"]
    if not results:
        return Usage()
    result = results[-1]
    usage = result.get("usage") or {}
    output_details = usage.get("output_tokens_details") or {}
    models = list((result.get("modelUsage") or {}).keys())
    cost = result.get("total_cost_usd")
    has_cost = isinstance(cost, (int, float))
    return Usage(
        input_tokens=_int(usage, "input_tokens"),
        cached_tokens=_int(usage, "cache_read_input_tokens"),
        cache_write_tokens=_int(usage, "cache_creation_input_tokens"),
        output_tokens=_int(usage, "output_tokens"),
        reasoning_tokens=_int(output_details, "thinking_tokens"),
        cost_usd=float(cost) if has_cost else None,
        cost_source="reported" if has_cost else None,
        model=",".join(models) or None,
        found=True,
    )


def parse_codex(output: str) -> Usage:
    """Usage from `codex exec --json`: the sum over all `turn.completed` events."""
    total: Usage | None = None
    for event in _json_lines(output):
        if event.get("type") != "turn.completed":
            continue
        usage = event.get("usage") or {}
        all_input = _int(usage, "input_tokens")
        cached = min(_int(usage, "cached_input_tokens"), all_input)
        turn = Usage(
            input_tokens=all_input - cached,
            cached_tokens=cached,
            cache_write_tokens=_int(usage, "cache_write_input_tokens"),
            output_tokens=_int(usage, "output_tokens"),
            reasoning_tokens=_int(usage, "reasoning_output_tokens"),
            found=True,
        )
        total = turn if total is None else total + turn
    return total or Usage()


def parse_agy(output: str) -> Usage:
    """Usage from `agy -p --output-format json`: the last object with a `usage` block."""
    results = [obj for obj in _json_lines(output) if isinstance(obj.get("usage"), dict)]
    if not results:
        return Usage()
    usage = results[-1]["usage"]
    all_input = _int(usage, "input_tokens")
    cached = min(_int(usage, "cache_read_tokens"), all_input)
    return Usage(
        input_tokens=all_input - cached,
        cached_tokens=cached,
        output_tokens=_int(usage, "output_tokens"),
        reasoning_tokens=_int(usage, "thinking_tokens"),
        found=True,
    )


PARSERS = {"claude-json": parse_claude, "codex-jsonl": parse_codex, "agy-json": parse_agy}
AGY_OK_STATUS = "SUCCESS"


def limit_text(output: str, usage_format: str | None) -> str:
    """The part of a lane's output where a usage-limit message can appear.

    With JSON output the stream also carries the agent's own work (command output, file contents,
    its messages), and a test that prints "rate limit" must not put the lane to sleep for an hour.
    So for a JSON lane only these count: lines that are not JSON (stderr), a claude result marked
    `is_error`, codex events whose type names an error or a failure, and an agy result whose
    `status` is not SUCCESS. Plain output is kept whole.
    """
    if usage_format not in PARSERS:
        return output
    parts = []
    for line in output.splitlines():
        stripped = line.strip()
        try:
            event = json.loads(stripped) if stripped.startswith("{") else None
        except json.JSONDecodeError:
            event = None
        if not isinstance(event, dict):
            parts.append(line)
            continue
        event_type = str(event.get("type", ""))
        if event_type == "result" and event.get("is_error"):
            parts += [str(event.get("result", "")), str(event.get("api_error_status") or "")]
        elif "error" in event_type or "failed" in event_type:
            parts.append(stripped)
        elif usage_format == "agy-json" and event.get("status") not in (None, AGY_OK_STATUS):
            reason = event.get("error") or event.get("response") or ""
            parts += [str(event.get("status")), str(reason)]
    return "\n".join(parts)


def estimate_cost(usage: Usage, prices: dict[str, float]) -> Usage:
    """Fills in cost from the lane's `prices` (USD per million tokens: input, cached_input,
    cache_write, output) when the CLI did not report one. A missing price counts as unknown,
    so the cost stays None rather than being silently under-counted."""
    if usage.cost_usd is not None or not usage.found:
        return usage
    parts = [("input", usage.input_tokens), ("cached_input", usage.cached_tokens),
             ("cache_write", usage.cache_write_tokens), ("output", usage.output_tokens)]
    total = 0.0
    for price_name, tokens in parts:
        if tokens == 0:
            continue
        price = prices.get(price_name)
        if not isinstance(price, (int, float)):
            return usage
        total += tokens * price / TOKENS_PER_PRICE_UNIT
    usage.cost_usd = round(total, 6)
    usage.cost_source = "estimated"
    return usage


def lane_usage(output: str, lane: dict[str, Any]) -> Usage:
    """Usage for one attempt of a lane, using the lane's `usage_format` and optional `prices`.
    A lane without `usage_format` (or with an unknown one) logs no usage."""
    parser = PARSERS.get(str(lane.get("usage_format", "")))
    if parser is None:
        return Usage()
    return estimate_cost(parser(output), lane.get("prices") or {})
