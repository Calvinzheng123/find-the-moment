"""Convert validated sources to ordinary catalog entries and immutable indexes."""

import hashlib
import html
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlunsplit
from xml.etree import ElementTree

from .engine import LOCK
from .media import YOUTUBE_HOSTS, prepare_source, source_key, youtube_info
from .remote import fetch, public_url

TEXT = {".srt", ".vtt", ".txt"}
MEDIA = {
    ".mp3",
    ".wav",
    ".mp4",
    ".m4a",
    ".flac",
    ".ogg",
    ".webm",
    ".mov",
    ".aac",
    ".mkv",
    ".opus",
    ".m4v",
}
TEXT_LIMIT = 2_000_000


def canonical(url):
    p = public_url(url.strip())
    if p.hostname in YOUTUBE_HOSTS:
        key = (
            p.path.strip("/").split("/")[-1]
            if p.hostname == "youtu.be" or p.path.startswith(("/shorts/", "/embed/"))
            else parse_qs(p.query).get("v", [""])[0]
        )
        if not re.fullmatch("[A-Za-z0-9_-]{11}", key):
            raise ValueError("Choose a single YouTube video.")
        return "https://www.youtube.com/watch?v=" + key
    host = p.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if p.port and p.port != (443 if p.scheme == "https" else 80):
        host += f":{p.port}"
    return urlunsplit((p.scheme, host, p.path or "/", p.query, ""))


def origin(url, start=0, end=None):
    return hashlib.sha256(
        json.dumps([url, float(start or 0), float(end) if end is not None else None]).encode()
    ).hexdigest()


def clean(title):
    return re.sub(r"[\\/<>\x00-\x1f]", " ", title).strip()[:180] or "Untitled"


def clock(value):
    parts = value.replace(",", ".").split(":")
    if len(parts) not in (2, 3) or not re.fullmatch(
        r"(?:\d+:)?\d{1,2}:[0-5]\d(?:\.\d+)?", value.replace(",", ".")
    ):
        raise ValueError("Invalid caption timestamp.")
    return sum(float(x) * 60**i for i, x in enumerate(reversed(parts)))


def parse_transcript(data, suffix):
    if len(data) > TEXT_LIMIT or b"\0" in data:
        raise ValueError("Use UTF-8 text under 2 MB.")
    text = data.decode("utf-8-sig").replace("\r", "").strip()
    segments = []
    if suffix == ".txt":
        for line in text.splitlines():
            words = line.split()
            for i in range(0, len(words), 100):
                segments.append(dict(start=None, end=None, text=" ".join(words[i : i + 100])))
    elif suffix in TEXT:
        for block in re.split(r"\n[ \t]*\n", text):
            lines = block.splitlines()
            if not lines or lines[0].startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
                continue
            if "-->" not in lines[0]:
                lines = lines[1:]
            if not lines or "-->" not in lines[0]:
                raise ValueError("Missing caption timing.")
            a, b = lines[0].split("-->", 1)
            start, end = clock(a.strip()), clock(b.strip().split()[0])
            if not start < end or (segments and start < segments[-1]["start"]):
                raise ValueError("Invalid cue order.")
            content = html.unescape(re.sub("<[^>]+>", "", " ".join(lines[1:]))).strip()
            if content:
                segments.append(dict(start=start, end=end, text=content))
    if not segments or len(segments) > 15000:
        raise ValueError("Expected 1–15,000 transcript entries.")
    return segments


def podcast(data, url):
    if b"<!" + b"DOCTYPE" in data.upper() or b"\0" in data:
        raise ValueError("Unsupported feed.")
    root = ElementTree.fromstring(data)
    rows = []
    durations = []
    for item in root.findall(".//item")[:100]:
        enclosure = item.find("enclosure")
        if enclosure is not None and enclosure.get("url"):
            rows.append(
                (clean(item.findtext("title") or "Episode"), urljoin(url, enclosure.get("url")))
            )
            duration = (item.findtext("{*}duration") or "").strip()
            try:
                seconds = clock(duration) if ":" in duration else int(duration)
            except ValueError:
                seconds = None
            durations.append(seconds if seconds and seconds > 0 else None)
    if not rows:
        raise ValueError("No RSS episodes with media found.")
    cover = root.findtext("channel/image/url") or next(
        (image.get("href") for image in root.findall("channel/{*}image") if image.get("href")), None
    )
    return dict(
        title=clean(root.findtext("channel/title") or "Podcast"),
        kind="Podcast",
        creator=clean(root.findtext("channel/{*}author"))
        if root.findtext("channel/{*}author")
        else None,
        thumbnail=urljoin(url, cover) if cover else None,
        episodes=rows,
        durations=durations,
    )


def episodes(data, url):
    return podcast(data, url)["episodes"]


def preview(url):
    p = public_url(url)
    if p.hostname in YOUTUBE_HOSTS:
        info = youtube_info(url)
        captions = {
            lang: track["url"]
            for lang, tracks in info.get("subtitles", {}).items()
            for track in tracks
            if track.get("ext") == "vtt"
        }
        return dict(
            title=clean(info["title"]),
            kind="YouTube",
            creator=info.get("uploader"),
            duration=info.get("duration"),
            captions=captions,
            thumbnail=info.get("thumbnail"),
        )
    suffix = Path(p.path).suffix.lower()
    title = clean(unquote(p.path.split("/")[-1]) or p.hostname)
    mime = ""
    if suffix not in MEDIA | TEXT:
        if suffix in {".rss", ".xml"}:
            mime = "xml"
        else:
            headers, _ = fetch(url, 0, method="HEAD")
            mime = headers.get("Content-Type", "").lower()
        if "xml" in mime or "rss" in mime:
            return podcast(fetch(url, TEXT_LIMIT)[1], url)
        if not mime.startswith(("audio/", "video/")):
            raise ValueError("Unsupported link.")
    return dict(title=title, kind=suffix[1:].upper() if suffix in TEXT else "Direct media")


def import_one(engine, upload, url, start, end, generated, caption, progress, metadata=None):
    store = engine.store
    start = float(start or 0)
    progress(0.01, desc="Fetching metadata")
    key = None
    if url:
        url = canonical(url)
        key = origin(url, start, end)
        existing = store.lookup(key)
        if existing and store.get(existing)["active_index"]:
            return existing, "Already in library"
        meta = metadata or preview(url)
        if meta.get("episodes"):
            raise ValueError("Preview the feed and choose an episode.")
        suffix = Path(public_url(url).path).suffix.lower()
    else:
        source_key(upload, "")
        suffix = Path(upload).suffix.lower()
        if suffix not in MEDIA | TEXT:
            raise ValueError("Unsupported file type.")
        meta = {"title": clean(Path(upload).name), "kind": suffix[1:].upper()}
    progress(0.02, desc="Downloading media" if url else "Reading file")
    segments = None
    if suffix in TEXT:
        if start or end is not None:
            raise ValueError("Excerpts require audio or video.")
        if not url and Path(upload).stat().st_size > TEXT_LIMIT:
            raise ValueError("Use UTF-8 text under 2 MB.")
        data = fetch(url, TEXT_LIMIT)[1] if url else Path(upload).read_bytes()
        segments = parse_transcript(data, suffix)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "text"
            path.write_text(json.dumps(segments))
            rid, reused = store.ingest(
                dict(
                    directory=tmp,
                    wav=str(path),
                    text_only=True,
                    title=meta["title"],
                    kind=meta["kind"],
                    duration=max(s["end"] or 0 for s in segments),
                )
            )
    else:
        if caption and caption != "Whisper":
            track = meta.get("captions", {}).get(caption)
            if not track:
                raise ValueError("No such caption track.")
            segments = parse_transcript(fetch(track, TEXT_LIMIT, youtube=True)[1], ".vtt")
        prepared = prepare_source(upload, url, progress, start, end)
        prepared.update(
            title=meta["title"], creator=meta.get("creator"), kind=meta["kind"], offset=start
        )
        rid, reused = store.ingest(prepared)
        if segments:
            duration = prepared["duration"]
            segments = [
                dict(s, start=max(0, s["start"] - start), end=min(duration, s["end"] - start))
                for s in segments
                if s["end"] > start and s["start"] < start + duration
            ]
            if not segments:
                raise ValueError("No captions for that interval.")
    if not store.get(rid)["active_index"]:
        if segments:
            with LOCK:
                progress(0.55, desc="Segmenting transcript")
                args = engine.build_index(rid, segments, generated, progress)
                progress(0.93, desc="Building search index")
                store.save_index(rid, segments, *args[:3])
        else:
            engine.process(rid, generated, progress)
    if key:
        with store.connect() as db:
            db.execute("INSERT OR REPLACE INTO origins VALUES(?,?)", (key, rid))
    return rid, "Already in library" if reused else "Ready"
