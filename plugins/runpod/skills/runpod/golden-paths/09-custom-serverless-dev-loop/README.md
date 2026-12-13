---
lanes: [runpodctl, docker, ssh, rest, runpod-mcp]
mcp: partial
concepts: [pod, template, serverless-endpoint, serverless-handler, container-image, worker, network-volume, log-stream, volume-cache]
status: live-verified
verified: "2026-07-10"
evals: []
---

# Golden path 09 — custom serverless the hard way (iterate in a pod, then flip to serverless)

> **Status:** live-verified 2026-07-10 — end to end (pod, dual-mode image, serverless). **Evals:** none (GPU pod plus GPU endpoint; no free or cheap check exists). Status key: [golden-paths README](../README.md#status-legend).

**Goal:** ship a **custom** serverless endpoint when the easy routes don't fit — no
Hub worker exists, and `flash`'s decorator model can't express what you need (custom
system packages, a specific torch/CUDA, a bespoke model-load, non-trivial startup).
The trick: **one image, one handler, two run modes** — develop the handler
*interactively on a GPU pod* (`python handler.py` in a loop), then flip a single env
var (`MODE_TO_RUN=serverless`) so the **exact same code** becomes an endpoint.
Worked example: a whisper **speech → text** handler.
**Status:** COVERED — live-verified 2026-07-10 end to end. Ran the whole loop on a real
account: an RTX 4090 pod (`runpod-torch-v280`) transcribed the JFK sample with
`python handler.py`; the image built `--platform linux/amd64` and pushed to
`<your-registry>/whisper-dualmode:v1` reproduced it on a clean `/app`; and a serverless
endpoint from that image (`MODE_TO_RUN=serverless`) returned the **same transcription**
for the same audio — pod↔serverless parity confirmed. The commands/outputs below are the
real ones; gotchas hit live are folded in. The [`template/`](template/) files are
**vendored into this path and self-contained** — the walkthrough needs nothing external.
They were originally adapted from the community repo
[justinwlin/Runpod-GPU-And-Serverless-Base](https://github.com/justinwlin/Runpod-GPU-And-Serverless-Base)
(provenance only; not required to run this).
**Lane(s):** runpodctl (pod + template + serverless) + docker (build/push) + Runpod REST (`/run`, `/status`) + Runpod MCP (`stream-worker-logs`, for diagnosis)

## When to use this — the escape hatch

The [development loop](../../../runpod-usage/reference/development-loop.md) says
**prefer prebuilt** (Hub worker) then **flash** before building an image. Reach for
this path only when both fall short:

| Situation | Use instead |
| --- | --- |
| A maintained Hub worker does the job | Hub worker (golden path [03](../03-whisper-endpoint/variant-a-hub.md)) |
| Pure-Python handler, standard deps | **flash** (golden path [03](../03-whisper-endpoint/variant-b-flash.md)) |
| **Custom apt/system deps, pinned CUDA/torch, heavy or unusual startup, or you need to debug the model interactively on a GPU before committing to an image** | **this path (09)** |

09 is slower than flash but gives you a **real GPU shell to iterate in** and total
control over the image — the thing you want when something new to serverless is
misbehaving and you need to poke at it live.

## The core idea: one handler, two modes

```
                       MODE_TO_RUN
                            |
        +-------------------+--------------------+
        | pod (default)                          | serverless
        v                                        v
  start.sh: SSH + Jupyter, sleep            start.sh: python handler.py
  you SSH in, run `python handler.py`  -->  runpod.serverless.start({handler})
  → runs handler() ONCE on a sample         → runs handler() PER JOB
        \______________  same handler.py, same module-level model load  ____________/
```

The invariant: the model loads at **import time** (module level — the cold-start
rule), and `handler(event)` is the **same function** both modes call. So whatever
`python handler.py` proves on the pod is what the serverless worker will do. No
"works in dev, breaks in prod" gap.

## The template (vendored in [`template/`](template/))

A trimmed, whisper-flavored version of the base repo. Four files:

| File | Role |
| --- | --- |
| [`handler.py`](template/handler.py) | Loads whisper once at import; `handler(event)` transcribes the bytes in `audio_base64`; `pod` mode runs it once on a sample, `serverless` mode hands it to the SDK. |
| [`audio_input.py`](template/audio_input.py) | Checks the input size and duration, then decodes a self-contained audio file in memory. |
| [`start.sh`](template/start.sh) | `pod` → SSH + Jupyter + `sleep infinity`; `serverless` → `python handler.py`. |
| [`Dockerfile`](template/Dockerfile) | `ARG BASE_IMAGE` defaulting to the exact image behind `runpod-torch-v280` (`runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404`) so torch/CUDA already match hosts; installs the deps, copies the two scripts. |
| [`requirements.txt`](template/requirements.txt) | `runpod` + `faster-whisper` (torch comes from the base image — don't reinstall it). The Dockerfile installs them in **two steps** — see the cryptography gotcha below. |

The example runs Jupyter as root inside the Pod. It binds to loopback and keeps Jupyter authentication enabled. For notebook access, forward local port 8888 through the Pod's SSH connection. Retrieve the login token inside that session with `jupyter server list`. Keep the token out of shared output.

## Walkthrough — the repeatable loop

### 1. Provision a dev pod (interactive, from an official base)
Create a GPU pod on an official Runpod PyTorch template (or the base repo's
template), register an SSH key first, remove it when done. Same shape as golden path
[06](../06-dev-pod/README.md)/[07](../07-network-volume-handoff/README.md):
If the wait times out or you interrupt it, the Pod may still be running. Read its ID from the CLI error. Inspect that Pod before you retry. [CLI errors](../../../runpodctl/reference/output-and-errors.md)

```bash
# Run this block in a Bash script. A failed command stops the script.
set -e
POD=$(runpodctl pod create --name whisper-dev-09 \
  --template-id runpod-torch-v280 --gpu-id "NVIDIA GeForce RTX 4090" \
  --data-center-ids EU-RO-1 --container-disk-in-gb 30 \
  --ssh --wait)
POD_ID=$(jq -er '.id | strings | select(length > 0)' <<< "$POD")
SSH_INFO=$(jq -ec '.ssh | objects' <<< "$POD")
IP=$(jq -er '.ip | strings | select(length > 0)' <<< "$SSH_INFO")
PORT=$(jq -er '.port | tonumber | select(. == floor and . > 0 and . <= 65535)' <<< "$SSH_INFO")
KEY=$(jq -er '.ssh_key.path | strings | select(length > 0)' <<< "$SSH_INFO")
```
Verified (2026-07-10): pod `5dsx6eoxk02fod` (RTX 4090, EU-RO-1, $0.69/hr) came up with an
SSH endpoint within ~2 min. `runpod-torch-v280` resolves to the image
`runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404`; inside, `python3` was 3.12.3 and
`torch` `2.8.0+cu128` with `torch.cuda.is_available()` `True`.

### 2. Iterate the handler IN the pod (`python handler.py` loop)
SSH in, drop the template into `/app`, and run the pod-mode self-test until it
transcribes. This is the fast inner loop — **no image rebuild per change**:
```bash
# copy the template files up to /app on the pod (scp uses -P for the port, ssh uses -p):
ssh -i "$KEY" -o "HostKeyAlias=runpod-${POD_ID:?Set the target Pod ID}" -o StrictHostKeyChecking=accept-new -p "$PORT" root@"$IP" 'mkdir -p /app'
scp -i "$KEY" -o "HostKeyAlias=runpod-${POD_ID:?Set the target Pod ID}" -o StrictHostKeyChecking=accept-new -P "$PORT" \
  template/handler.py template/audio_input.py template/start.sh template/Dockerfile template/requirements.txt \
  root@"$IP":/app/

# then install deps + run the pod-mode self-test over SSH (no image rebuild per change):
# faster-whisper installs clean; runpod needs two extra pip flags on this base (see below)
ssh -i "$KEY" -o "HostKeyAlias=runpod-${POD_ID:?Set the target Pod ID}" -o StrictHostKeyChecking=accept-new -p "$PORT" root@"$IP" 'cd /app && \
  pip install --break-system-packages faster-whisper==1.2.1 av==16.1.0 && \
  pip install --break-system-packages --ignore-installed cryptography runpod==2.5.0 && \
  python3 handler.py'         # MODE_TO_RUN defaults to "pod" → runs once on the JFK sample
```
Verified output on the pod (whisper `base`, cuda `float16`):
```text
------- BOOT -------
mode=pod model=base cache=/app/whisper-cache
device=cuda compute_type=float16
------- MODEL READY -------
RESULT: {'text': 'And so, my fellow Americans, ask not what your country can do for you, ask what you can do for your country.', 'language': 'en', 'duration': 11.0}
```
The template pins PyAV 16.1.0 and faster-whisper 1.2.1. The input decoder converts audio to mono 16 kHz samples before it calls Whisper.

Edit `handler.py`, re-run, repeat. Each `pip install` / `apt-get install` you needed
**goes into `requirements.txt` / the Dockerfile** — that list is the whole deliverable
of this step.

> **Install gotcha hit live (folded into the Dockerfile):** on the `runpod/pytorch`
> base, `pip install -r requirements.txt` fails two ways. (1) pip is PEP-668
> "externally managed" → pass `--break-system-packages`. (2) `runpod` wants a newer
> `cryptography` than the base's **Debian-managed** one, which pip refuses to uninstall
> (`Cannot uninstall cryptography 41.0.7 … no RECORD file`) → install `runpod` with
> `--ignore-installed cryptography`. `faster-whisper` has no such conflict, so install it
> first, on its own.

### 3. Bake it into an image and build for amd64
Fold your recorded deps into the Dockerfile/requirements, then build **for the
right architecture** (Runpod hosts are x86_64) and push:
```bash
docker build --platform linux/amd64 -t <you>/whisper-dualmode:v1 template/ --push
```
The July 2026 image build used Runpod SDK 1.10.1 (digest `sha256:e1f739029af2…`). The current Dockerfile pins SDK 2.5.0. Record the digest of your own build.
> Pin an explicit tag (`:v1`), never `:latest` (see
> [`../../../runpod-usage/reference/docker.md`](../../../runpod-usage/reference/docker.md)).
> Swap `--build-arg BASE_IMAGE=...` to change torch/CUDA (matrix in the Dockerfile header).

### 4. Parity check — run `python handler.py` in *your* image on a clean `/app`
Before serverless, run the handler from the image you just built (still
`MODE_TO_RUN=pod`, clean `/app`, no live patches). This proves the **image** works, not
just your hand-patched pod — catching "forgot to add a dep to the Dockerfile" before it
becomes a serverless cold-start failure. Either redeploy a pod from the image, or run it
locally (the CMD is the pod-mode start script, so override it to run the self-test once):
```bash
docker run --rm --platform linux/amd64 <you>/whisper-dualmode:v1 python handler.py
```
Verified (local `docker run`, 2026-07-10): the built image transcribed the JFK sample on a
clean `/app` with the **identical text** the pod produced (here on CPU → `device=cpu
compute_type=int8`, since a laptop has no NVIDIA GPU; the transcription text is the same).

### 5. Flip to serverless — same image, one env var
`runpodctl serverless create` takes **`--template-id` / `--hub-id`, NOT an image name**
(there is no `--image-name` flag), so deploying your own image is a **two-step**: register
a **serverless template** that points at the tag and carries `MODE_TO_RUN=serverless`, then
create the endpoint from that template, scale-to-zero:
```bash
# 1. serverless template with the image + the env that flips the mode (--env takes JSON)
runpodctl template create --name whisper-dualmode-sl --serverless \
  --image <you>/whisper-dualmode:v1 --container-disk-in-gb 15 \
  --env '{"MODE_TO_RUN":"serverless"}'                  # → template id, e.g. nnbpsuubpi
  # heavy models on a volume? wrap the model load in VolumeCache (see below)

# 2. endpoint from that template (gpu-id, not gpu-type; workers-min 0 = scale-to-zero)
runpodctl serverless create --name whisper-custom \
  --template-id <template-id> \
  --gpu-id "NVIDIA GeForce RTX 4090" \
  --workers-min 0 --workers-max 2 --idle-timeout 60
  # heavy models -> --network-volume-id <vol-id> (pins the DC; see the throttle gotcha)
```
Verified: the created endpoint reported `template.env` `{"MODE_TO_RUN":"serverless"}` — the
mode flip is baked into the template, so every worker serves instead of sleeping.

> **GPU-pool throttle hit live (don't pin the DC unless a volume forces you to):** the first
> attempt pinned `--data-center-ids EU-RO-1` even with no volume attached. `/health` showed
> `workers: {throttled: 1}` and the job sat `IN_QUEUE` for 4+ min — RTX 4090 was scarce in
> that one DC. Deleting and recreating **without** the DC pin (letting the scheduler pick any
> DC with a 4090) put a worker into `initializing` immediately. Only pin the DC when a
> network volume requires it.

### 6. Verify with a real request — "up" ≠ "ready"
Send a short WAV, FLAC, MP3, or Ogg clip as base64. The worker accepts up to 6 MiB and five minutes per job. It decodes the bytes in memory. Only the Pod self-test downloads the pinned JFK sample. To submit the same sample, download it on the client and stream the JSON request body:
```bash
set -e
set -o pipefail
curl -fsS -o jfk.flac https://raw.githubusercontent.com/openai/whisper/86098128c0b4f24f0e2aa2994de830614b474227/tests/jfk.flac
base64 < jfk.flac | tr -d '\r\n' | jq -Rs '{input:{audio_base64:.}}' |
  curl --fail-with-body -sS "https://api.runpod.ai/v2/${EP:?Set the test endpoint ID}/run" \
    -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' --data-binary @-
# → {"id":"<job-id>","status":"IN_QUEUE"}   then poll /status/<job-id> until COMPLETED
```
Historical result with the original URL input (2026-07-10) — the first (cold) call returned `COMPLETED`, `delayTime`
~59.9 s (worker spin-up + image pull), `executionTime` 2.26 s (GPU transcription):
```json
{"status":"COMPLETED","delayTime":59877,"executionTime":2257,
 "output":{"text":"And so my fellow Americans, ask not what your country can do for you, ask what you can do for your country.",
           "language":"en","duration":11}}
```
**Parity confirmed:** the serverless worker returned the **same words** the pod produced from
the same handler — only a single comma differs ("And so my …" vs the pod's "And so, my …"),
a float16-decoding-level nuance, not a code/deploy gap. Same image, same `handler()`, same
result: the dual-mode invariant holds end to end.

## Heavy things → network volume (don't bake giant weights)
Small models (whisper `base` ≈ 140 MB) are fine baked in. For **large** weights
(`large-v3`, LLMs, LoRA stacks) don't fatten the image — keep a copy on a **network
volume** and restore it to local disk on each cold start. The volume is the same one golden
path [07](../07-network-volume-handoff/README.md) hands off: the pod sees it at **`/workspace`**,
serverless at **`/runpod-volume`**.
- Keep the model cache on the container disk (the handler's default, `/app/whisper-cache`),
  not under `/runpod-volume`. Loading straight off the mount reads every byte over the
  network, which measured slower than restoring the files to local disk first.
- Wrap the load in `VolumeCache` (Runpod Python SDK `runpod>=1.12.0`) inside `handler.py`.
  A cold worker copies the files an earlier worker saved, loads from local disk, and saves
  anything new back to the volume. This step was not part of the 2026-07-10 live run.
  ```python
  from runpod.serverless import VolumeCache

  with VolumeCache(dirs=[MODEL_CACHE_DIR]):          # replaces the plain _MODEL = WhisperModel(...)
      _MODEL = WhisperModel(
          MODEL_SIZE, device=_DEVICE, compute_type=_COMPUTE, download_root=MODEL_CACHE_DIR
      )
  ```
- Size `--container-disk-in-gb` for the whole model plus headroom; the restore writes there.
  Full behavior and measured numbers:
  [model-caching](../../../runpodctl/reference/model-caching.md#network-volume--load-from-local-disk-with-volumecache).

## Verify it works (all three passed live, 2026-07-10)
1. ✅ `python handler.py` on the pod printed a correct JFK transcription (`en`, 11.0 s).
2. ✅ The **built image** reproduced that in pod mode on a clean `/app` (step 4).
3. ✅ The serverless endpoint returned the **same** transcription for the same audio
   (step 6) — pod↔serverless parity, proven from outside via a real `/run`.
Green: #3 passed via a real `/run` from off-platform.

## Gotchas this path will hit
- **`runpodctl serverless create` has no image flag:** it takes `--template-id` /
  `--hub-id`, not an image name. Deploy your own image via a **serverless template**
  first (step 5). The GPU flag is `--gpu-id` (not `--gpu-type`).
- **`cryptography` won't uninstall on the `runpod/pytorch` base:** `pip install runpod`
  fails with `Cannot uninstall cryptography 41.0.7 … no RECORD file` because the base's
  copy is Debian-managed. Install `runpod` with `--ignore-installed cryptography`
  (and `--break-system-packages` for PEP-668). Baked into the Dockerfile's two-step install.
- **Scarce-GPU throttle from pinning one DC:** attaching `--data-center-ids <one DC>`
  with no volume can leave workers `throttled` and jobs stuck `IN_QUEUE`. Don't pin the DC
  unless a network volume forces it; let the scheduler pick any DC with your GPU.
- **Arch mismatch:** build `--platform linux/amd64` or the worker dies with
  "exec format error" ([docker.md](../../../runpod-usage/reference/docker.md), the #1 deploy failure).
- **`:latest` is a trap:** pin explicit tags; Runpod caches images per host and will
  serve a stale `latest`.
- **Load the model at import, not per request** — the whole dual-mode invariant (and
  the cold-start rule) depends on it. Same as the flash "load once" rule.
- **Empty input:** the serverless SDK rejects an empty `{"input":{}}` — send real
  field (`audio_base64`). (Same bite as golden paths 07/08.)
- **`MODE_TO_RUN` default is `pod`** — if you forget to set it on the endpoint, the
  worker will start Jupyter and sleep instead of serving. Always set
  `--env MODE_TO_RUN=serverless`.
- **ctranslate2/CUDA:** `faster-whisper` bundles its own CUDA runtime; keep it on an
  official `runpod/pytorch` base to avoid CUDA-version fights. If you see cuDNN/CUDA
  load errors, that's the base-image torch/CUDA not matching — pin via `BASE_IMAGE`.
- **Diagnosis:** if a serverless job times out but the worker looks healthy, pull
  worker logs with the Runpod MCP `stream-worker-logs` before assuming a broken image
  — it's usually a handler/payload bug (lesson from [07](../07-network-volume-handoff/README.md)).
- **Volume DC pinning:** volume + pod + endpoint must share the data center.

## Cost & cleanup
```bash
runpodctl pod delete "$POD_ID"              # after you've built the image
runpodctl serverless delete <endpoint-id>  # scale-to-zero (~$0 idle) but delete when done
runpodctl template delete <template-id>    # the serverless template from step 5 (free, but tidy)
runpodctl network-volume delete <vol-id>   # if you created one (pod removed first)
runpodctl pod list && runpodctl serverless list && runpodctl network-volume list   # confirm clean
```
Pod cost guard: `runpodctl pod delete "$POD_ID"` when done. The pushed
Docker image (`<your-registry>/whisper-dualmode:v1`) is kept — endpoints reference it by tag.

## Relation to the other paths
- **03 (whisper)** is the *easy* whisper: a Hub worker or flash. **Start there.**
- **05 (model → endpoint)** is the docker→endpoint pipeline for a *fixed* model baked
  in. **09 adds the interactive pod dev loop and the dual-mode image** — the thing you
  want while the handler is still changing.
- **07 (volume handoff)** is how 09 serves heavy weights without a fat image.
- Provenance (optional, community repo): [justinwlin/Runpod-GPU-And-Serverless-Base](https://github.com/justinwlin/Runpod-GPU-And-Serverless-Base)
  — the fuller third-party version with more base-image tags and a Jupyter-first pod
  setup. The vendored `template/` here is self-contained; this repo is not needed to run the path.

## Skill facts confirmed / folded back (live run 2026-07-10)
- **`runpodctl serverless create` deploys a custom image via a template, not a flag.**
  Confirmed the two-step: `template create --serverless --image … --env '{JSON}'` then
  `serverless create --template-id …`. `--env` on `template create` takes a **JSON object**;
  `--gpu-id` (not `--gpu-type`). Matches
  [`endpoint-workflows.md`](../../../runpod-usage/reference/endpoint-workflows.md) /
  [`docker.md`](../../../runpod-usage/reference/docker.md).
- **`faster-whisper` needs no extra CUDA libs** on the `runpod-torch-v280` base
  (`runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404`) — it ran on cuda `float16` out of the
  box. But **`runpod` + `cryptography`** needs the `--ignore-installed cryptography`
  (+`--break-system-packages`) install — now recorded in `docker.md` and `gotchas.md`.
