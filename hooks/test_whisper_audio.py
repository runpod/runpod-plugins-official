"""Exercise the golden path 09 handler with the example's real audio decoder."""

import asyncio
import base64
from io import BytesIO
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

TEMPLATE = (Path(__file__).resolve().parents[1] / "plugins/runpod/skills/runpod/golden-paths"
            / "09-custom-serverless-dev-loop/template")
sys.path.insert(0, str(TEMPLATE))
import audio_input


def silent_wav():
    buffer = BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setparams((1, 2, 16_000, 0, "NONE", ""))
        writer.writeframes(bytes(32_000))
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class AudioTests(unittest.TestCase):
    def test_decode_clip(self):
        samples = audio_input.decode_clip(silent_wav())
        self.assertEqual(len(samples), 16_000)
        self.assertFalse(samples.any())

    def test_reject_bad_input(self):
        for value in (None, "", "%%%%", "A" * (audio_input.MAX_BASE64_CHARS + 1)):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                audio_input.decode_clip(value)

    def test_limit_decoded_duration(self):
        with patch.object(audio_input, "MAX_SAMPLES", 15_999), self.assertRaisesRegex(ValueError, "five minutes"):
            audio_input.decode_clip(silent_wav())

    def test_queue_handler(self):
        with patch.dict(os.environ, MODE_TO_RUN="serverless"), patch("faster_whisper.WhisperModel") as model, \
                patch("runpod.serverless.start") as start:
            runpy.run_path(str(TEMPLATE / "handler.py"))
            handler = start.call_args.args[0]["handler"]
            for inp in ([], {"audio_url": "https://example.invalid/clip", "audio_base64": silent_wav()}):
                with self.subTest(inp_type=type(inp).__name__), self.assertRaisesRegex(ValueError, "audio_base64"):
                    asyncio.run(handler({"input": inp}))
            transcribe = model.return_value.transcribe
            transcribe.assert_not_called()
            transcribe.return_value = ([SimpleNamespace(text="silence")], SimpleNamespace(duration=1.0, language="en"))
            result = asyncio.run(handler({"input": {"audio_base64": silent_wav(), "language": "en"}}))
            samples, = transcribe.call_args.args
            self.assertEqual(len(samples), 16_000)
            self.assertEqual(transcribe.call_args.kwargs, {"language": "en"})
            self.assertEqual(result, {"text": "silence", "duration": 1.0, "language": "en"})


if __name__ == "__main__":
    unittest.main()
