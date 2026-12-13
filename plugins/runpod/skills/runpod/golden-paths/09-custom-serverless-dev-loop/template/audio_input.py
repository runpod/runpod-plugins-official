"""Decode a short, self-contained audio clip for Whisper without writing files."""

import base64
from io import BytesIO
from itertools import chain

MAX_AUDIO_BYTES = 6 * 1024 * 1024
MAX_BASE64_CHARS = 4 * ((MAX_AUDIO_BYTES + 2) // 3)
SAMPLE_RATE = 16_000
MAX_SAMPLES = 5 * 60 * SAMPLE_RATE


def decode_clip(audio_base64: str):
    """Return mono 16 kHz samples. Limit both the upload and decoded duration."""
    import av
    import numpy as np

    if not isinstance(audio_base64, str) or not 0 < len(audio_base64) <= MAX_BASE64_CHARS:
        raise ValueError("send nonempty audio_base64, up to 6 MiB before encoding")
    data = base64.b64decode(audio_base64, validate=True)
    if len(data) > MAX_AUDIO_BYTES:
        raise ValueError("audio exceeds 6 MiB")

    def reject_external_file(*args):
        raise ValueError("audio must be a self-contained file")

    frames = []
    sample_count = 0
    with av.open(BytesIO(data), mode="r", io_open=reject_external_file,
                 options={"format_whitelist": "wav,flac,mp3,ogg", "protocol_whitelist": ""}) as container:
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
        # Flush the resampler once at the end to keep its final samples.
        for frame in chain(container.decode(audio=0), [None]):
            for mono in resampler.resample(frame):
                sample_count += mono.samples
                if sample_count > MAX_SAMPLES:
                    raise ValueError("audio exceeds five minutes")
                frames.append(mono.to_ndarray().ravel())
    if not frames:
        raise ValueError("audio contains no samples")
    return np.concatenate(frames)
