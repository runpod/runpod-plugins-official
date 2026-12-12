"""Run the published handoff block with local stand-ins for the CLI and SSH."""

import os
import subprocess
from pathlib import Path

guide = Path(__file__).resolve().parents[1] / (
    "plugins/runpod/skills/runpod/golden-paths/07-network-volume-handoff/README.md"
)
block = next(
    part.split("\n```", 1)[0]
    for part in guide.read_text().split("```bash\n")
    if "runpodctl pod create --name handoff-writer" in part
)
stubs = """
runpodctl() {
    case "$1 $2" in
        'pod create')
            [ "$FAIL" != create ] || return 1
            printf '{"id":"test-pod","ssh":%s}\n' "$SSH_JSON" ;;
        'pod delete')
            [ "$3" = test-pod ] || return 1
            echo delete ;;
        *) return 1 ;;
    esac
}
ssh() {
    echo ssh
    [ "$2" = '/tmp/a key' ] && [ "$FAIL" != write ]
}
"""
ready = '{"ip":"127.0.0.1","port":12345,"ssh_key":{"path":"/tmp/a key"}}'
for failure, info, calls in [
    ("create", ready, []),
    ("lookup", "null", []),
    ("not-ready", "{}", []),
    ("bad-port", ready.replace("12345", "0"), []),
    ("missing-key", ready.replace('"/tmp/a key"', "null"), []),
    ("write", ready, ["ssh"]),
    ("", ready, ["ssh", "delete"]),
]:
    result = subprocess.run(
        ["bash", "-c", stubs + block],
        check=False,
        capture_output=True,
        text=True,
        env=dict(
            os.environ,
            FAIL=failure,
            VOL_ID="test-volume",
            POD_ID="stale",
            SSH_JSON=info,
            IP="stale",
            KEY="stale",
            PORT="22",
        ),
    )
    if result.stdout.splitlines() != calls or (result.returncode == 0) != (failure == ""):
        raise SystemExit(f"Handoff check failed for {failure or 'success'}: {result}")
print("Pod handoff checks passed")
