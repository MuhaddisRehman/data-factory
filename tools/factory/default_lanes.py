# ruff: noqa: E501
"""The AI tools a project set up in the app can use: the same lanes as this repository's own
factory.yaml, every one off until a person turns it on. A test keeps the two the same."""

from __future__ import annotations

from typing import Any

import yaml

_LANES_YAML = r"""
lanes:
  claude:
    enabled: false
    takes: [hard, medium]
    command: ["claude", "-p", "{prompt}", "--permission-mode", "acceptEdits", "--output-format", "json"]
    usage_format: claude-json   # tokens + reported cost (tools/factory/usage.py)
    limit_patterns: ["usage limit", "limit reached", "rate limit"]
    cooldown_minutes: 60
  gemini:
    enabled: false
    takes: [medium, easy]
    command: ["gemini", "-p", "{prompt}", "--approval-mode", "auto_edit"]
    limit_patterns: ["quota", "RESOURCE_EXHAUSTED", "429"]
    cooldown_minutes: 60
  codex:
    enabled: false
    takes: [medium, easy]
    # codex-cli 0.174 removed --full-auto; workspace-write lets it edit only the worktree.
    command: ["codex", "exec", "--json", "--sandbox", "workspace-write", "{prompt}"]
    usage_format: codex-jsonl   # tokens only; codex prints no cost, so it is estimated from `prices`
    # gpt-6-luna standard rates, USD per 1M tokens, from developers.openai.com/api/docs/models/gpt-6-luna
    # (checked 2026-12-12). Over 272K input tokens per request costs more; tickets stay far below that.
    prices: {input: 0.10, cached_input: 0.01, cache_write: 0.125, output: 0.50}
    limit_patterns: ["usage limit", "rate limit"]
    cooldown_minutes: 60
  antigravity:
    enabled: false
    takes: [medium, easy]
    # Google Antigravity's CLI (agy 1.5.3). Headless agy denies every shell command unless it is
    # allowed: command(<program>) allows that program with any arguments ("command(python3 *)" does
    # not match). Python and the project's tools run the gate; the rest only read files. git and
    # network tools are left out on purpose: the factory does the git work itself.
    # `agy models` lists the models; Gemini and Claude models are both offered.
    command: ["agy", "-p", "{prompt}", "--mode", "accept-edits", "--model", "gemini-4-neon-medium",
              "--output-format", "json",
              "--settings", '{"permissions":{"allow":["command(python)","command(python3)","command(uv)","command(pytest)","command(ruff)","command(ls)","command(cat)","command(head)","command(tail)","command(grep)","command(rg)","command(find)","command(wc)"]}}']
    usage_format: agy-json   # tokens only; agy prints no cost. Add `prices` to estimate it.
    limit_patterns: ["quota", "RESOURCE_EXHAUSTED", "429", "rate limit", "usage limit"]
    cooldown_minutes: 60
  local:
    enabled: false
    takes: [easy]
    # Any local agent CLI that can edit files. Example uses Codex's local-model mode with Ollama.
    command: ["codex", "exec", "--oss", "-m", "qwen3.5:9b", "--json", "--sandbox", "workspace-write", "{prompt}"]
    usage_format: codex-jsonl   # local model: tokens only
    limit_patterns: []
    cooldown_minutes: 5
"""

DEFAULT_LANES: dict[str, Any] = yaml.safe_load(_LANES_YAML)["lanes"]
