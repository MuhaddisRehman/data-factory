"""Ticket templates, and asking an AI to draft a ticket from a few plain words.

Ported from Game Factory's app. A template fixes what a kind of ticket looks like (kind, difficulty,
whether a tests ticket comes with it) and tells the drafting AI what to find out. The AI works in a
throwaway copy of the project so it can read the code and name real files. It writes its draft to
.factory/ticket.json; the person checks it in the app before anything is created.

The draft is model output, so it is data: it is parsed as JSON and every field is validated and
clamped here. Nothing in it is ever run.
"""

from __future__ import annotations

import json
import re
from typing import Any

DIFFICULTIES = ("easy", "medium", "hard")
KINDS = ("impl", "tests")
SUMMARY_MAX_CHARACTERS = 120
LIST_MAX_ITEMS = 20
DRAFT_FILE = "ticket.json"
DRAFT_MARKER = (
    "# Write a"  # first line of every draft prompt; the demo's simulated agent looks for it
)
DRAFT_INSTRUCTION = (
    "Read .factory/task.md and do what it says. Do not change any file except .factory/ticket.json."
)

TEMPLATES: list[dict[str, Any]] = [
    {
        "name": "Feature",
        "kind": "impl",
        "difficulty": "medium",
        "with_tests": True,
        "guidance": "Describe the behaviour to add, in the terms this project's own code uses. "
        "Acceptance lines must be checkable by an automated test: a situation or input and the "
        "expected result, including edge cases.",
    },
    {
        "name": "Bug",
        "kind": "impl",
        "difficulty": "medium",
        "with_tests": True,
        "guidance": "Find the code that causes the bug and name the file and function. Acceptance "
        "lines describe the correct behaviour, including the case that is broken today.",
    },
    {
        "name": "Tests only",
        "kind": "tests",
        "difficulty": "easy",
        "with_tests": False,
        "guidance": "Name the existing code to test and the test file to create, where this "
        "project keeps its tests. Acceptance lines list the behaviours the tests must check.",
    },
]


def template_named(name: str) -> dict[str, Any]:
    for template in TEMPLATES:
        if template["name"] == name:
            return template
    raise ValueError(f"No template named {name}")


def draft_prompt(template: dict[str, Any], idea: str, tests: list[str]) -> str:
    """The task the drafting AI gets, written to .factory/task.md in its throwaway copy."""
    # The shape only: every project has its own language, layout and test tools.
    example = {
        "summary": "One line saying what changes",
        "difficulty": template["difficulty"],
        "files": ["path/of/a/file/this/change/touches"],
        "acceptance": ["When <a situation or input>, <the result a test can check>"],
        "test_files": ["path/of/its/test/file"] if template["with_tests"] else [],
    }
    return "\n".join(
        [
            f"{DRAFT_MARKER} {template['name'].lower()} ticket",
            "",
            "Someone wants this, in their own words:",
            "",
            "> " + "\n> ".join(idea.strip().splitlines()),
            "",
            f"Test files are the ones matching: {', '.join(tests)}."
            if tests
            else "This project names no test files; AGENTS.md may say where its tests are.",
            "Read AGENTS.md first: it says how this project is laid out and how it is tested. Then",
            "read the code the request is about, so the ticket names real files. Do not change any",
            "code.",
            "",
            "Another AI will do the ticket without seeing this conversation, so it must stand on",
            "its own. Keep it to one focused change.",
            "",
            f"For this kind of ticket: {template['guidance']}",
            "",
            "Write your ticket as JSON to `.factory/ticket.json` with exactly these keys:",
            "",
            "- summary: one line, under 80 characters, says what changes",
            "- difficulty: easy | medium | hard",
            "- files: repo-relative paths the change will touch",
            "- acceptance: short lines, each one checkable by a test",
            "- test_files: test files a tests ticket should create (empty if none)",
            "",
            "The shape, with placeholders to replace by this project's real paths and behaviour:",
            "",
            "```json",
            json.dumps(example, indent=2),
            "```",
            "",
            "Then reply with the same JSON.",
            "",
        ]
    )


def find_json(text: str, key: str = "summary") -> dict[str, Any] | None:
    """The last JSON object holding `key` in an AI's reply (fenced or bare)."""
    for block in reversed(re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and key in data:
            return data
    decoder = json.JSONDecoder()
    found = None
    for match in re.finditer(r"\{", text):
        try:
            data, _ = decoder.raw_decode(text[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and key in data:
            found = data
    return found


def clean_lines(value: Any) -> list[str]:
    """A list of short strings from whatever the AI wrote (a list, or one string per line)."""
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, list):
        return []
    lines = [str(item).strip().lstrip("-* ").strip() for item in value]
    return [line for line in lines if line][:LIST_MAX_ITEMS]


def is_safe_path(path: str) -> bool:
    """A repo-relative path that stays inside the repo."""
    is_absolute = path.startswith("/") or re.match(r"[A-Za-z]:", path)
    return bool(path) and not is_absolute and ".." not in path.split("/")


def clean_paths(value: Any) -> list[str]:
    """Safe paths, written with "/": people on Windows may type app\\file.py."""
    paths = [line.replace("\\", "/") for line in clean_lines(value)]
    return [path for path in paths if is_safe_path(path)]


def draft_to_form(data: dict[str, Any], template: dict[str, Any]) -> dict[str, Any]:
    """An AI's draft as the fields of the New ticket form. The template's kind always wins."""
    difficulty = str(data.get("difficulty") or "").lower()
    return {
        "template": template["name"],
        "kind": template["kind"],
        "summary": str(data.get("summary") or "").strip()[:SUMMARY_MAX_CHARACTERS],
        "difficulty": difficulty if difficulty in DIFFICULTIES else template["difficulty"],
        "files": clean_paths(data.get("files")),
        "acceptance": clean_lines(data.get("acceptance")),
        "with_tests": template["with_tests"],
        "test_files": clean_paths(data.get("test_files")),
    }


def next_key(existing_keys: list[str], default_prefix: str = "DF") -> str:
    """The next free key with the prefix most tickets use: DEMO-4 -> DEMO-5."""
    numbered = [key.rsplit("-", 1) for key in existing_keys if re.fullmatch(r"[A-Za-z]+-\d+", key)]
    if not numbered:
        return f"{default_prefix}-1"
    prefixes = [prefix for prefix, _ in numbered]
    prefix = max(set(prefixes), key=prefixes.count)
    return f"{prefix}-{max(int(number) for p, number in numbered if p == prefix) + 1}"


def new_tickets(form: dict[str, Any], existing_keys: list[str]) -> list[dict[str, Any]]:
    """The ticket the form describes (as written in tickets.yaml), plus its tests ticket when asked.
    The tests ticket covers the first one, so a different lane writes its tests once it is built."""
    summary = str(form.get("summary") or "").strip()[:SUMMARY_MAX_CHARACTERS]
    if not summary:
        raise ValueError("A ticket needs a summary.")
    kind = form.get("kind") if form.get("kind") in KINDS else "impl"
    difficulty = form.get("difficulty") if form.get("difficulty") in DIFFICULTIES else "medium"
    files = clean_paths(form.get("files"))
    if not files:
        raise ValueError("Name at least one file the ticket touches.")
    key = next_key(existing_keys)
    ticket = {
        "key": key,
        "summary": summary,
        "difficulty": difficulty,
        "kind": kind,
        "files": files,
        "acceptance": clean_lines(form.get("acceptance")),
        "status": "todo",
    }
    created = [ticket]
    if form.get("with_tests") and kind == "impl":
        test_files = clean_paths(form.get("test_files"))
        if not test_files:
            raise ValueError("Name the test file for the tests ticket, or untick it.")
        created.append(
            {
                "key": next_key(existing_keys + [key]),
                "summary": f"Tests for {key}: {summary}"[:SUMMARY_MAX_CHARACTERS],
                "difficulty": "easy" if difficulty == "easy" else "medium",
                "kind": "tests",
                "covers": key,
                "files": test_files,
                "acceptance": list(ticket["acceptance"]),
                "status": "todo",
            }
        )
    return created
