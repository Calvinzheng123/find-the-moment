"""Bounded, sequential Gradio imports. Preview objects stay in session state."""

import io
import logging
import tempfile
import traceback
from pathlib import Path

import gradio as gr
from PIL import Image

from .demo import CATALOG, make_sample, sample_guide
from .events import record
from .importer import MEDIA, TEXT, canonical, clock, import_one, origin, preview
from .media import YoutubeUnavailable
from .recommendations import cached, schedule
from .remote import fetch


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
                    image = Image.open(io.BytesIO(fetch(meta["thumbnail"], 2_000_000)[1]))
                    if image.width * image.height <= 8_000_000:
                        image.thumbnail((300, 180))
                        thumbnail = image.convert("RGB")
                except Exception:
                    pass
        except YoutubeUnavailable as exc:
            rows.append([f"Link {number} unavailable", str(exc), None, None, None, None])
        except Exception:
            rows.append(
                [f"Link {number} unavailable", "Check URL or upload a file", None, None, None, None]
            )
    return (
        rows,
        state,
        gr.update(choices=episodes, value=None, visible=bool(episodes)),
        gr.update(choices=captions, value="Whisper", visible=len(captions) > 1),
        gr.update(value=thumbnail, visible=thumbnail is not None),
    )


def source_panel(engine, identity):
    with gr.Accordion("Add source", open=True):
        kind = gr.Radio(
            ["Paste URL", "Upload file", "Import transcript", "Try a demo"],
            value="Paste URL",
            label="Source",
        )
        with gr.Column() as link_box:
            links = gr.Textbox(
                label="Public links · up to 10, one per line",
                placeholder="YouTube, direct media, transcript or podcast RSS",
            )
            inspect_button = gr.Button("Preview links")
            details = gr.Dataframe(
                headers=["Title", "Type", "Creator", "Seconds", "Library", "Captions"],
                interactive=False,
                wrap=True,
            )
            thumbnail = gr.Image(visible=False, interactive=False, label="Preview")
            episode = gr.Dropdown(label="Episode", visible=False)
            captions = gr.Dropdown(
                choices=["Whisper"], value="Whisper", visible=False, label="Transcription"
            )
            metadata = gr.State({})
        upload = gr.File(label="Audio or video", file_types=sorted(MEDIA), visible=False)
        transcript = gr.File(label="UTF-8 transcript", file_types=sorted(TEXT), visible=False)
        with gr.Column(visible=False) as demo_panel:
            demo = gr.Dropdown(list(CATALOG), value=next(iter(CATALOG)), label="Original sample")
            guide = gr.Textbox(
                value=sample_guide(next(iter(CATALOG))),
                interactive=False,
                label="Examples and supporting excerpt · choose Sounds for chimes",
            )
            demo.change(sample_guide, demo, guide)
        kind.change(
            lambda k: [
                gr.update(visible=k == v)
                for v in ["Paste URL", "Upload file", "Import transcript", "Try a demo"]
            ],
            kind,
            [link_box, upload, transcript, demo_panel],
            queue=False,
        )
        with gr.Accordion("Optional excerpt and chapter settings", open=False):
            with gr.Row():
                start = gr.Textbox(label="Start · seconds or mm:ss", placeholder="0:00")
                end = gr.Textbox(label="End · blank for full length", placeholder="mm:ss")
            generated = gr.Checkbox(label="Generate chapter titles and summaries (slower)")
        with gr.Row():
            submit = gr.Button("Import sources", variant="primary")
            retry = gr.Button("Retry import")
            cancel = gr.Button("Cancel remaining")
        report = gr.Textbox(label="Import status", interactive=False)

        def episode_details(state, selection, start, end):
            if selection is None or len(state) != 1:
                return gr.skip()
            url, meta = next(iter(state.items()))
            try:
                return [preview_row(engine.store, url, meta, start, end, selection)]
            except Exception:
                raise gr.Error("Check the selected episode and excerpt times.") from None

        episode.input(episode_details, [metadata, episode, start, end], details)
        links.input(
            lambda: (
                [],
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
        for n, link in enumerate(jobs, 1):
            record(engine.store, "source_import_started", identity)
            yield "\n".join(reports + [f"{n}. Preparing source…"])
            try:
                with tempfile.TemporaryDirectory() as folder:
                    path = None
                    info = None
                    if kind == "Try a demo":
                        path = make_sample(folder, demo)
                    elif kind != "Paste URL":
                        path = upload if kind == "Upload file" else transcript
                        if not path:
                            raise ValueError("Choose a file.")
                    else:
                        info = meta.get(canonical(link))
                        if info and info.get("episodes"):
                            if episode is None or len(jobs) != 1:
                                raise ValueError("Choose a podcast episode.")
                            title, link = info["episodes"][int(episode)]
                            info = dict(
                                title=title,
                                kind="Podcast",
                                creator=info.get("creator") or info["title"],
                            )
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
            yield "\n".join(reports)

    job = gr.on(
        [submit.click, retry.click],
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
        report,
        concurrency_limit=1,
        concurrency_id="imports",
    )
    cancel.click(
        lambda: "Canceled remaining items. An active step may finish.",
        outputs=report,
        cancels=[job],
        queue=False,
    )
    return job, generated
