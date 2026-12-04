#!/usr/bin/env bash
# Publish the Claude directory edition of the plugin to the claude-directory
# branch. The branch holds only plugins/runpod (filtered by
# build_claude_directory.py) and a README, so the directory scans exactly what
# it lists and no workflow runs there.
#
# Usage: publish_claude_directory.sh [remote]   (default remote: origin)
set -euo pipefail

remote="${1:-origin}"
branch="claude-directory"
repo_root="$(git rev-parse --show-toplevel)"
source_sha="$(git rev-parse HEAD)"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

python3 "$repo_root/scripts/build_claude_directory.py" --out "$work/tree/plugins/runpod"

cat >"$work/tree/README.md" <<README
# Runpod plugin: Claude directory edition

This branch is generated. Do not edit it by hand.

It holds the Runpod plugin as listed in Anthropic's plugin directory: the
plugin from \`main\` with the edits in \`scripts/claude_directory_rules.json\`
applied. The full plugin lives on \`main\`.

Built from ${source_sha}.
README

export GIT_INDEX_FILE="$work/index"
git --work-tree="$work/tree" add -A .
tree="$(git write-tree)"

parent=""
if git fetch --quiet "$remote" "$branch" 2>/dev/null; then
  parent="$(git rev-parse FETCH_HEAD)"
  parent_plugin="$(git rev-parse "$parent:plugins/runpod")"
  if [ "$parent_plugin" = "$(git rev-parse "$tree:plugins/runpod")" ]; then
    echo "claude-directory: plugin unchanged, nothing to publish"
    exit 0
  fi
fi

message="build: Claude directory edition from ${source_sha:0:7}"
if [ -n "$parent" ]; then
  commit="$(git commit-tree "$tree" -p "$parent" -m "$message")"
else
  commit="$(git commit-tree "$tree" -m "$message")"
fi
git push "$remote" "$commit:refs/heads/$branch"
echo "claude-directory: published $commit"
