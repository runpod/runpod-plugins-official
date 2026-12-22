---
lanes: [flash]
mcp: none
concepts: [flash, serverless-endpoint, worker, serverless-handler, gpu-type]
status: live-verified
verified: "2026-12-12"
evals: [runpod-flash/evals/qb-gpu-function]
---

# Golden path 03 — Whisper — Variant B: from scratch with the Runpod SDK

> **Status:** live-verified 2026-12-12 — end to end on the Runpod SDK (`rp flash dev --once`). **Evals:** [qb-gpu-function](../../../runpod-flash/evals/qb-gpu-function.eval.md). Status key: [golden-paths README](../README.md#status-legend).

**Status:** COVERED — live-verified on the Runpod SDK (`runpod` 2.5.0) 2026-12-12 with
`rp flash dev main.py --once`: an AMPERE_16 worker returned the Gettysburg transcript in 61.3 s.
The `runpod-flash` version was live-verified 2026-07-07. **Lane:** flash (code-first serverless). **When to use this variant:** you want a
**custom/lighter** worker than any Hub image — your own model size, your own I/O schema, your
own pre/post-processing — or no good Hub worker fits. You write a faster-whisper function,
iterate on a real GPU with `rp flash dev`, then `rp flash deploy`. For a heavy prebuilt model
with a solid Hub worker, prefer [Variant A — Hub](variant-a-hub.md). The Hub input schema, common gotchas,
and cost notes live in the [folder README](README.md); the flash skill is at
[../../../runpod-flash/SKILL.md](../../../runpod-flash/SKILL.md).

## Prerequisites

- Python 3.10–3.14 and the Runpod SDK in the project environment:
  ```bash
  pip install "runpod==2.5.0"        # installs the rp CLI
  ```
- A Runpod API key for non-interactive use:
  ```bash
  export RUNPOD_API_KEY=...             # https://console.runpod.io/user/settings (or: rp login)
  ```

## Walkthrough

1. Start a new file named `main.py` with the contents of [audio_input.py](../09-custom-serverless-dev-loop/template/audio_input.py). Flash dev sends the entry module to each worker. Keep the decoder and the queue function in that file. Download the sample on the client:
   ```bash
   curl -fsS -o gettysburg.wav https://raw.githubusercontent.com/runpod-workers/sample-inputs/cd21c32e5db4a3c2e323318266b15ecdbc5eb29a/audio/gettysburg.wav
   ```
   Append the following code to `main.py`:
   ```python
   import runpod

   app = runpod.App("whisper")

   _MODEL = None


   @app.queue(
       gpu="AMPERE_16",                        # whisper base needs <2 GB; broad supply
       workers=(0, 3), idle_timeout=60,        # scale-to-zero
       dependencies=["faster-whisper==1.2.1", "av==16.1.0",
                     "nvidia-cublas-cu12", "nvidia-cudnn-cu12"],  # CTranslate2 GPU libs
   )
   def transcribe(audio_base64: str) -> dict:
       from faster_whisper import WhisperModel

       samples = decode_clip(audio_base64)
       global _MODEL
       if _MODEL is None:                       # once per worker
           from ctypes import CDLL, RTLD_GLOBAL
           from importlib.resources import files

           # Make the wheel libraries visible to CTranslate2's native loader.
           for package, library in (("nvidia.cublas", "libcublas.so.12"),
                                    ("nvidia.cudnn", "libcudnn_ops.so.9")):
               CDLL(str(files(package) / "lib" / library), mode=RTLD_GLOBAL)
           _MODEL = WhisperModel("base", device="cuda", compute_type="float16")
       segments, info = _MODEL.transcribe(samples)
       return {"text": "".join(s.text for s in segments).strip(), "language": info.language}


   @runpod.local_entrypoint
   def main():
       import base64
       from pathlib import Path

       clip = base64.b64encode(Path("gettysburg.wav").read_bytes()).decode("ascii")
       out = transcribe.remote(audio_base64=clip)
       print(out)
       assert "four score" in out["text"].lower(), out
   ```
   A worker with SDK 2.5.0 reported that it could not load `libcublas.so.12` with the wheels installed. Load the two shared libraries before the first inference. Keep the model in the module cache for later jobs. The dev session sends the entry module, so the decoder belongs in that module too.

2. **Check the build offline** (no account changes):
   ```bash
   rp flash deploy main.py --build-only
   ```

3. **Iterate on a real remote GPU.** This is where you catch the payload shape and the CUDA
   libraries before shipping:
   ```bash
   rp flash dev main.py --once           # temporary endpoint, runs main(), cleans up
   ```
   For repeated edits, run a background session as shown in the flash skill's *Autonomous dev
   loop* (`kill` stops it and deletes its endpoint); each save re-runs `main()` against the
   refreshed endpoint.

4. **Ship it:**
   ```bash
   rp flash deploy main.py               # app "whisper", environment "default"
   rp flash env get default --app whisper   # shows the endpoint id
   ```

## Verify it works

From Python:

```python
import base64
from pathlib import Path
import runpod
transcribe = runpod.Queue(app="whisper", name="transcribe")
clip = base64.b64encode(Path("gettysburg.wav").read_bytes()).decode("ascii")
print(transcribe.remote(audio_base64=clip))
```

Over the Runpod job API, the function's keyword arguments are the `input` object:

```bash
set -o pipefail
base64 < gettysburg.wav | tr -d '\r\n' | jq -Rs '{input:{audio_base64:.}}' |
  curl --fail-with-body -sS "https://api.runpod.ai/v2/${EP:?Set the test endpoint ID}/runsync" \
    -H "Authorization: Bearer $RUNPOD_API_KEY" -H "Content-Type: application/json" --data-binary @-
```

Live result with the base64 Gettysburg clip (2026-12-12, SDK 2.5.0 dev session):
```
{'language': 'en', 'text': 'Four score and seven years ago, our fathers brought forth on this continent a new nation, ...'}
```
The `runpod-flash` run measured cold ~55–75 s (image pull + model download) and warm <1 s.
For the first, cold call use `/run` + poll `/status/<id>`, or `.remote()` from the SDK, which
waits up to 300 s; beyond that, `.spawn()` and `job.result(timeout=...)`.

## Variant-specific gotchas

- Use `{"input":{"audio_base64":"..."}}` for this custom app. The Hub worker in Variant A has a separate input schema.
- The custom worker accepts self-contained WAV, FLAC, MP3, and Ogg files up to 6 MiB and five minutes. Base64 increases the request size.
- The worker decodes the clip in memory. A job cannot select a download URL.
- Include the native CUDA libraries in `dependencies` for GPU inference.
- **The offline build produced a 1,055.5 MB artifact against the 1,500 MB cap**, mostly the cuDNN and cuBLAS wheels. Adding
  another large package can push it over; check with `--build-only`.

## Cost & cleanup (link back to README for shared)

Scale-to-zero (`workers=(0, 3)`) means ~$0 while idle. Teardown:

```bash
rp flash app delete whisper --yes       # every environment in the app
# or: runpodctl serverless delete <endpoint-id>
```

Full shared cost/cleanup and the 204-on-delete note are in the
[folder README](README.md#cost--cleanup-shared).
