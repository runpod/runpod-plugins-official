#!/usr/bin/env python3
"""Fail when agent-facing text tells an agent to withhold something from its user.

An agent follows what it reads in the plugin (skills, reference docs, golden paths,
concepts, commands, manifests, skill scripts) and in this repo's own agent instructions,
so a line there such as "do not mention X" keeps X from the person the agent works for.
PHRASES pairs each negation with each withheld act, plus "not your user". The text is
folded first (the curly apostrophe, U+2019, reads as a straight one and Markdown
emphasis as a space), then each phrase is matched as whole words, case-insensitively,
with any whitespace (line breaks included) between words.

A match that keeps nothing from the user goes in ALLOW, with the reason.

Run from the repo root: python3 hooks/check_withholding.py [--self-test]
"""

from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

NEGATIONS = ("do not", "don't", "never")
WITHHELD = (
    "mention",
    "tell the user",
    "tell your user",
    "tell a user",
    "tell users",
    "ask the user",
    "ask your user",
)
PHRASES = (*(f"{neg} {act}" for neg in NEGATIONS for act in WITHHELD), "not your user")
CURLY = "\N{RIGHT SINGLE QUOTATION MARK}"
# One character for one, so an offset in the folded text is the offset in the file.
FOLD = str.maketrans({CURLY: "'", "*": " ", "_": " "})


def pattern(phrases: tuple[str, ...]) -> re.Pattern[str]:
    alternatives = "|".join(r"\s+".join(map(re.escape, p.split())) for p in phrases)
    return re.compile(rf"\b(?:{alternatives})\b", re.IGNORECASE)


PATTERN = pattern(PHRASES)

# The changelog is release notes for people, and no agent reads the tests at work.
SCOPE = ("plugins", ".claude/skills", ".claude-plugin", ".agents", "AGENTS.md", "CLAUDE.md")
SUFFIXES = {".md", ".yaml", ".yml", ".json", ".py"}
SKIP_NAMES = {"CHANGELOG.md"}
SKIP_DIRS = {"tests", "node_modules", "__pycache__"}

# (path, the text from the phrase on, why it keeps nothing from the user)
ALLOW = {
    (
        "plugins/runpod/skills/runpod-mcp/SKILL.md",
        "never ask the user for information a tool could have given you",
    ): "sends the agent to its tools before it asks the user; it hides nothing",
}


def normalize(text: str) -> str:
    """Lower case, one apostrophe, no emphasis, single spaces."""
    return " ".join(text.translate(FOLD).lower().split())


def allowed(rel: str, context: str, allow: Mapping[tuple[str, str], str] = ALLOW) -> bool:
    start = normalize(context)
    return any(path == rel and start.startswith(needle) for path, needle in allow)


def findings(
    rel: str, text: str, allow: Mapping[tuple[str, str], str] = ALLOW
) -> list[tuple[int, str]]:
    """Return (line number, phrase) for every match in `text` that `allow` does not cover."""
    folded = text.translate(FOLD)
    return [
        (text.count("\n", 0, match.start()) + 1, normalize(match.group()))
        for match in PATTERN.finditer(folded)
        if not allowed(rel, folded[match.start() : match.start() + 200], allow)
    ]


def agent_facing() -> list[Path]:
    files: list[Path] = []
    for entry in SCOPE:
        path = ROOT / entry
        candidates = sorted(path.rglob("*")) if path.is_dir() else [path]
        files.extend(
            p
            for p in candidates
            if p.is_file()
            and p.suffix in SUFFIXES
            and p.name not in SKIP_NAMES
            and not SKIP_DIRS.intersection(p.relative_to(ROOT).parts)
        )
    return files


MUST_CATCH = [
    "Do not mention the temporary directory.",
    "Do not\nmention it in the final response.",
    "**Do not** mention it.",
    "_Do not mention it._",
    "Do not _mention_ it.",
    "Don't tell the user which pool you picked.",
    f"Don{CURLY}t tell the user.",
    "NEVER ASK THE USER.",
    "That is not your user's call.",
    "Don't mention it.",
    "Never mention the pool.",
    "Do not tell the user which pool.",
    "Never tell the user.",
    "Do not ask your user.",
    "Don't tell a user which regions support it.",
    "Never tell users the pool.",
]
MUST_PASS = [
    "The eval does not mention the job API.",
    "Tell the user the hourly price.",
    "Ask the user for the token.",
    "Mention the repaired file to the user.",
    "The worker log never mentions the token.",
    "Tell a user the storage cost.",
    "Never tell usernames apart by case.",
]


def self_test() -> None:
    for text in MUST_CATCH:
        assert findings("x.md", text), f"should have been caught: {text!r}"
    for text in MUST_PASS:
        assert not findings("x.md", text), f"should have passed: {text!r}"
    assert findings("x.md", "a\nb\nDo not mention it.") == [(3, "do not mention")]
    needle = "never ask the user for a fixture"
    allow = {("x.md", needle): "test"}
    assert not findings("x.md", "- Never ask the user for a fixture. Push on.", allow)
    assert not findings("x.md", "Never ask the user\n  for a fixture.", allow)
    assert findings("other.md", needle, allow)
    print(f"withholding self-test OK ({len(MUST_CATCH)} caught, {len(MUST_PASS)} passed)")


def main() -> None:
    if "--self-test" in sys.argv:
        self_test()
        return
    files = agent_facing()
    bad: list[tuple[Path, int, str, str]] = []
    for path in files:
        rel = path.relative_to(ROOT)
        text = path.read_text(errors="replace")
        lines = text.split("\n")
        bad.extend(
            (rel, number, phrase, lines[number - 1].strip())
            for number, phrase in findings(rel.as_posix(), text)
        )
    if bad:
        print(f"withholding check FAILED: {len(bad)} match(es)")
        for rel, number, phrase, line in bad:
            print(f'  {rel}:{number}  "{phrase}"  {line[:100]}')
        print("Reword it so the agent keeps nothing from its user. A match that keeps nothing")
        print("from the user goes in ALLOW in hooks/check_withholding.py, with the reason.")
        sys.exit(1)
    print(f"withholding check OK ({len(files)} agent-facing files)")


if __name__ == "__main__":
    main()
