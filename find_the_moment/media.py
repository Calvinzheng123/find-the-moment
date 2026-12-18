"""Media acquisition and normalization; no model inference."""

import io
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

import soundfile as sf
import yt_dlp
from yt_dlp.networking.common import Response

from .remote import fetch, public_url

SR = 16000
_clips = OrderedDict()
_clips_lock = threading.Lock()
# Exclude playlist demuxers that can open secondary files.
INPUT_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mp3,wav,flac,ogg,aac,opus"
MAX_DURATION = int(os.getenv("MAX_DURATION_SECONDS", "3600"))
MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "500")) * 1024 * 1024
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def timestamp(seconds):
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def fetch_direct(url, directory, *, youtube=False):
    path = Path(directory) / "download.media"
    with path.open("wb") as out:
        headers, _ = fetch(url, MAX_BYTES, output=out, youtube=youtube)
    if "text/html" in headers.get("Content-Type", ""):
        raise ValueError("Use a direct media file instead of a webpage.")
    return str(path), "Linked recording", None


class PublicYoutube(yt_dlp.YoutubeDL):
    """Constrain extractor requests too. Only download a single progressive stream."""

    def urlopen(self, req):
        if isinstance(req, str):
            req = yt_dlp.networking.Request(req)
        headers, body = fetch(
            req.url,
            8 * 1024**2,
            method=req.method,
            data=req.data,
            headers=req.headers,
            youtube=True,
        )
        return Response(io.BytesIO(body), req.url, headers)


class YoutubeUnavailable(ValueError):
    """A public-facing explanation without extractor request details."""


def youtube_info(url):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestaudio[protocol=https]/best[protocol=https]",
        "cachedir": False,
        "logger": logging.Logger("ftm.yt", level=logging.CRITICAL),
    }
    try:
        with PublicYoutube(opts) as downloader:
            info = downloader.extract_info(url, download=False, ie_key="Youtube")
    except yt_dlp.utils.DownloadError as exc:
        message = (
            "YouTube requires sign-in."
            if "sign in" in str(exc).lower()
            else "YouTube could not provide this video."
        )
        raise YoutubeUnavailable(
            message + " Upload an authorized file or import a transcript."
        ) from None
    if (
        not info
        or info.get("is_live")
        or not re.fullmatch(r"[A-Za-z0-9_-]{11}", info.get("id", ""))
    ):
        raise ValueError("Choose a single recorded YouTube video.")
    return info


def fetch_youtube(url, directory):
    info = youtube_info(url)
    path, _, _ = fetch_direct(info["url"], directory, youtube=True)
    return path, info.get("title") or "YouTube recording", info["id"]


def source_key(upload, url):
    if bool(upload) == bool(url.strip()):
        raise ValueError("Choose one source: upload a file OR enter a URL.")
    if upload:
        stat = os.stat(upload)
        if stat.st_size > MAX_BYTES:
            raise ValueError("Upload a file smaller than 500 MB.")
        return ("file", upload, stat.st_size, stat.st_mtime_ns)
    return ("url", url.strip())


def prepare_source(upload, url, progress, start=0, end=None):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        raise ValueError("Install FFmpeg and FFprobe before importing media.")
    directory = tempfile.mkdtemp(prefix="media_search_")
    try:
        progress(0.02, desc="Reading or downloading media…")
        if upload:
            source, title, video_id = upload, Path(upload).name, None
        else:
            parsed = public_url(url.strip())
            if parsed.hostname.lower() in YOUTUBE_HOSTS:
                source, title, video_id = fetch_youtube(url.strip(), directory)
            else:
                source, title, video_id = fetch_direct(url.strip(), directory)
        if start or end is not None:
            if (
                not math.isfinite(start)
                or start < 0
                or (
                    end is not None
                    and (not math.isfinite(end) or not start < end <= start + MAX_DURATION)
                )
            ):
                raise ValueError("Invalid excerpt interval.")
            trimmed = str(Path(directory) / "excerpt.mkv")
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-format_whitelist",
                    INPUT_FORMATS,
                    "-protocol_whitelist",
                    "file",
                    "-ss",
                    str(start),
                    "-i",
                    source,
                    "-t",
                    str(end - start if end is not None else MAX_DURATION + 1),
                    "-map",
                    "0:a:0",
                    "-map",
                    "0:V:0?",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-c:a",
                    "flac",
                    "-fs",
                    str(MAX_BYTES),
                    trimmed,
                ],
                capture_output=True,
                check=True,
                timeout=600,
            )
            source = trimmed
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-format_whitelist",
                INPUT_FORMATS,
                "-protocol_whitelist",
                "file",
                "-select_streams",
                "V:0",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                source,
            ],
            capture_output=True,
            timeout=30,
        )
        video = source if probe.returncode == 0 and probe.stdout.strip() else None
        # Preserve the video timeline when the audio track starts late or has gaps.
        sync_audio = ["-af", "aresample=async=1:first_pts=0"] if video else []
        progress(0.08, desc="Extracting audio…")
        wav = str(Path(directory) / "recording.wav")
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-format_whitelist",
                INPUT_FORMATS,
                "-protocol_whitelist",
                "file",
                "-i",
                source,
                "-vn",
                "-t",
                str(MAX_DURATION + 1),
                *sync_audio,
                "-ac",
                "1",
                "-ar",
                str(SR),
                "-c:a",
                "pcm_s16le",
                wav,
            ],
            capture_output=True,
            timeout=600,
        )
        if result.returncode:
            raise ValueError("Cannot decode the media. Try uploading an MP3, WAV, M4A, or MP4.")
        info = sf.info(wav)
        if info.frames == 0:
            raise ValueError("The media contains no audio.")
        if info.duration > MAX_DURATION:
            raise ValueError(
                f"The recording exceeds the {MAX_DURATION // 60}-minute limit. Increase MAX_DURATION_SECONDS or use a shorter recording."
            )
        return {
            "directory": directory,
            "wav": wav,
            "video": video,
            "duration": info.duration,
            "frames": info.frames,
            "title": title,
            "video_id": video_id,
        }
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def video_clip(video, wav, start, end, cache_dir):
    """Render the playback interval as an MP4 with the indexed audio track."""
    if not math.isfinite(start) or not math.isfinite(end) or not 0 <= start < end:
        raise ValueError("Invalid clip bounds.")
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix="moment-", suffix=".mp4", dir=cache_dir, delete=False
    ) as output:
        path = output.name
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-ss",
                str(start),
                "-format_whitelist",
                INPUT_FORMATS,
                "-protocol_whitelist",
                "file",
                "-i",
                video,
                "-ss",
                str(start),
                "-i",
                wav,
                "-t",
                str(end - start),
                "-map",
                "0:V:0",
                "-map",
                "1:a:0",
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                "-abort_on",
                "empty_output_stream",
                path,
            ],
            capture_output=True,
            check=True,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        Path(path).unlink(missing_ok=True)
        raise
    return path


# Keep only file references. Gradio owns deletion and can evict files at any time.
def cached_clip(recording, start, end, cache_dir):
    from .profiling import current

    paths = (recording["video"], recording["wav"])
    files = []
    for path in paths:
        stat = Path(path).stat()
        files.append((path, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
    key = (
        recording["active_index"],
        recording.get("title"),
        tuple(files),
        start,
        end,
        cache_dir,
        os.getenv("FTM_EMBEDDING_REVISION"),
    )
    with _clips_lock:
        path = _clips.get(key)
        if path and Path(path).is_file():
            _clips.move_to_end(key)
            if current.get() is not None:
                current.get().clip_hit = True
            return path
        path = video_clip(*paths, start, end, cache_dir)
        _clips[key] = path
        if len(_clips) > 32:
            _clips.popitem(last=False)
        return path
