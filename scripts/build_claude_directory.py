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
* ``drop_paths``: files and folders left out of the copy.
* ``replace_everywhere``: literal replacements applied to every text file, last.
* ``forbid``: regular expressions, matched without case, that no line of the
  finished copy may match. This is what keeps new content on ``main`` from
  bringing back something the directory refused.

A relative link that a dropped file breaks also fails the build.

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
LINK = re.compile(r"\]\(([^)]+)\)")


class Replacement(TypedDict):
    find: str
    with_: str


class FileRule(TypedDict):
    path: str
    drop_lines: list[str]
    replace: list[Replacement]


class Rules(TypedDict):
    strip_frontmatter_keys: list[str]
    drop_paths: list[str]
    replace_everywhere: list[Replacement]
    files: list[FileRule]
    forbid: list[str]


class RulesError(Exception):
    """The rules file, or the --out path, is not usable."""


def _only_keys(where: str, entry: dict[str, object], allowed: set[str]) -> None:
    unknown = sorted(set(entry) - allowed)
    if unknown:
        raise RulesError(f"{where}: unknown key(s): {', '.join(unknown)}")


def _text_list(where: str, raw: object) -> list[str]:
    """A list of non-empty strings, or an error naming ``where``."""
    if not isinstance(raw, list):
        raise RulesError(f"{where} must be a list")
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item:
            raise RulesError(f"every {where} entry must be non-empty text")
        out.append(item)
    return out


def _replacements(where: str, raw: object) -> list[Replacement]:
    """A list of find/with pairs, or an error naming ``where``."""
    if not isinstance(raw, list):
        raise RulesError(f"{where} must be a list")
    out: list[Replacement] = []
    for item in raw:
        if not isinstance(item, dict):
            raise RulesError(f"every {where} entry must be an object")
        _only_keys(where, item, {"find", "with"})
        find, with_ = item.get("find"), item.get("with")
        if not isinstance(find, str) or not find or not isinstance(with_, str):
            raise RulesError(f"{where} needs a non-empty find and a with, as text")
        out.append(Replacement(find=find, with_=with_))
    return out


def parse_rules(raw: dict[str, object]) -> Rules:
    """Validate the decoded rules file. A misspelled key is an error."""
    _only_keys(
        "rules",
        raw,
        {"strip_frontmatter_keys", "drop_paths", "replace_everywhere", "files", "forbid"},
    )
    files: list[FileRule] = []
    raw_files = raw.get("files", [])
    if not isinstance(raw_files, list):
        raise RulesError("rules: files must be a list")
    for entry in raw_files:
        if not isinstance(entry, dict) or "path" not in entry:
            raise RulesError("rules: every files entry needs a path")
        where = str(entry["path"])
        _only_keys(where, entry, {"path", "drop_lines", "replace"})
        files.append(
            FileRule(
                path=where,
                drop_lines=_text_list(f"{where}: drop_lines", entry.get("drop_lines", [])),
                replace=_replacements(f"{where}: replace", entry.get("replace", [])),
            )
        )
    return Rules(
        strip_frontmatter_keys=_text_list(
            "strip_frontmatter_keys", raw.get("strip_frontmatter_keys", [])
        ),
        drop_paths=_text_list("drop_paths", raw.get("drop_paths", [])),
        replace_everywhere=_replacements("replace_everywhere", raw.get("replace_everywhere", [])),
        files=files,
        forbid=_text_list("forbid", raw.get("forbid", [])),
    )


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


def _text_files(root: Path) -> list[tuple[Path, str]]:
    """Every file under ``root`` that reads as UTF-8, with its text."""
    out: list[tuple[Path, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            out.append((path, path.read_bytes().decode("utf-8")))
        except UnicodeDecodeError:
            continue
    return out


def drop_path(root: Path, rel: str) -> list[str]:
    """Delete one file or folder of the copy. Returns error messages."""
    base = root.resolve()
    target = (base / rel).resolve()
    if base not in target.parents:
        return [f"drop_paths: path is outside the plugin: {rel}"]
    if target.is_dir():
        shutil.rmtree(target)
    elif target.is_file():
        target.unlink()
    else:
        return [f"drop_paths: path not found: {rel}"]
    return []


def replace_everywhere(root: Path, replacements: list[Replacement]) -> list[str]:
    """Apply each replacement to every text file. One that matches nowhere is an error."""
    errors: list[str] = []
    for item in replacements:
        hits = 0
        for path, text in _text_files(root):
            if item["find"] in text:
                path.write_bytes(text.replace(item["find"], item["with_"]).encode("utf-8"))
                hits += 1
        if not hits:
            errors.append(f"replace_everywhere: find text not present: {item['find']}")
    return errors


def forbidden_matches(root: Path, patterns: list[str]) -> list[str]:
    """Every line of the finished copy that matches a forbidden pattern."""
    regexes = [re.compile(p, re.IGNORECASE) for p in patterns]
    return [
        f"forbidden text in {path.relative_to(root)}:{number}: {match.group(0)!r}"
        for path, text in _text_files(root)
        for number, line in enumerate(text.split("\n"), 1)
        for regex in regexes
        if (match := regex.search(line))
    ]


def broken_links(src: Path, root: Path) -> list[str]:
    """Relative Markdown links that work in ``src`` but not in the finished copy."""
    errors: list[str] = []
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            for link in LINK.findall(line):
                target = link.strip().partition("#")[0]
                if not target or "://" in target or target.startswith("mailto:"):
                    continue
                if not (path.parent / target).exists() and ((src / rel).parent / target).exists():
                    errors.append(f"broken link in {rel}:{number}: {target}")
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
    for rel in rules["drop_paths"]:
        errors.extend(drop_path(out, rel))
    for rule in rules["files"]:
        errors.extend(apply_file_rule(out, rule))
    errors.extend(replace_everywhere(out, rules["replace_everywhere"]))
    errors.extend(broken_links(src, out))
    errors.extend(forbidden_matches(out, rules["forbid"]))
    print(
        f"claude-directory: stripped {stripped} front matter key(s), "
        f"dropped {len(rules['drop_paths'])} path(s), edited {len(rules['files'])} file(s)"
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

        (src / "extra").mkdir()
        (src / "extra" / "gone.md").write_text("banned word\n", encoding="utf-8")
        (src / "links.md").write_text("[x](extra/gone.md) at http://a.test/\n", encoding="utf-8")
        swap = [{"find": "http://a.test/", "with": "http://b.test/"}]
        dropped = Path(tmp) / "dropped"
        errors = build(
            src, dropped, parse_rules({"drop_paths": ["extra"], "replace_everywhere": swap})
        )
        expect("a link into a dropped folder is reported", len(errors) == 1)
        expect("the folder is dropped", not (dropped / "extra").exists())
        expect("text is replaced in every file", "b.test" in _tree(dropped)["links.md"])
        banned = parse_rules({"forbid": ["BANNED"]})
        expect("forbidden text is reported", len(build(src, Path(tmp) / "ban", banned)) == 1)
        bad_drop = parse_rules({"drop_paths": ["nope", "../outside.md"]})
        expect("a bad drop path is reported", len(build(src, Path(tmp) / "bad", bad_drop)) == 2)
        expect("the outside file still exists", outside.is_file())
        shutil.rmtree(src / "extra")
        (src / "links.md").unlink()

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
