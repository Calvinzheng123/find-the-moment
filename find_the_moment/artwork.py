"""Small previews from already imported media. Browsing never fetches remote URLs."""

import base64
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf


def _wave(path):
    # Sample at most 64 short windows even for multi-hour audio.
    with sf.SoundFile(path) as stream:
        if not len(stream):
            return ""
        peaks = []
        for index in range(64):
            stream.seek(index * len(stream) // 64)
            samples = stream.read(min(1024, max(1, len(stream) // 64)), dtype="float32")
            peaks.append(float(np.max(np.abs(samples))))
    scale = max(max(peaks), 0.001)
    heights = [max(1, round(27 * (v / scale) ** 0.5)) for v in peaks]
    bars = "".join(f"M{2 + i * 4} {32 - h}v{2 * h}" for i, h in enumerate(heights))
    return f'<svg class="wave" viewBox="0 0 256 64" aria-hidden="true"><path d="{bars}"/></svg>'


@lru_cache(maxsize=128)
def _render(path, modified, duration):
    if path.name == "recording.wav":
        return _wave(path)
    if path.name == "source.video":
        data = subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-nostdin",
                "-protocol_whitelist",
                "file",
                "-ss",
                str(min(45, duration * 0.25)),
                "-i",
                str(path),
                "-vf",
                "scale=360:200:force_original_aspect_ratio=decrease",
                "-frames:v",
                "1",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "-",
            ],
            capture_output=True,
            check=True,
            timeout=4,
        ).stdout
    else:
        with path.open("rb") as stream:
            data = stream.read(250_001)
    if not data.startswith(b"\xff\xd8") or len(data) > 250_000:
        return ""
    return f'<img alt="" loading="lazy" src="data:image/jpeg;base64,{base64.b64encode(data).decode()}">'


def artwork(row):
    if not row.get("directory") or not row["media"]:
        return ""
    for name in ("cover.jpg", "source.video", "recording.wav"):
        path = Path(row["directory"]) / name
        try:
            preview = _render(path, path.stat().st_mtime_ns, row.get("duration") or 0)
            if preview:
                return preview
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            continue
    return ""
