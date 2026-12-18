"""Bounded, sequential Gradio imports. Preview objects stay in session state."""

import io
import logging
import tempfile
import traceback
from html import escape
from pathlib import Path
from types import SimpleNamespace

import gradio as gr
from PIL import Image

from .demo import CATALOG, CHIME_SECONDS, make_sample
from .events import record
from .importer import MEDIA, TEXT, canonical, clock, import_one, origin, preview
from .media import YoutubeUnavailable
from .recommendations import cached, schedule
from .remote import fetch
from .workspace import duration_label


def bound(value, default=None):
    value = str(value or "").strip()
    if not value:
        return default
    return clock(value) if ":" in value else float(value)


def preview_row(store, url, meta, start, end, episode=None):
    title, duration = meta["title"], meta.get("duration")
    if meta.get("episodes") and episode is None:
        status = "Select an episode"
    else:
        if episode is not None:
            title, link = meta["episodes"][int(episode)]
            duration = meta["durations"][int(episode)]
            url = canonical(link)
        status = "Saved" if store.lookup(origin(url, bound(start, 0), bound(end))) else "New"
    return [
        title,
        meta["kind"],
        meta.get("creator"),
        duration,
        status,
        ", ".join(meta.get("captions", {})) or "Unknown",
    ]


def preview_html(rows):
    blocks = []
    for row in rows:
        title, kind, creator, seconds, status, captions = [
            escape(str(v)) if v is not None else "" for v in row
        ]
        meta = " · ".join(
            x
            for x in (kind, creator, duration_label(float(seconds)) if seconds else "", status)
            if x
        )
        cap = (
            f"<small>Captions · {captions}</small>"
            if captions and (captions != "Unknown" or kind == "YouTube")
            else ""
        )
        blocks.append(f'<div class="preview-card"><h3>{title}</h3><p>{meta}</p>{cap}</div>')
    return "".join(blocks)


def preview_cover(url, *, single):
    # Standard podcast covers can be 3000px square. Keep batch requests smaller.
    limit = 8_000_000 if single else 2_000_000
    with Image.open(io.BytesIO(fetch(url, limit)[1])) as image:
        if image.width * image.height > 9_000_000:
            raise ValueError("Cover too large")
        image.thumbnail((360, 240))
        thumb = image.convert("RGB")
    cover = io.BytesIO()
    thumb.save(cover, format="JPEG", quality=84)
    return thumb, cover.getvalue()


def preview_links(engine, links, start, end):
    rows = []
    episodes = []
    captions = ["Whisper"]
    state = {}
    thumbnail = None
    lines = [line.strip() for line in links.splitlines() if line.strip()]
    if not 1 <= len(lines) <= 10:
        raise gr.Error("Enter 1–10 links.")
    for number, raw in enumerate(lines, 1):
        try:
            url = canonical(raw)
            meta = preview(url)
            state[url] = meta
            if len(lines) == 1:
                episodes = [
                    (title, str(i)) for i, (title, _) in enumerate(meta.get("episodes", []))
                ]
                captions += list(meta.get("captions", {}))
            rows.append(preview_row(engine.store, url, meta, start, end))
            if meta.get("thumbnail") and thumbnail is None:
                try:
                    thumbnail, meta["cover"] = preview_cover(
                        meta["thumbnail"], single=len(lines) == 1
                    )
                except Exception:
                    pass
        except YoutubeUnavailable as exc:
            rows.append([f"Link {number} unavailable", str(exc), None, None, None, None])
        except Exception:
            rows.append(
                [f"Link {number} unavailable", "Check URL or upload a file", None, None, None, None]
            )
    return (
        preview_html(rows),
        state,
        gr.update(choices=episodes, value=None, visible=bool(episodes)),
        gr.update(choices=captions, value="Whisper", visible=len(captions) > 1),
        gr.update(value=thumbnail, visible=thumbnail is not None),
    )


def demo_questions(name):
    items = "".join(f"<li>{escape(question)}</li>" for question, _ in CATALOG[name]["examples"])
    return f'<div class="demo-questions"><h3>Try searching for</h3><ul>{items}</ul></div>'


def demo_label(name):
    category, title = name.split(" · ", 1)
    medium = duration_label(CHIME_SECONDS) if CATALOG[name].get("sound") else "Transcript"
    return f"{title}\n{category} · {medium}"


def source_panel(engine, identity):
    with gr.Column(elem_id="import-panel"):
        with gr.Row():
            gr.Markdown("## Add source")
            close = gr.Button("Close", elem_id="close-preview", scale=0, min_width=36)
        kind = gr.Radio(
            ["Paste URL", "Upload file", "Import transcript", "Try a demo"],
            value="Paste URL",
            label="Source",
            show_label=False,
            elem_id="import-kind",
        )
        with gr.Column() as link_box:
            links = gr.Textbox(
                label="Public links · up to 10, one per line",
                elem_id="link-entry",
                lines=1,
                placeholder="YouTube, direct media, transcript or podcast RSS",
            )
            inspect_button = gr.Button("Preview links")
            with gr.Row():
                thumbnail = gr.Image(
                    visible=False,
                    interactive=False,
                    show_label=False,
                    show_download_button=False,
                    show_fullscreen_button=False,
                    height=110,
                    min_width=140,
                    scale=1,
                )
                details = gr.HTML(elem_id="preview-details")
            episode = gr.Dropdown(label="Episode", visible=False)
            captions = gr.Dropdown(
                choices=["Whisper"], value="Whisper", visible=False, label="Transcription"
            )
            metadata = gr.State({})
        upload = gr.File(
            elem_id="media-upload", label="Audio or video", file_types=sorted(MEDIA), visible=False
        )
        transcript = gr.File(label="UTF-8 transcript", file_types=sorted(TEXT), visible=False)
        with gr.Column(visible=False, elem_id="demos") as demo_panel:
            first = next(iter(CATALOG))
            demo = gr.Radio(
                [(demo_label(name), name) for name in CATALOG],
                value=first,
                label="Choose a demo",
                show_label=False,
                container=False,
                elem_id="demo-cards",
            )
            guide = gr.HTML(demo_questions(first))
            demo.change(demo_questions, demo, guide, queue=False)
            gr.HTML("<small>Original Find the Moment samples · CC0 1.0</small>")
        with gr.Accordion("Optional excerpt and chapter settings", open=False) as extra:
            with gr.Row():
                start = gr.Textbox(label="Start · seconds or mm:ss", placeholder="0:00")
                end = gr.Textbox(label="End · blank for full length", placeholder="mm:ss")
            generated = gr.Checkbox(label="Generate chapter titles and summaries (slower)")
        sections = [link_box, upload, transcript, demo_panel, extra]

        def section_visibility(k):
            return [
                *[
                    gr.update(visible=k == v)
                    for v in ("Paste URL", "Upload file", "Import transcript", "Try a demo")
                ],
                gr.update(visible=k in ("Paste URL", "Upload file")),
            ]

        kind.input(section_visibility, kind, sections, queue=False)
        with gr.Row(elem_id="import-actions"):
            submit = gr.Button(
                "Import and explore",
                variant="primary",
                elem_id="import-submit",
                scale=0,
                min_width=176,
            )
            cancel = gr.Button("Cancel remaining", visible=False)
        report = gr.Textbox(label="Import status", interactive=False, visible=False)
        imported = gr.State([])

        def episode_details(state, selection, start, end):
            if len(state) != 1:
                return gr.skip()
            url, meta = next(iter(state.items()))
            try:
                return preview_html([preview_row(engine.store, url, meta, start, end, selection)])
            except Exception:
                raise gr.Error("Check the selected episode and excerpt times.") from None

        gr.on(
            [episode.input, start.blur, end.blur],
            episode_details,
            [metadata, episode, start, end],
            details,
            trigger_mode="always_last",
            show_progress="hidden",
        )
        links.input(
            lambda: (
                "",
                {},
                gr.update(value=None, visible=False),
                gr.update(value="Whisper", visible=False),
                gr.update(value=None, visible=False),
            ),
            outputs=[details, metadata, episode, captions, thumbnail],
            queue=False,
        )
        inspect_button.click(
            lambda *args: preview_links(engine, *args),
            [links, start, end],
            [details, metadata, episode, captions, thumbnail],
            concurrency_limit=2,
        )

    def batch(
        kind,
        links,
        upload,
        transcript,
        demo,
        start,
        end,
        generated,
        meta,
        episode,
        captions,
        identity,
        progress=gr.Progress(),
    ):
        jobs = [v.strip() for v in links.splitlines() if v.strip()] if kind == "Paste URL" else [""]
        if not 1 <= len(jobs) <= 10:
            raise gr.Error("Enter 1–10 links.")
        reports = []
        completed = []
        for n, link in enumerate(jobs, 1):
            record(engine.store, "source_import_started", identity)
            yield (
                gr.update(value="\n".join(reports + [f"{n}. Preparing source…"]), visible=True),
                [],
                gr.update(visible=len(jobs) > 1),
            )
            try:
                with tempfile.TemporaryDirectory() as folder:
                    path = None
                    info = None
                    cover = None
                    if kind == "Try a demo":
                        path = make_sample(folder, demo)
                    elif kind != "Paste URL":
                        path = upload if kind == "Upload file" else transcript
                        if not path:
                            raise ValueError("Choose a file.")
                    else:
                        info = meta.get(canonical(link))
                        cover = info.get("cover") if info else None
                        if info and info.get("episodes"):
                            if episode is None or len(jobs) != 1:
                                raise ValueError("Choose a podcast episode.")
                            title, link = info["episodes"][int(episode)]
                            info = dict(
                                title=title,
                                kind="Podcast",
                                creator=info.get("creator") or info["title"],
                            )
                    if kind in ("Try a demo", "Import transcript"):
                        start = end = None
                    rid, status = import_one(
                        engine,
                        path,
                        link,
                        bound(start, 0),
                        bound(end),
                        generated,
                        captions if link and info and len(jobs) == 1 else "Whisper",
                        progress,
                        info,
                    )
                    if cover:
                        try:
                            (Path(engine.store.get(rid)["directory"]) / "cover.jpg").write_bytes(
                                cover
                            )
                        except OSError:
                            logging.warning("Artwork could not be saved")
                    completed.append(rid)
                    record(engine.store, "source_import_completed", identity, recording_id=rid)
                    if status == "Ready" or not cached(engine.store, rid):
                        status += " · " + schedule(engine, rid)
                    reports.append(f"{n}. {engine.store.get(rid)['title']} · {status}")
            except Exception as exc:
                frame = traceback.extract_tb(exc.__traceback__)[-1]
                logging.warning(
                    "Import failed in %s line %d (%s)", frame.name, frame.lineno, type(exc).__name__
                )
                record(engine.store, "source_import_failed", identity)
                reason = "Check the public link, episode, file or interval and retry."
                if type(exc) in {ValueError, YoutubeUnavailable} and Path(frame.filename).name in {
                    "media.py",
                    "remote.py",
                    "importer.py",
                    "import_ui.py",
                }:
                    reason = str(exc)
                reports.append(f"{n}. Failed ({type(exc).__name__}). {reason}")
            yield (
                gr.update(value="\n".join(reports), visible=True),
                completed if n == len(jobs) else [],
                gr.update(visible=n < len(jobs)),
            )

    job = gr.on(
        [submit.click],
        batch,
        [
            kind,
            links,
            upload,
            transcript,
            demo,
            start,
            end,
            generated,
            metadata,
            episode,
            captions,
            identity,
        ],
        [report, imported, cancel],
        concurrency_limit=1,
        concurrency_id="imports",
    )
    cancel.click(
        lambda: ("Canceled remaining items. An active step may finish.", gr.update(visible=False)),
        outputs=[report, cancel],
        cancels=[job],
        queue=False,
    )

    def open_source(source="Paste URL", text=""):
        return (
            gr.update(visible=True),
            source,
            text,
            "",
            {},
            gr.update(choices=[], value=None, visible=False),
            gr.update(choices=["Whisper"], value="Whisper", visible=False),
            gr.update(value=None, visible=False),
            gr.update(value="", visible=False),
            "",
            "",
            *section_visibility(source),
        )

    return SimpleNamespace(
        job=job,
        generated=generated,
        imported=imported,
        close=close,
        open=open_source,
        fields=[
            kind,
            links,
            details,
            metadata,
            episode,
            captions,
            thumbnail,
            report,
            start,
            end,
            *sections,
        ],
        preview=[details, metadata, episode, captions, thumbnail],
        links=links,
    )
