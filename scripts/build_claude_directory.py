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

Every front matter key, ``drop_lines`` pattern and ``find`` must match at least
once, every listed file must exist, and the rules file may hold no unknown key.
A rule that matches nothing fails the build, so a rule cannot go stale without
CI saying so.

``--out`` is deleted and rewritten, so it must be outside the repository.

Usage::

    build_claude_directory.py --out DIR      # write the filtered plugin to DIR
    build_claude_directory.py --check        # build to a temp dir, report only
    build_claude_directory.py --self-test    # offline test of the builder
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


class RulesError(Exception):
    """The rules file, or the --out path, is not usable."""


def _only_keys(where: str, entry: dict[str, object], allowed: set[str]) -> None:
    unknown = sorted(set(entry) - allowed)
    if unknown:
        raise RulesError(f"{where}: unknown key(s): {', '.join(unknown)}")


def parse_rules(raw: dict[str, object]) -> Rules:
    """Validate the decoded rules file. A misspelled key is an error."""
    _only_keys("rules", raw, {"strip_frontmatter_keys", "files"})
    files: list[FileRule] = []
    raw_files = raw.get("files", [])
    if not isinstance(raw_files, list):
        raise RulesError("rules: files must be a list")
    for entry in raw_files:
        if not isinstance(entry, dict) or "path" not in entry:
            raise RulesError("rules: every files entry needs a path")
        where = str(entry["path"])
        _only_keys(where, entry, {"path", "drop_lines", "replace"})
        raw_replace = entry.get("replace", [])
        raw_drop = entry.get("drop_lines", [])
        if not isinstance(raw_replace, list) or not isinstance(raw_drop, list):
            raise RulesError(f"{where}: drop_lines and replace must be lists")
        replacements: list[Replacement] = []
        for item in raw_replace:
            if not isinstance(item, dict):
                raise RulesError(f"{where}: every replace entry must be an object")
            _only_keys(f"{where}: replace", item, {"find", "with"})
            find, with_ = item.get("find"), item.get("with")
            if not isinstance(find, str) or not find or not isinstance(with_, str):
                raise RulesError(f"{where}: replace needs a non-empty find and a with, as text")
            replacements.append(Replacement(find=find, with_=with_))
        drop_lines: list[str] = []
        for pattern in raw_drop:
            if not isinstance(pattern, str) or not pattern:
                raise RulesError(f"{where}: every drop_lines entry must be non-empty text")
            drop_lines.append(pattern)
        files.append(FileRule(path=where, drop_lines=drop_lines, replace=replacements))
    raw_keys = raw.get("strip_frontmatter_keys", [])
    if not isinstance(raw_keys, list):
        raise RulesError("rules: strip_frontmatter_keys must be a list")
    return Rules(strip_frontmatter_keys=[str(k) for k in raw_keys], files=files)


def load_rules(path: Path) -> Rules:
    return parse_rules(json.loads(path.read_text(encoding="utf-8")))


def check_out_path(out: Path) -> None:
    """Refuse an --out the build must not delete: a symlink, or a path in the repo."""
    if out.is_symlink():
        raise RulesError(f"--out must not be a symlink: {out}")
    resolved = out.resolve()
    if resolved == REPO or REPO in resolved.parents or resolved in REPO.parents:
        raise RulesError(f"--out must be outside the repository: {resolved}")


def strip_frontmatter_keys(text: str, keys: list[str]) -> tuple[str, list[str]]:
    """Remove ``keys`` from the YAML front matter of ``text``.

    Returns the new text and the keys removed. A key's value may continue on
    indented lines, which go with it. Front matter is the block between a
    first line of ``---`` and the next line of ``---``; a file without both is
    left alone.
    """
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != "---":
        return text, []
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].rstrip() == "---")
    except StopIteration:
        return text, []
    kept: list[str] = []
    removed: list[str] = []
    skipping = False
    for line in lines[1:end]:
        is_continuation = line.startswith((" ", "\t")) or not line.strip()
        if skipping and is_continuation:
            continue
        matched = next((key for key in keys if line.startswith(f"{key}:")), None)
        skipping = matched is not None
        if matched is not None:
            removed.append(matched)
            continue
        kept.append(line)
    return "\n".join([lines[0], *kept, *lines[end:]]), removed


def apply_file_rule(root: Path, rule: FileRule) -> list[str]:
    """Apply one file's rules in place. Returns error messages."""
    # A rule may only touch a file inside the copy: an absolute path or one
    # that climbs out with .. would otherwise edit a file somewhere else.
    base = root.resolve()
    target = (base / rule["path"]).resolve()
    if base not in target.parents:
        return [f"{rule['path']}: path is outside the plugin"]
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


def build(src: Path, out: Path, rules: Rules) -> list[str]:
    """Copy ``src`` to ``out`` and apply ``rules``. Returns error messages."""
    check_out_path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
    stripped = 0
    seen: set[str] = set()
    for markdown in sorted(out.rglob("*.md")):
        text = markdown.read_text(encoding="utf-8")
        new_text, removed = strip_frontmatter_keys(text, rules["strip_frontmatter_keys"])
        if removed:
            markdown.write_text(new_text, encoding="utf-8")
            stripped += len(removed)
            seen.update(removed)
    errors: list[str] = [
        f"strip_frontmatter_keys: key matched nothing: {key}"
        for key in rules["strip_frontmatter_keys"]
        if key not in seen
    ]
    for rule in rules["files"]:
        errors.extend(apply_file_rule(out, rule))
    print(
        f"claude-directory: stripped {stripped} front matter key(s), "
        f"edited {len(rules['files'])} file(s)"
    )
    return errors


def _tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def self_test() -> int:
    """Exercise the builder offline on a made-up plugin. Returns an exit code."""
    failures: list[str] = []

    def expect(name: str, ok: bool) -> None:
        if not ok:
            failures.append(name)

    skill = "---\nname: demo\nallowed-tools: >-\n  Bash(a:*)\n  Bash(b:*)\nversion: 1\n---\nBody\n"
    rules = parse_rules(
        {
            "strip_frontmatter_keys": ["allowed-tools"],
            "files": [
                {
                    "path": "notes.md",
                    "drop_lines": ["^drop me$"],
                    "replace": [{"find": "old", "with": "new"}],
                }
            ],
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        (src / "skills" / "demo").mkdir(parents=True)
        (src / "skills" / "demo" / "SKILL.md").write_text(skill, encoding="utf-8")
        (src / "notes.md").write_text("keep\ndrop me\nold text\n", encoding="utf-8")
        (src / "rule.md").write_text("---\nallowed-tools: not front matter\n", encoding="utf-8")

        first = Path(tmp) / "first"
        expect("clean build reports no errors", build(src, first, rules) == [])
        built = _tree(first)
        expect(
            "key and its continuation lines are stripped",
            built["skills/demo/SKILL.md"] == "---\nname: demo\nversion: 1\n---\nBody\n",
        )
        expect("line is dropped and text replaced", built["notes.md"] == "keep\nnew text\n")
        expect(
            "a file without closed front matter is left alone",
            built["rule.md"] == "---\nallowed-tools: not front matter\n",
        )
        expect(
            "source is untouched", (src / "notes.md").read_text(encoding="utf-8").count("old") == 1
        )

        spaced = "--- \nname: demo\nallowed-tools: Bash(a:*)\n---\t\nBody\n"
        expect(
            "front matter delimiters may carry trailing spaces",
            strip_frontmatter_keys(spaced, ["allowed-tools"])[0]
            == "--- \nname: demo\n---\t\nBody\n",
        )
        outside = Path(tmp) / "outside.md"
        outside.write_text("old text\n", encoding="utf-8")
        for escape in (str(outside), "../outside.md"):
            escaped = parse_rules(
                {"files": [{"path": escape, "replace": [{"find": "old", "with": "new"}]}]}
            )
            expect(
                f"a rule path outside the plugin is refused: {escape}",
                len(build(src, Path(tmp) / "escape", escaped)) == 1,
            )
        expect(
            "the file outside the plugin is untouched",
            outside.read_text(encoding="utf-8") == "old text\n",
        )

        expect("rebuild into the same directory is identical", build(src, first, rules) == [])
        expect("rebuild output is unchanged", _tree(first) == built)

        stale = parse_rules(
            {
                "strip_frontmatter_keys": ["no-such-key"],
                "files": [
                    {"path": "notes.md", "drop_lines": ["^absent$"]},
                    {"path": "notes.md", "replace": [{"find": "absent", "with": "x"}]},
                    {"path": "missing.md"},
                ],
            }
        )
        expect("every stale rule is reported", len(build(src, Path(tmp) / "stale", stale)) == 4)

        bad_rules: list[dict[str, object]] = [
            {"strip_frontmatter_key": []},
            {"files": [{"path": "a.md", "drop_line": []}]},
            {"files": [{"path": "a.md", "replace": [{"find": "a", "wiht": "b"}]}]},
            {"files": [{"path": "a.md", "drop_lines": {"x": 1}}]},
            {"files": [{"path": "a.md", "replace": {"find": "a", "with": "b"}}]},
            {"files": [{"path": "a.md", "replace": ["a"]}]},
            {"files": [{"path": "a.md", "replace": [{"find": "", "with": "b"}]}]},
            {"files": [{"path": "a.md", "drop_lines": [7]}]},
        ]
        for bad in bad_rules:
            try:
                parse_rules(bad)
            except RulesError:
                continue
            failures.append(f"unknown key accepted: {bad}")

        for inside in (REPO, PLUGIN, REPO / "plugins" / "new-dir", REPO.parent):
            try:
                check_out_path(inside)
            except RulesError:
                continue
            failures.append(f"--out accepted: {inside}")
        link = Path(tmp) / "link"
        link.symlink_to(first)
        try:
            check_out_path(link)
        except RulesError:
            pass
        else:
            failures.append("--out accepted a symlink")

    for failure in failures:
        print(f"self-test failed: {failure}", file=sys.stderr)
    if not failures:
        print("claude-directory: self-test passed")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="directory to write the filtered plugin to")
    group.add_argument("--check", action="store_true", help="build to a temp dir and report")
    group.add_argument("--self-test", action="store_true", help="test the builder offline")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    try:
        rules = load_rules(RULES)
        if args.check:
            with tempfile.TemporaryDirectory() as tmp:
                errors = build(PLUGIN, Path(tmp) / "runpod", rules)
        else:
            errors = build(PLUGIN, args.out, rules)
    except RulesError as exc:
        errors = [str(exc)]
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
