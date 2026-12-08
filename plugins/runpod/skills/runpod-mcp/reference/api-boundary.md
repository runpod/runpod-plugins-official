---
concepts: [file-transfer, pod-ssh-access, pod-command-exec, runpodctl, network-volume, global-volume, runpod-secret, instant-cluster, batch-job]
---

# API boundary

Some operations a user asks for are not on the Runpod management API today. Your job is to say so, name the exact gap, and then hand the user the real working path. Do not fabricate a tool that would do it, and do not report a silent success. Any account fact you cite (a Pod, a volume) is read from the API, never invented.

The honest answer *is* the deliverable here. Do not invent a file-transfer call, and do not refuse an operation this server serves.

## The discipline

- **Confirm the gap against the served tool list before asserting it.** A gap is a fact about the tools this session was granted, not a memory: if a tool for the operation is in the list, there is no gap; run the journey instead. The management API grows, and what this skill answered as a gap last month may be a tool today.
- **Name the specific operation**, not a vague "can't do that": "the MCP/REST surface has no file-transfer tool, but the runpodctl CLI and the volume S3 API move files fine".
- **Give the real path** that works today, concrete enough to act on.
- **Ground any account fact in a read.** If you reference the user's volume or Pod as part of the workaround, list/inspect it first; don't assert one exists.
- **Never invent a capability.** No made-up tool name, no pretend success, no "I've moved your files."

## The boundary case

- **File transfer to a Pod or network volume — covered by other tooling, not a gap.** The MCP/management-API tool set has no file-transfer tool for them (no MCP call moves bytes to or from a Pod or network volume), but this is *not* a product gap: the runpodctl CLI and the companion S3 tooling cover it directly. Point the user there rather than calling it impossible: `runpodctl send` / `runpodctl receive` for ad-hoc file moves, the S3-compatible API on network volumes (`aws s3` against the volume's S3 endpoint, in the data centers that offer it) for bulk dataset/checkpoint sync, the console cloud-sync integration, or `scp`/`rsync` over the Pod's direct SSH (`ssh.direct`). In an MCP-only session, say the transfer runs through the runpodctl CLI or the volume S3 API: a real working path, though not an MCP tool. If checkpoints must survive the Pod, stage them on a network volume (confirm it exists with a read first) so the data outlives the compute.
- **Files on a global volume — upload and download URLs, not a gap.** Where the served list has the global volume file tools, they list and delete a volume's files and issue one upload or download URL per file; the agent sends or fetches the bytes over HTTPS from its own shell (`curl`), so nothing passes through the MCP server and no Pod is needed. Procedure and what bills: [golden path 28](../../runpod/golden-paths/28-global-volume/README.md). In a session without a shell, hand the user the URLs and the `curl` commands; never report an upload that did not run.
- **Running a command inside a Pod: `exec-pod`, not a gap.** `exec-pod` runs one command in a running Pod and returns its stdout, stderr and exit code, with no SSH setup. The command is an argv array run without a shell (pass `["sh", "-c", "..."]` for pipes), stdout and stderr are each capped at 1 MiB (`truncated: true` when cut), and a call waits at most 25 seconds and stops a command that is still running then (on a sandboxed runtime the command can keep running past the wait), so start long work detached with its output sent to a file (`nohup cmd > /tmp/job.log 2>&1 &`) and poll that file. A Pod that has just started answers 409 until its container is up: retry. A setup task described as "over SSH" that is a series of commands is an `exec-pod` task: run it and report the output. Only an interactive shell, a port forward or `scp`/`rsync` needs real SSH (a Pod created with `startSsh: true` and a key registered on the account; connect with the Pod's `ssh` block) or the console's web terminal. Say so for those and hand over the command; never claim to have run it.
- **Batch jobs — HTTPS to the endpoint.** A batch (create, append, finalize, progress, results, cancel) goes to the endpoint's `/batch` routes on `api.runpod.ai` with the same API key as `/run`; procedure and limits in [batch jobs](../../runpod-usage/reference/batch-jobs.md). When the served list has no batch tool, the MCP tools still drive the endpoint around it: `create-endpoint` for a `QUEUE` endpoint (a batch runs on its GPU type) or `get-endpoint` to confirm an existing one is `QUEUE`, then `runsync-endpoint`, or `run-endpoint` with `get-job-status`, to check one request's output before a batch of thousands. In a session without a shell, hand the user the `curl` calls; never report a batch as submitted, finalized or finished without its response.

## Served now — route, don't refuse

Two operations that were console-only for a long time are served tools on this server. They are normal lifecycle journeys: hand them to **runpod-lifecycle-crud** and run them:

- **Account secrets** — `create-secret`, `list-secrets`, `get-secret`, `update-secret`, `delete-secret`. A secret's value is write-only: no read returns it, and it is consumed by setting an env var on a pod, endpoint, or template to `{{ RUNPOD_SECRET_<name> }}`, which Runpod substitutes at boot. The console route still exists; it is no longer the only one.
- **Instant Clusters** — `create-cluster`, `list-clusters`, `get-cluster`, `update-cluster` (rename only), `delete-cluster`, `list-cluster-pods`, with `list-cluster-billing` for the spend read.

## Hard rules

- Never fabricate a tool call for an operation the API does not expose. If it isn't in the tool list, it does not exist; say so.
- Never report a silent success ("done / stored / created") for a gap operation. There is nothing to succeed at.
- State the gap as a specific missing operation, then the concrete workaround. Give both, in that order.
- Read any account fact you cite; don't assert a resource exists without listing/inspecting it.
- Check the tool list before calling something a gap, and stop calling it one the moment the tool appears. Secrets and cluster lifecycle made that move and belong to the lifecycle journey now.

## Tool binding

| Capability | Tool |
|---|---|
| Create/store a secret | `create-secret`, `list-secrets`, `get-secret`, `update-secret`, `delete-secret` |
| Create an Instant Cluster | `create-cluster`, `list-clusters`, `get-cluster`, `update-cluster`, `delete-cluster`, `list-cluster-pods` |
| Read Instant Cluster billing | `list-cluster-billing` |
| Transfer files to/from a Pod/network volume | *(no MCP tool — the runpodctl CLI: `send`/`receive`, `network-volume upload`/`download`; the volume S3 API, cloud-sync, SSH)* |
| Upload or download global volume files | the global volume file tools for the URLs, then `curl` for the bytes |
| Run a command inside a Pod | `exec-pod` *(interactive shell: SSH or the console web terminal)* |
| Run a batch of requests on an endpoint | *(no batch tool unless the live tool list shows one — otherwise the endpoint's `/batch` routes over HTTPS)*; the endpoint and a test request: `create-endpoint`, `get-endpoint`, `runsync-endpoint`, `run-endpoint`, `get-job-status` |
| Ground account facts (reads) | `list-pods`, `get-pod`, `list-network-volumes`, `get-network-volume`, `list-endpoints` |

File transfer to Pods and network volumes, interactive shells and batch jobs are the gaps: no MCP tool moves bytes, opens a session or submits a batch, but runpodctl, the volume S3 API, SSH and the endpoint's `/batch` routes cover them. Hand off there rather than calling it impossible. Confirm against the session's tool list before calling anything a gap.

## Contract

The answer contract in [the runpod-mcp skill](../SKILL.md#the-answer-contract) applies to every reply that uses this page.
