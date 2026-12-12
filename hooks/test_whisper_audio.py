"""Exercise the golden path 09 handler with the example's real audio decoder."""

import asyncio
import base64
import os
import runpy
import sys
import unittest
import wave
from importlib import import_module
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "plugins/runpod/skills/runpod/golden-paths"
    / "09-custom-serverless-dev-loop/template"
)
sys.path.insert(0, str(TEMPLATE))
audio_input = import_module("audio_input")


def silent_wav() -> str:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setparams((1, 2, 16_000, 0, "NONE", ""))
        writer.writeframes(bytes(32_000))
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class AudioTests(unittest.TestCase):
    def test_decode_clip(self) -> None:
        samples = audio_input.decode_clip(silent_wav())
        self.assertEqual(len(samples), 16_000)
        self.assertFalse(samples.any())

    def test_reject_bad_input(self) -> None:
        for value in (None, "", "%%%%", "A" * (audio_input.MAX_BASE64_CHARS + 1)):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                audio_input.decode_clip(value)

    def test_limit_decoded_duration(self) -> None:
        with (
            patch.object(audio_input, "MAX_SAMPLES", 15_999),
            self.assertRaisesRegex(ValueError, "five minutes"),
        ):
            audio_input.decode_clip(silent_wav())

    def test_queue_handler(self) -> None:
        with (
            patch.dict(os.environ, MODE_TO_RUN="serverless"),
            patch("faster_whisper.WhisperModel") as model,
            patch("runpod.serverless.start") as start,
        ):
            runpy.run_path(str(TEMPLATE / "handler.py"))
            handler = start.call_args.args[0]["handler"]
            invalid_inputs: tuple[object, ...] = (
                [],
                {"audio_url": "https://example.invalid/clip", "audio_base64": silent_wav()},
            )
            for inp in invalid_inputs:
                with (
                    self.subTest(inp_type=type(inp).__name__),
                    self.assertRaisesRegex(ValueError, "audio_base64"),
                ):
                    asyncio.run(handler({"input": inp}))
            transcribe = model.return_value.transcribe
            transcribe.assert_not_called()
            transcribe.return_value = (
                [SimpleNamespace(text="silence")],
                SimpleNamespace(duration=1.0, language="en"),
            )
            result = asyncio.run(
                handler({"input": {"audio_base64": silent_wav(), "language": "en"}})
            )
            (samples,) = transcribe.call_args.args
            self.assertEqual(len(samples), 16_000)
            self.assertEqual(transcribe.call_args.kwargs, {"language": "en"})
            self.assertEqual(result, {"text": "silence", "duration": 1.0, "language": "en"})


if __name__ == "__main__":
    unittest.main()
