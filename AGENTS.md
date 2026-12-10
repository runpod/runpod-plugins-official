# AGENTS.md

This file provides guidance to AI agents when working with code in this repository.

## Overview

This is a **plugin marketplace** for AI agents (Claude Code, Codex, Gemini,
opencode, Cursor, Copilot, etc.) to work with Runpod. It contains no application
code — only a plugin whose skills (`SKILL.md`) plus supporting reference docs teach
agents how to manage GPU workloads across several backends and how Runpod works
conceptually.

Two install paths read the **same** `.claude-plugin/marketplace.json`:
- **Plugin:** `/plugin marketplace add runpod/runpod-plugins-official` then `/plugin install runpod@runpod`
  (native, auto-updating; in Claude Code also wires the hosted MCP via
  `plugins/runpod/.mcp.json` — Codex/Gemini may need it added separately).
- **skills.sh:** `npx skills add runpod/runpod-plugins-official` (skills.sh reads the marketplace
  manifest and installs the declared skill paths).

## Repository layout

```
.claude-plugin/marketplace.json   Claude Code / skills.sh manifest (plugin + skills paths)
.agents/plugins/marketplace.json  Codex manifest
plugins/runpod/                   THE plugin
  .claude-plugin/plugin.json      Claude Code plugin manifest
  .codex-plugin/plugin.json       Codex plugin manifest
  gemini-extension.json           Gemini manifest
  .mcp.json                       hosted Runpod MCP server config
  README.md  CHANGELOG.md
  skills/                         the skills: router, lanes, MCP journeys (below)
  golden-paths/                   worked end-to-end reference tasks (no SKILL.md)
hooks/                            validate_marketplace / check_versions / check_runpod_branding / check_withholding / check_links / check_frontmatter / check_skill_json / check_cli_absence_claims / check_skill_lint / check_golden_paths / check_migrate_scanner / check_migrate_tables / check_migrate_class3
                                  gen_cli_surface.py regenerates the runpodctl snapshot
testdata/runpod-migrate/          fixture repos the scanner regression check runs against
testdata/runpod-migrate/v2-openapi.json   vendored v2 spec snapshot the two spec checks gate against
testdata/runpodctl/command-surface.json   vendored runpodctl command surface the absence check gates against
testdata/runpod-mcp/tools.json            vendored MCP tool names check_skill_lint gates against (--refresh to update)
ontology/                         Node 24 tooling for the concept files: validator, bundle, SQLite build, graph page
packages/knowledge/               @runpod/plugin-knowledge: the skills, golden paths and concepts as one JSON bundle, published to npm on release
.claude/skills/add-concept/       contributor procedure for adding or changing a concept
.github/workflows/validate.yml    runs the hooks + the ComfyUI workflow helper unittests on PRs
.github/workflows/spec-drift.yml  weekly, non-blocking: the same spec checks against the live API + the latest runpodctl release
.github/workflows/live-evals.yml  weekly, non-blocking, needs the RUNPOD_API_KEY secret (skips without it): free create/read/delete evals (scripts/live_free_evals.py)
.github/workflows/claude-directory.yml  run by hand (each run that changes the plugin is a new version for the directory to review): publishes the Claude directory edition (plugins/runpod filtered by scripts/claude_directory_rules.json) to the generated claude-directory branch, which Anthropic's plugin directory tracks; never edit that branch by hand
```

## Architecture: a router + lanes

The plugin's skills are organized as one **entrypoint** that routes to specialized
**lanes**. `skills/runpod/` is the router: an agent reads it first when the right
lane is unclear, then follows its decision table into a lane's `SKILL.md`.

```
skills/runpod/            router / entrypoint — decides the lane
skills/runpod-mcp/        manage infra via the Runpod MCP server (structured tool calls)
skills/runpodctl/         manage infra via the CLI (+ Hub, file transfer, SSH, doctor)
skills/runpod-flash/      write & deploy your own code on Runpod serverless (Runpod SDK apps, rp flash)
skills/runpod-companion-clis/  prerequisite CLIs (hf, gh, docker, aws)
skills/runpod-usage/      conceptual knowledge ("how Runpod works") — not a tool
  reference/*.md          detailed topics, loaded on demand
  concepts/*.yaml         the concept graph: one file per concept, rules with public evidence
skills/runpod-templates/  official prebuilt pod templates + ComfyUI model-repair guide
  reference/*.md          one file per template (fixed question shape) + comfyui-model-repair.md usage guide
  scripts/                the ComfyUI repair helpers (CI-gated unittests)
skills/runpod-migrate/    migrate a codebase from GraphQL / REST v1 to REST v2
  scripts/                the API-version inventory scanner
skills/runpod-cloud-migrate/  move a workload from another cloud or GPU platform to Runpod
  reference/*.md          one playbook per source platform
  scripts/                the platform-usage inventory scanner (CI-gated unittests)
skills/runpod-build-template/  create/improve complete template projects (Pod / queue / LB)
```

**runpod-mcp and runpodctl overlap** — both drive the same Runpod REST API for the
same infra CRUD. Which one wins is decided by the **capability-first, environment-second**
precedence rule, canonical in `skills/runpod/SKILL.md`'s capability matrix (roughly: runpod-mcp
for simple structured CRUD when connected, runpodctl the moment an op needs a capability MCP
lacks — `send`/`receive`, SSH, `doctor`, models — or whenever the agent is shell-only). Consult the matrix there; don't rely on this summary.

## Skill file format

`SKILL.md` files use YAML frontmatter:
- `name`, `description` — skill identity. The `description` is the **routing surface**
  (always in the agent's context).
- `allowed-tools` — tool permissions (e.g., `Bash(runpodctl:*)`).
- Omit `user-invocable`: Claude Code defaults it to true, and it is not an
  [Agent Skills](https://agentskills.io/specification) field, so uploads that validate
  against the spec reject it. `hooks/check_skill_lint.py` allows only the spec's keys.
- `compatibility`, `metadata` (author, version), `license`.

The body is markdown the agent consumes, following **progressive disclosure** (see Contributor
rule 11): the `SKILL.md` body stays small and long tables / deep explanations live in
`reference/*.md` that the body links to and the agent opens only when needed.

## Golden paths & evals

- `golden-paths/` holds worked end-to-end reference tasks + a gap analysis each.
  They have **no `SKILL.md`**, so skills.sh never loads them as skills — they are
  acceptance scenarios/documentation. Each path's status (`live-verified`, `spec-checked`
  or `legacy`), its date and its evals are authoritative in the path's own frontmatter
  (`status`, `verified`, `evals`); the `> **Status:**` line under its title and the
  `golden-paths/README.md` Status column restate it, and `hooks/check_golden_paths.py` fails
  CI when the three disagree. The legend is in the README's *Status legend*.
- Each golden-path doc uses one section template: Goal · Status · Lane(s) → When to
  use → Prerequisites → Walkthrough → Verify → Gotchas → Cost & cleanup → skill gaps.
  `hooks/check_golden_paths.py` also fails CI when an entry doc has no `## When to use`
  section; 02 and 03 keep their equivalent headings through its allow-list.
- Each skill's `evals/*.eval.md` are regression scenarios (Prompt / Expected
  behavior / Assertions). **They are not executed** — no runner exists in this repo and CI
  does not read them. They are specifications to hand-check a model against and to review
  when behavior changes; treat "an eval covers it" as documentation, not coverage. An eval
  whose first turn ends on a plan assumes a user who can reply; with nobody to reply, the
  development loop's no-reply rule applies instead. The one
  executed check is `scripts/live_free_evals.py` (weekly `live-evals.yml`): a golden path's
  `live:<id>` eval names one of its `CHECK_IDS`, and only free create/read/delete calls belong
  there (no worker start, no Pod).

## Contributor rules

Facts and context live in the sections above; these are the binding must-dos when
editing the repo. Each is its own checkable rule.

1. **Adding a skill** — list its path in the `skills` array of
   `.claude-plugin/marketplace.json` (that array is what skills.sh resolves).
   - **Name it `runpod-<what>`** (the CLI skill keeps the tool's own name, `runpodctl`). Skill
     names share one namespace with every other plugin an agent loads, so a bare `discovery` or
     `flash` collides; the directory name is also the guide id the Runpod MCP serves.
   - **Renaming a skill** — `git mv` the directory, set `name:`, update the marketplace
     `skills` array, `release-please-config.json` and every link, and add `old -> new` to
     `ontology/guide-aliases.json` so the bundle's `aliases` keep old guide ids resolving in
     the Runpod MCP. The runpod-mcp repo hard-codes journey ids in its tests and server
     instructions, so land its companion change in the same release window.
2. **Skill `description`** —
   - Keep each `description` to 1–2 sentences.
   - If a skill overlaps another, its `description` names the sibling and states when to defer to it.
3. **`allowed-tools`** — omit this field for knowledge-only skills.
4. **Capability matrix** — the runpod-mcp vs runpodctl precedence rule is canonical
   in `skills/runpod/SKILL.md`.
   - When it changes, update `skills/runpod/SKILL.md`, `skills/runpod-mcp/SKILL.md`, and
     `skills/runpodctl/SKILL.md` in the same change. In `skills/runpod-mcp/SKILL.md` that
     means the *lane choice* only — never a tool list or a field-level claim (see 9).
   - State the rule only in `skills/runpod/SKILL.md`; do not restate it elsewhere.
5. **Golden paths** — they are **step 0 of routing, not an appendix**.
   `skills/runpod/SKILL.md` tells an agent to match the task against the golden-paths
   index *before* picking a lane whenever the task spans more than one resource or lane,
   provisions something billable, is shaped like "get X running", or warrants a multi-step
   plan. Keep that true, and keep the file conventions:
   - When you add or rename a path, add its row to **both** the router's "Want to…" table
     in `skills/runpod/SKILL.md` and the `golden-paths/README.md` table.
   - Every lane's `SKILL.md` links back to `golden-paths/README.md`. A new lane needs one.
   - Do not widen the trigger to "always read an example first" — a single read or single
     CRUD call should route straight to the lane. `consult-golden-path-first.eval.md`
     documents both directions and is the scenario to re-read before changing the trigger.
     Note that **nothing executes `evals/*.eval.md`** — there is no runner in this repo, so
     they are review scenarios and hand-check fixtures, not a gate. Do not describe them as
     enforcing anything.
   - Every path is a folder `NN-name/` with a `README.md` and a `skill.json` (see
     `golden-paths/skill.schema.json`; `hooks/check_skill_json.py` fails a path without one).
     Single approach → the walkthrough lives in the `README.md`. Multiple variants → the
     `README.md` holds the goal, "which variant?" and shared schema/gotchas/cost, plus one
     `variant-*.md` per approach.
   - Every golden-path doc follows the section template listed under *Golden paths & evals*.
   - Every golden-path doc starts with frontmatter declaring `lanes` (from `runpod-mcp`, `runpodctl`,
     `flash`, `ssh`, `docker`, `hf`, `aws`, `rest`, `console`), `mcp` (`full`, `partial` or `none`: can
     an agent with only the Runpod MCP tools finish it) and `concepts` (the concept ids it works with).
     `pnpm check:guides` in `ontology/tools/` checks them, and `pnpm build:bundle --suggest` lists
     candidate concepts. A path without this frontmatter fails the check.
   - Every golden-path doc also declares `status`, `verified` and `evals` and carries the
     matching `> **Status:**` line (see *Golden paths & evals*). Be honest: `live-verified` only
     with a dated live run, `spec-checked` when it was only checked against the spec or docs,
     `legacy` when the last live run used an API that is no longer the recommended one. A new
     free check goes into `scripts/live_free_evals.py` under its baseline/ledger/delete-by-id
     protocol; a path with no free or cheap check says why in its `**Evals:** none (...)`.
   - Each skill's `SKILL.md` lists the concepts it covers under `metadata.concepts`, and a
     reference doc lists them in a `concepts:` frontmatter line unless a concept rule already
     cites it. Every skill, reference doc and golden path must link to at least one concept.
   - The per-path status is authoritative in each path's frontmatter; do not restate it in
     AGENTS.md (it drifts).
6. **Evals** — add or update an `evals/*.eval.md` when you add or change routing/behavior.
7. **The runpod-migrate scanner** — `rp_api_inventory.py` has a signal table of
   interacting regexes where a one-line edit breaks a
   distant case. When you change it, run `python3 hooks/check_migrate_scanner.py`, and
   add a corpus under `testdata/runpod-migrate/` plus an assertion for any new behavior.
   Every existing assertion corresponds to a defect that actually shipped — do not
   delete one to make the build green.
8. **runpod-migrate's factual claims about v2** — the reference tables assert concrete
   paths, and the Class-3 table asserts that capabilities are *absent*. Both are checked
   against `testdata/runpod-migrate/v2-openapi.json` by `check_migrate_tables.py` and
   `check_migrate_class3.py`. When a check fails, fix the doc; refresh the snapshot only
   when v2 genuinely changed, and re-read the affected rows when you do. A wrong Class-3
   row is worse than a wrong rename: SKILL.md tells the agent to stop and ask the user
   about those, so it buys an interruption over a decision that does not exist.
9. **Never claim a tool cannot do something without checking.** "runpodctl has no X
   command", "only MCP can Y", "there's no first-class Z" — these are assertions of
   **absence**, and they are the claims that rot silently. The `--help`-is-authoritative
   rule does not protect them: there is no flag to look up, so nobody reverifies, and the
   sentence reads as authoritative until the release that adds the command.
   - `hooks/check_cli_absence_claims.py` gates every such claim against
     `testdata/runpodctl/command-surface.json`. When runpodctl releases, run
     `python3 hooks/gen_cli_surface.py`, then fix whatever the check reports.
   - Prefer a positive claim ("read them with `serverless logs`") or silence. If an absence
     claim is genuinely load-bearing, give it a **version floor** ("needs ≥ v2.10.0") rather
     than an open-ended "cannot", and add it to the check's `ALLOW` list with a reason.
   - **The MCP tool schemas are not documented in this repo.** The server ships on its own
     cadence and publishes its tools with generated parameter descriptions, so a copy of
     their schemas here is stale by construction. Only the tool *names* are vendored, in
     `testdata/runpod-mcp/tools.json`, so `hooks/check_skill_lint.py` can fail any Markdown
     file under `plugins/` (the changelog excepted) that cites a tool the server no longer
     serves (and name its replacement); the `surfaces.mcp` lists in the concept YAML files
     are not checked yet. After a runpod-mcp release, run
     `python3 hooks/check_skill_lint.py --refresh <runpod-mcp checkout>`; the weekly
     spec-drift job shows the diff. The MCP journey playbooks live here (`runpod-mcp` and
     the journey skills it routes to) and reach the server through
     `@runpod/plugin-knowledge`; for parameters, a playbook's tool binding defers to the
     live tool list.
   - **An eval asserting a false negative is the worst case** — it trains the wrong behavior
     in rather than merely misinforming a reader. This has already happened twice: v2.9.0
     added `serverless health` and v2.10.0 added `serverless logs`/`pod logs`, each
     falsifying claims the skills stated as fact.
10. **Releases** —
   - Never hand-bump versions; release-please cuts the release (see `CONTRIBUTING.md` →
     Cutting a release). Cutting a release also publishes `@runpod/plugin-knowledge` to npm at the
     same version, so plugin content changes reach the MCP server through that package.
   - Use Conventional Commits.
11. **Skill body size** — put only a decision table plus the 80% patterns in a `SKILL.md` body;
   move long tables and deep explanations into `reference/*.md` linked from the body.
12. **One home per fact** — each operational fact (the CUDA floor, the endpoint-timeout
   trap, credentials and updates, the deploy plan and verify rules, Secure vs Community Cloud,
   the answer contract, the capability matrix, the golden-path prerequisites, CPU endpoints)
   has one canonical section, listed in `hooks/canonical_facts.json`; elsewhere, link to it.
   - Ownership: the router (`skills/runpod/SKILL.md`) picks the lane and points at a golden
     path or journey; `skills/runpod-mcp/SKILL.md` owns the MCP answer contract, connection/auth
     and tool-use rules. Do not repeat one's content in the other.
   - Exception: a decision rule or safety warning an MCP-only agent needs stays inline in the
     `SKILL.md` it loads, as a one-line summary plus the link.
   - `hooks/check_skill_lint.py` flags a verbatim copy (shared 12-word runs) of a canonical
     section. If a copy is genuinely needed, add it to that block's `allow` with a reason.
13. **Concept files** — `skills/runpod-usage/concepts/*.yaml` hold exact facts; the reference
   docs explain them.
   - Follow `.claude/skills/add-concept/SKILL.md` for concepts and `.claude/skills/write-guide/SKILL.md`
     for skills, reference docs and golden paths, and run `pnpm validate --strict`,
     `pnpm check:guides` and `pnpm scan` in `ontology/tools/` before committing.
   - Guides state only facts the concept rules support; a fact a guide needs goes into a rule
     first. Every concept is covered by at least one guide, and `check:guides` fails otherwise.
   - Every file is public-facing: cite only the REST v2 spec, the public docs, a skill file in
     this repo, or a live probe. The validator rejects internal names and time-bound wording.
   - When you change a skill doc that a concept cites, re-read the citing rules (grep the
     concepts for the path) so the two do not disagree.

## Conventions

Rules:
- **Spelling:** write "Runpod" (capital R); the CLI command is `runpodctl` (lowercase).

Reference facts (not rules):
- **Auth:** everything unifies on `RUNPOD_API_KEY`; the hosted MCP is the exception
  (OAuth "Sign in with Runpod"). Companion CLIs use their own creds.
- **License:** Apache-2.0.
