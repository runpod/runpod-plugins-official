"""Dual-mode Runpod handler — whisper (speech -> text) worked example.

One file, two modes, selected by the MODE_TO_RUN env var:

  MODE_TO_RUN=pod         (default) start.sh runs SSH + Jupyter and sleeps.
                          You SSH in and run `python handler.py` to exercise the
                          handler ONCE against a sample input — the interactive
                          dev loop.
  MODE_TO_RUN=serverless  start.sh calls this file, which hands `handler` to the
                          Runpod serverless SDK. Same code, now queue-driven.

The invariant that makes the loop work: the model is loaded at IMPORT time (module
level), and `handler(event)` is the exact function both modes call. So whatever you
prove with `python handler.py` on the pod is what the serverless worker will do.
"""

import os
import base64
import asyncio
import urllib.request

import runpod

from audio_input import MAX_AUDIO_BYTES, decode_clip

MODE_TO_RUN = os.getenv("MODE_TO_RUN", "pod")
MODEL_SIZE = os.getenv("WHISPER_MODEL", "base")  # tiny|base|small|medium|large-v3

# Keep the model cache on local disk. Loading weights straight off a network volume
# reads every byte over the network; to reuse downloads across workers, wrap the load
# below in VolumeCache (see the README's "Heavy things -> network volume").
MODEL_CACHE_DIR = os.getenv("MODEL_CACHE_DIR", "/app/whisper-cache")

# --- Load the model ONCE, at import (cold-start rule). Runs in BOTH modes. -------
print("------- BOOT -------")
print(f"mode={MODE_TO_RUN} model={MODEL_SIZE} cache={MODEL_CACHE_DIR}")

try:
    import torch
    _HAS_CUDA = torch.cuda.is_available()
except Exception:
    _HAS_CUDA = False

_DEVICE = "cuda" if _HAS_CUDA else "cpu"
_COMPUTE = "float16" if _HAS_CUDA else "int8"
print(f"device={_DEVICE} compute_type={_COMPUTE}")

from faster_whisper import WhisperModel

_MODEL = WhisperModel(
    MODEL_SIZE, device=_DEVICE, compute_type=_COMPUTE, download_root=MODEL_CACHE_DIR
)
print("------- MODEL READY -------")


async def handler(event):
    """Transcribe a bounded clip supplied by the job caller."""
    inp = event.get("input")
    if not isinstance(inp, dict):
        raise ValueError("input must be an object with audio_base64")
    if "audio_url" in inp:
        raise ValueError("send the clip as audio_base64")
    samples = decode_clip(inp.get("audio_base64"))
    segments, info = _MODEL.transcribe(samples, language=inp.get("language"))
    text = "".join(seg.text for seg in segments).strip()
    return {"text": text, "language": info.language, "duration": round(info.duration, 2)}


if MODE_TO_RUN == "pod":
    # Interactive dev loop: run the handler once against a known sample and print it.
    async def _main():
        sample_url = "https://raw.githubusercontent.com/openai/whisper/86098128c0b4f24f0e2aa2994de830614b474227/tests/jfk.flac"
        with urllib.request.urlopen(sample_url, timeout=30) as response:
            clip = response.read(MAX_AUDIO_BYTES + 1)
        if len(clip) > MAX_AUDIO_BYTES:
            raise ValueError("sample exceeds 6 MiB")
        result = await handler({"input": {"audio_base64": base64.b64encode(clip).decode("ascii")}})
        print("RESULT:", result)

    asyncio.run(_main())
else:
    # Serverless: identical handler, now driven by the Runpod queue.
    runpod.serverless.start(
        {
            "handler": handler,
            "concurrency_modifier": lambda current: int(os.getenv("CONCURRENCY_MODIFIER", "1")),
        }
    )
