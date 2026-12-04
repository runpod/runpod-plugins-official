#!/usr/bin/env python3
"""Build the Claude directory edition of the Runpod plugin.

Anthropic's plugin directory applies rules that the other agents reading these
skills do not. Rather than shape ``main`` around them, this script copies the
plugin folder and applies the edits listed in ``claude_directory_rules.json``.
CI publishes the result to the ``claude-directory`` branch, which the directory
tracks (see .github/workflows/claude-directory.yml).

Rules:

* ``strip_frontmatter_keys``: front matter keys removed from every Markdown
  file, together with their indented continuation lines.
* ``files[].drop_lines``: regular expressions; every matching line is removed.
* ``files[].replace``: literal ``find`` text replaced by ``with``.

Every ``drop_lines`` pattern and every ``find`` must match at least once, and
every listed file must exist. A rule that matches nothing fails the build, so a
rule cannot go stale without CI saying so.

Usage::

    build_claude_directory.py --out DIR      # write the filtered plugin to DIR
    build_claude_directory.py --check        # build to a temp dir, report only
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import TypedDict

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "plugins" / "runpod"
RULES = Path(__file__).resolve().parent / "claude_directory_rules.json"


class Replacement(TypedDict):
    find: str
    with_: str


class FileRule(TypedDict):
    path: str
    drop_lines: list[str]
    replace: list[Replacement]


class Rules(TypedDict):
    strip_frontmatter_keys: list[str]
    files: list[FileRule]


def load_rules(path: Path) -> Rules:
    raw = json.loads(path.read_text(encoding="utf-8"))
    files: list[FileRule] = [
        FileRule(
            path=str(entry["path"]),
            drop_lines=[str(p) for p in entry.get("drop_lines", [])],
            replace=[
                Replacement(find=str(r["find"]), with_=str(r["with"]))
                for r in entry.get("replace", [])
            ],
        )
        for entry in raw.get("files", [])
    ]
    return Rules(
        strip_frontmatter_keys=[str(k) for k in raw.get("strip_frontmatter_keys", [])],
        files=files,
    )


def strip_frontmatter_keys(text: str, keys: list[str]) -> tuple[str, int]:
    """Remove ``keys`` from the YAML front matter of ``text``.

    Returns the new text and the number of keys removed. A key's value may
    continue on indented lines, which go with it.
    """
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return text, 0
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return text, 0
    kept: list[str] = []
    removed = 0
    skipping = False
    for line in lines[1:end]:
        is_continuation = line.startswith((" ", "\t")) or not line.strip()
        if skipping and is_continuation:
            continue
        skipping = any(line.startswith(f"{key}:") for key in keys)
        if skipping:
            removed += 1
            continue
        kept.append(line)
    return "\n".join([lines[0], *kept, *lines[end:]]), removed


def apply_file_rule(root: Path, rule: FileRule) -> list[str]:
    """Apply one file's rules in place. Returns error messages."""
    target = root / rule["path"]
    if not target.is_file():
        return [f"{rule['path']}: file not found"]
    errors: list[str] = []
    text = target.read_text(encoding="utf-8")
    for pattern in rule["drop_lines"]:
        regex = re.compile(pattern)
        lines = text.split("\n")
        kept = [line for line in lines if not regex.search(line)]
        if len(kept) == len(lines):
            errors.append(f"{rule['path']}: drop_lines pattern matched nothing: {pattern}")
        text = "\n".join(kept)
    for replacement in rule["replace"]:
        if replacement["find"] not in text:
            errors.append(f"{rule['path']}: find text not present: {replacement['find']}")
            continue
        text = text.replace(replacement["find"], replacement["with_"])
    target.write_text(text, encoding="utf-8")
    return errors


def build(out: Path, rules: Rules) -> list[str]:
    """Copy the plugin to ``out`` and apply ``rules``. Returns error messages."""
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(PLUGIN, out, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
    stripped = 0
    for markdown in sorted(out.rglob("*.md")):
        text = markdown.read_text(encoding="utf-8")
        new_text, removed = strip_frontmatter_keys(text, rules["strip_frontmatter_keys"])
        if removed:
            markdown.write_text(new_text, encoding="utf-8")
            stripped += removed
    errors: list[str] = []
    for rule in rules["files"]:
        errors.extend(apply_file_rule(out, rule))
    print(
        f"claude-directory: stripped {stripped} front matter key(s), "
        f"edited {len(rules['files'])} file(s)"
    )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="directory to write the filtered plugin to")
    group.add_argument("--check", action="store_true", help="build to a temp dir and report")
    args = parser.parse_args()
    rules = load_rules(RULES)
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            errors = build(Path(tmp) / "runpod", rules)
    else:
        errors = build(args.out, rules)
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
