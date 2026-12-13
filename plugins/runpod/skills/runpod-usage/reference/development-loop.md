---
concepts: [pod, serverless-endpoint, container-image, job, gpu-type, cpu-flavor]
---

# The Runpod development loop (golden loop)

Every Runpod task an agent runs follows the same spine — proven across the golden
paths (Ollama pod, ComfyUI pod, Whisper endpoint). Learn this loop; it has two
specializations depending on the workload shape.

```
decide shape → prefer prebuilt → plan resources → provision → (set up if scratch)
   → run/deploy → VERIFY with a real request → deliver → cost-guard + teardown
```

## 1. Decide the workload shape

- **A server you open / interactive / long-lived** (Ollama, ComfyUI, Jupyter,
  training) → a **pod**. Reached at a proxy URL. Detailed loop: `pod-workflows.md`.
- **A request/response API that should scale to zero** (transcription, inference
  endpoint) → a **serverless endpoint**. Invoked via `/run`/`/runsync`. Detailed
  loop: `endpoint-workflows.md`.

See `concepts.md` if unsure.

## 2. Prefer a prebuilt / known option before building from scratch

This is the biggest lever for speed and reliability:

- Pod service → look for an **official Runpod template / prebuilt image**
  (`runpodctl template search <app>`) — it auto-starts and skips the install
  gotchas. Official pod templates are indexed in
  [`runpod-templates`](../../runpod-templates/SKILL.md).
- Serverless → look for a **Hub worker** (`runpodctl hub search <app>`).
- Build **from scratch** (install on a pod, or `flash`, or a custom image) only
  when no good prebuilt exists, or you need something **custom or lighter** than
  what's shipped.
- **Exception:** when the user explicitly requests a custom template project or
  Dockerfile, that is the deliverable (route to `runpod-build-template`); an existing
  prebuilt does not replace it.

## 3. Plan resources

GPU/VRAM and the **CUDA floor** (`gpu-selection.md` — default
`--min-cuda-version 12.8` on any GPU create; a create with no floor accepts any host
CUDA version and a modern image can land on one too old to run it), storage
(**default a persistent volume**: global for read-mostly files, network for the working directory — `storage.md`), and the execution lane (`../../runpod/SKILL.md` router:
runpod-mcp / runpodctl / flash).

- **Show the plan and its price, then wait for the go.** In every lane, a request to
  deploy, set up or create something asks for the plan, not for the create. Before a create
  that bills (a Pod, an endpoint, a network or global volume, a cluster, an `rp flash dev`
  session or `rp flash deploy`), tell the user what will be created and its hourly price,
  read from the catalog just now: for a GPU, `price.secure` (a Secure Cloud Pod) or
  `price.serverless` (an endpoint's pool) on `GET /v2/catalog/gpus` (MCP `list-gpu-types`),
  per GPU per hour, times the GPU count (`runpodctl gpu list` carries the Pod rates); for a
  CPU flavor, `price.securePerVcpu` (Pod) or `price.serverlessPerVcpu` (endpoint) on
  `GET /v2/catalog/cpus` (MCP `list-cpu-types`), per vCPU per hour, times the vCPU count.
  Give a volume's storage cost as well. End the turn on that plan, and create only once the
  user says go in this conversation. Anything that bills while idle, such as a warm worker,
  is priced per hour and per month, and goes in only when the user asked for it by name or
  accepts that price. If the price moves before or during the work (a GPU type the plan did
  not price, a wider pool, a bigger class), quote the new figure and get a fresh go. When
  nobody can reply in this conversation (CI, a scheduled job, a headless SDK run): put the
  plan and price in the output. Create only resources explicitly authorized by the task. A request for a price or plan grants no authority to deploy. A cluster, and
  anything a migration creates (`runpod-migrate`, `runpod-cloud-migrate`), are the
  exceptions: they wait for a go even when nobody can reply, so the plan and price go in the
  output and nothing is created.
- **Default to Secure Cloud.** Only deploy Community Cloud when the user explicitly asks
  (`runpodctl pod create` already defaults to `--cloud-type SECURE`; don't override it).
  Why: [`gpu-selection.md`](gpu-selection.md#step-5-secure-vs-community-cloud).
- **Cache vs network volume is a latency call, not a cost call.** Download time is never
  billed, but on a cache miss Runpod holds the worker start until the model lands: the
  job sits in the queue and the endpoint looks idle. Latency-sensitive → pre-load a
  network volume; otherwise the cache is the cheaper default. Cache capacity is per
  machine, so time both on the user's own endpoint rather than quoting a threshold. See
  [`runpodctl/reference/model-caching.md`](../../runpodctl/reference/model-caching.md).

## 4. Provision & 5. Set up

Provision through the chosen lane. If from-scratch, do the setup step of the
matching sub-loop (pods: SSH-exec install; serverless: write handler / build image).
Prebuilt options usually skip setup entirely.

## 6. Verify with a real request — "up" ≠ "ready"

The load-bearing step. A pod showing **Running**, or a serverless worker showing
**ready**, does **not** mean it serves. Always confirm from **outside** with a real
call, and expect a warm-up window:

- **Pod:** poll the proxy URL until it answers — expect ~30–60s of **502s** during
  boot.
- **Serverless:** send a real input; the **first call cold-starts** (may exceed
  `runsync`'s 60s → use `/run` + poll `/status/<id>`). A worker that is `ready` but
  leaves jobs `IN_QUEUE` with `inProgress: 0` is a **broken image** — switch, don't
  wait.

Only report success once a real request returns the right result.

## 7. Deliver

Return the access URL (pod) or endpoint id + a **working sample call** (serverless),
and note the security posture (proxy URLs and endpoints are public unless you add
auth).

## 8. Escalate on manual steps

If something needs a human — OAuth, a quota/capacity increase, a gated-model
license, a missing credential, a payment issue — **stop and say exactly what's
blocked**. Don't spin or fake progress.

## 9. Cost-guard + teardown

- Pod → `runpodctl pod remove <pod-id>` when done.
- Serverless → `--workers-min 0` (scale-to-zero, ~$0 idle).
- Delete test resources when done (`runpodctl pod remove` / `serverless delete` /
  `rp flash app delete`; then any network volume).

## Which sub-loop?

| Workload | Sub-loop |
| --- | --- |
| A service you open at a URL (Ollama, ComfyUI, dev box, training) | `pod-workflows.md` |
| A request/response API that scales to zero (Whisper, inference) | `endpoint-workflows.md` |
