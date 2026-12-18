"""Gradio interface and callbacks."""

import html
import json
import logging
import os
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import gradio as gr
import numpy as np
import soundfile as sf

from . import analytics, events, feature_flags, relevance, result_ui, workspace
from .core import (
    LABELS,
    PASSAGE_SECONDS,
    SEARCH_METHODS,
    SHORT_PASSAGE_SECONDS,
    evidence_score,
    passes_cutoff,
)
from .demo import DEMO_TITLE, example_queries
from .engine import Engine
from .evaluation import run_saved_evaluation, validate_cases
from .import_ui import preview_links, source_panel
from .library_ui import source_cards
from .media import cached_clip
from .profiling import current, measure, profiled
from .question_ui import buttons, suggestions, updates
from .recommendations import followups_by_hit, schedule
from .ui_assets import CSS, JS, timeline_html, transcript_html

ENGINE = Engine()


def require_recording(recording_id):
    if not recording_id:
        raise ValueError("Select a saved recording first.")
    return recording_id


def friendly(exc):
    logging.warning("Operation failed (%s)", type(exc).__name__)
    message = str(exc)
    if "No space left" in message:
        message = "Storage is full. Use a larger persistent disk or a shorter recording."
    if "expired" in message.lower():
        message = "Session expired. Refresh and select the recording from the saved library."
    return gr.Error(message[:700])


def choices():
    recordings = ENGINE.store.list()
    titles = [workspace.display_title(r["title"]) for r in recordings]
    return [
        (title if titles.count(title) == 1 else f"{title} · {r['id'][:8]}", r["id"])
        for r, title in zip(recordings, titles)
    ]


def timestamp(seconds):
    if seconds is None:
        return "Text"
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}:{seconds:02d}"


def seed_known_labels():
    preset = Path(__file__).parent / "data" / "mit_lecture01.json"
    if not preset.is_file():
        return
    for recording in ENGINE.store.list():
        if (
            "mit6_7960f24_lec01" in recording["title"].lower()
            and abs(recording["duration"] - 3651) <= 3
            and not ENGINE.store.labels_initialized(recording["id"])
        ):
            cases = json.loads(preset.read_text())
            for c in cases:
                c["recording_id"] = recording["id"]
            ENGINE.store.save_cases(recording["id"], cases)


def blank_view():
    return (
        [],
        gr.update(choices=[], value=None),
        [],
        None,
        None,
        None,
        "",
        "",
        "No recording selected.",
    )


def output_file(path):
    """Expose only a requested library artifact when the library is outside the project."""
    if not path:
        return None
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(ENGINE.store.root):
        raise ValueError("Unexpected library file.")
    if resolved.is_relative_to(Path.cwd()):
        return path
    return gr.processing_utils.save_file_to_cache(resolved, gr.utils.get_upload_folder())


def saved_moments(rid):
    return [b for b in ENGINE.store.bookmarks() if b["recording_id"] == rid]


def view(recording_id):
    if not recording_id:
        return blank_view()
    try:
        index = ENGINE.store.load_index(recording_id)
        recording = ENGINE.store.get(recording_id)
        if index is None:
            return (
                [],
                gr.update(choices=[], value=None),
                [],
                None,
                None,
                output_file(recording["wav"]),
                "",
                "",
                "Index unavailable. Retry import or use Reprocess recording for media.",
            )
        chapters = index["chapters"]
        segments = index["segments"]
        rows = [
            [
                c["id"] + 1,
                round(c["start"], 2),
                round(c["end"], 2),
                c["title"],
                c["section_type"],
                c["summary"],
                c.get("metadata_source", ""),
            ]
            for c in chapters
        ]
        options = [(f"{c['id'] + 1}. {c['title']}", str(c["id"])) for c in chapters]
        timings = recording["timings"]
        stats = (
            f"{recording['title']} · {recording['duration'] / 60:.1f} minutes · "
            f"{len(segments)} transcript segments · {len(chapters)} sections. "
            f"Processing: {timings.get('processing_seconds', 0):.1f}s; "
            f"transcription: {timings.get('transcription_seconds', 0):.1f}s; indexing: {timings.get('indexing_seconds', 0):.1f}s."
        )
        return (
            rows,
            gr.update(choices=options, value=None),
            [[s["start"], s["end"], s["text"]] for s in segments],
            output_file(index["transcript_path"]),
            output_file(index["chapter_path"]),
            output_file(recording["wav"]),
            transcript_html(segments, playable=recording["media"]),
            timeline_html(chapters, recording["duration"], bookmarks=saved_moments(recording_id))
            if recording["media"]
            else "",
            stats if recording["media"] else "Transcript only · Playback unavailable",
        )
    except Exception as exc:
        raise friendly(exc) from exc


def refresh():
    seed_known_labels()
    options = choices()
    ids = [v for _, v in options]
    return (
        gr.update(choices=options, value=ids[0] if ids else None),
        gr.update(choices=options, value=ids),
        *view(ids[0] if ids else None),
    )


def import_media(upload, url, generated, progress=gr.Progress()):
    try:
        rid, message = ENGINE.import_recording(upload, url or "", generated, progress)
        seed_known_labels()
        options = choices()
        return (
            gr.update(choices=options, value=rid),
            gr.update(choices=options, value=[v for _, v in options]),
            *view(rid),
            message,
        )
    except Exception as exc:
        raise friendly(exc) from exc


def process_selected(rid, generated, progress=gr.Progress()):
    try:
        message = ENGINE.process(require_recording(rid), generated, progress)
        schedule(ENGINE, rid)
        return *view(rid), message
    except Exception as exc:
        raise friendly(exc) from exc


def correct(rid, rows, generated, progress=gr.Progress()):
    try:
        if hasattr(rows, "values"):
            rows = rows.values.tolist()
        message = ENGINE.correct_transcript(require_recording(rid), rows, generated, progress)
        schedule(ENGINE, rid)
        return *view(rid), message
    except Exception as exc:
        raise friendly(exc) from exc


def chapter_fields(rid, cid):
    if not rid or cid is None:
        return "", "Discussion", 0, 0
    c = ENGINE.store.load_index(rid)["chapters"][int(cid)]
    return c["title"], c["section_type"], c["start"], c["end"]


def chapter_edit(rid, cid, title, label, start, end):
    try:
        if cid is None:
            raise ValueError("Choose a chapter first.")
        ENGINE.edit(require_recording(rid), int(cid), title, label, start, end)
        schedule(ENGINE, rid)
        return *view(rid), "Chapter changes saved."
    except Exception as exc:
        raise friendly(exc) from exc


def chapter_split(rid, cid, point):
    try:
        if cid is None:
            raise ValueError("Choose a chapter first.")
        ENGINE.split(require_recording(rid), int(cid), point)
        schedule(ENGINE, rid)
        return *view(rid), "Chapter split at the nearest transcript boundary."
    except Exception as exc:
        raise friendly(exc) from exc


def chapter_merge(rid, cid):
    try:
        if cid is None:
            raise ValueError("Choose a chapter first.")
        ENGINE.merge(require_recording(rid), int(cid))
        schedule(ENGINE, rid)
        return *view(rid), "Chapter merged with the following chapter."
    except Exception as exc:
        raise friendly(exc) from exc


def audio_clip(recording_id, start, end):
    trace = current.get()
    index = trace.indexes.get(recording_id) if trace else None
    recording = index["recording"] if index else ENGINE.store.get(recording_id)
    with sf.SoundFile(recording["wav"]) as audio:
        a, b = round(start * 16000), round(end * 16000)
        audio.seek(a)
        samples = audio.read(b - a, dtype="float32")
    return (16000, (np.clip(samples, -1, 1) * 32767).astype(np.int16))


class InvalidCutoff(ValueError):
    pass


def optional_cutoff(value):
    # Gradio Number can submit 0 for a blank field. Zero is a meaningful score.
    if value is None or not str(value).strip():
        return None
    try:
        cutoff = float(value)
        if np.isfinite(cutoff):
            return cutoff
    except (TypeError, ValueError):
        pass
    raise InvalidCutoff("Use a finite number or leave the cutoff blank.")


@profiled
def search(
    query,
    scope,
    mode,
    method,
    seconds,
    count,
    strategy,
    padding,
    passage_seconds=PASSAGE_SECONDS,
    cutoff=None,
    context=None,
    history=None,
    query_source="manual",
    clicked=None,
    strong_only=False,
    calibration=None,
    progress=gr.Progress(),
):
    try:
        context = dict(
            context or events.session(),
            search_id=str(uuid.uuid4()),
            requested_ranking_method=method,
            query_source=query_source,
        )
        started = time.perf_counter()
        context.update(
            scope=scope or [], recording_id=scope[0] if scope and len(scope) == 1 else None
        )
        if clicked:
            context.update(
                impression_id=clicked.get("impression_id"),
                suggestion_id=clicked.get("suggestion_id"),
            )
            events.record(
                ENGINE.store,
                "suggestion_clicked" if query_source == "suggested" else "related_question_clicked",
                context,
                recording_id=clicked["recording_id"],
            )
        events.record(ENGINE.store, "search_started", context)
        source = "manual"
        if method == feature_flags.AUTO:
            # The engine validates method even when only sound is requested.
            if mode == "Sounds":
                method = feature_flags.DEFAULT_METHOD
            else:
                ranking = feature_flags.resolve_search_method(feature_flags.user_id())
                method, source = ranking.method, ranking.source
                if source == "Confidence":
                    context["confidence_variant"] = ranking.enabled
        context.update(
            resolution_source=source,
            effective_ranking_method=method if mode != "Sounds" else "Sound",
        )
        timing = {}
        hits, elapsed, warnings = ENGINE.search(
            query,
            scope or [],
            mode,
            method,
            int(seconds),
            int(count),
            strategy,
            int(padding),
            progress,
            passage_seconds=passage_seconds,
            timing=timing,
            cutoff=optional_cutoff(cutoff) if mode == "Spoken content" else None,
        )
        for hit in hits:
            hit["title"] = workspace.display_title(hit["title"])
        rows = [
            [
                i + 1,
                p["title"],
                p["mode"],
                p.get("section_type", ""),
                round(p["start"], 2) if p["start"] is not None else None,
                round(p["end"], 2) if p["end"] is not None else None,
                round(p["play_start"], 2) if p["play_start"] is not None else None,
                round(p["play_end"], 2) if p["play_end"] is not None else None,
                round(p["similarity"], 4),
                round(p["keyword_score"], 4),
                round(p["rerank_score"], 3) if "rerank_score" in p else None,
                p["text"],
            ]
            for i, p in enumerate(hits)
        ]
        options = [
            (f"{i + 1}. {p['title']} · {timestamp(p['start'])}", str(i)) for i, p in enumerate(hits)
        ]
        message = " ".join(warnings)
        if hits:
            message = f"{len(hits)} results in {elapsed:.2f}s. {message}"
        elif "No confident match." not in warnings:
            message = f"No matches found. {message}"
        if mode != "Sounds":
            if "Reranker unavailable; returned hybrid retrieval results." in warnings:
                method, source = "Hybrid", "reranker unavailable"
            message = f"{message.rstrip()} Speech ranking: {method} ({source})."
        for stage, seconds_taken in timing.items():
            message += f" {stage} {seconds_taken:.3f}s."
        context.update(
            effective_ranking_method=method if mode != "Sounds" else "Sound",
            resolution_source=source,
        )
        rejected = False
        note = ""
        trace = current.get()
        if strong_only and mode == "Spoken content" and optional_cutoff(cutoff) is None:
            value = relevance.threshold(calibration, trace.indexes, passage_seconds, method)
            if value is None:
                note = " · No matching calibration. Showing baseline results."
            else:
                rejected = not passes_cutoff(
                    evidence_score(hits[0] if hits else None, method), value
                )
                context["strong_match"] = not rejected
        for rank, p in enumerate(hits, 1):
            uid = str(uuid.uuid4())
            p["result_id"] = uid
            p["context"] = dict(
                context, result_id=uid, result_rank=rank, recording_id=p["recording_id"]
            )
            index = current.get().indexes.get(p["recording_id"])
            recording = index["recording"] if index else ENGINE.store.get(p["recording_id"])
            p["playable"] = bool(recording["media"])
            p["interval"] = (
                f"Match {timestamp(p['start'])}–{timestamp(p['end'])}"
                if p["start"] is not None
                else "Untimed text"
            )
            p["interval"] += (
                f" · Clip {timestamp(p['play_start'])}–{timestamp(p['play_end'])}"
                if p["playable"]
                else " · Playback unavailable"
            )
            p["excerpt"] = result_ui.highlight(workspace.excerpt(p["text"]), query)
        nearest = hits if rejected else []
        if rejected:
            hits, rows, options = [], [], []
            message += " Below the calibrated cutoff."
        selected = "0" if hits else None
        with measure("clip"):
            previews = open_result(selected, hits)
    except Exception as exc:
        events.record(ENGINE.store, "search_failed", context)
        if isinstance(exc, InvalidCutoff):
            raise gr.Error(str(exc)) from None
        raise gr.Error("Search failed. Check your source, input and model availability.") from exc
    history = history or []
    try:
        with measure("followups"):
            followups = (
                followups_by_hit(ENGINE, query, hits, history)
                if hits and mode != "Sounds" and feature_flags.suggestions_enabled()
                else []
            )
    except Exception:
        followups = []
    total = time.perf_counter() - started
    message += (
        " " + ("Cold" if "model_init" in trace.times else "Warm") + f" · Callback {total:.3f}s."
    )
    if trace.times:
        message += " " + " · ".join(f"{k} {v * 1000:.1f} ms" for k, v in trace.times.items())
    events.record(
        ENGINE.store,
        "search_completed",
        context,
        result_count=len(hits),
        latency_ms=1000 * total,
        **current.get().fields(),
        **{stage.lower() + "_ms": v * 1000 for stage, v in timing.items()},
    )
    return (
        hits,
        rows,
        gr.update(choices=options, value=selected),
        message,
        *previews,
        gr.update(visible=bool(hits)),
        f"**{len(hits)} {'moment' if len(hits) == 1 else 'moments'} found** · {total:.2f} seconds{note}"
        if hits
        else "**No strong match found** · Try a broader question or review the closest passages."
        if rejected
        else (
            "No confident match. Try a broader query or adjust the cutoff in Developer mode."
            if "No confident match." in warnings
            else "No matches. Try a broader phrase, search all recordings or adjust your filters."
        ),
        [*history, query][-25:],
        followups,
        gr.update(visible=bool(followups)),
        *updates(followups, 3),
        nearest,
        gr.update(visible=bool(nearest)),
        gr.update(
            visible=bool(
                rejected
                and any(
                    i["recording"].get("kind") in ("Podcast", "YouTube", "Direct media")
                    or i["recording"].get("offset")
                    for i in trace.indexes.values()
                )
            )
        ),
    )


def clip_preview(video=None, audio=None, description=""):
    return (
        gr.update(value=video, visible=video is not None),
        gr.update(value=audio, visible=audio is not None),
        description,
    )


def open_result(result_id, hits):
    return (
        *prepare_result(result_id, hits),
        hits[int(result_id)]["context"] if hits and result_id is not None else None,
    )


def prepare_result(result_id, hits):
    if result_id is None or not hits:
        return *clip_preview(), "", None, "", "", None, 0, 0
    try:
        p = hits[int(result_id)]
        trace = current.get()
        index = (
            trace.indexes.get(p["recording_id"]) if trace else None
        ) or ENGINE.store.load_index(p["recording_id"])
        recording = index["recording"]
        start, end = p["play_start"], p["play_end"]
        description = (
            f'<article class="moment-card" data-result="{p["result_id"]}" data-playable="{int(p["playable"])}">'
            f"<h3>{html.escape(p['title'])}</h3>"
            f"<div>{html.escape(p.get('interval', ''))}</div>"
            "</article>"
        )
        if not recording["media"]:
            return (
                *clip_preview(description=description),
                "",
                None,
                transcript_html(index["segments"], p, playable=False),
                "",
                None,
                None,
                None,
            )
        if p.get("video_id"):
            url = "https://www.youtube.com/watch?" + urlencode(
                {"v": p["video_id"], "t": int(p["start"] + p.get("offset", 0))}
            )
            description += f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">Open original video at match</a>'
        path = None
        if recording["video"]:
            try:
                path = cached_clip(recording, start, end, gr.utils.get_upload_folder())
            except (OSError, subprocess.SubprocessError, ValueError):
                logging.warning("Could not render video for %s", p["recording_id"], exc_info=True)
                description += "<p>Video processing failed. The audio clip is available below.</p>"
        audio = audio_clip(p["recording_id"], start, end) if path is None else None
        same = [r for r in hits if r["recording_id"] == p["recording_id"]]
        offset = f'<span id="playback-offset" data-offset="{start}"></span>'
        return (
            *clip_preview(path, audio, description),
            offset,
            output_file(recording["wav"]),
            transcript_html(index["segments"], p),
            timeline_html(
                index["chapters"], recording["duration"], same, saved_moments(p["recording_id"]), p
            ),
            p["recording_id"],
            start,
            end,
        )
    except Exception as exc:
        raise friendly(exc) from exc


def play_section(rid, cid):
    try:
        if cid is None:
            raise ValueError("Choose a chapter first.")
        index = ENGINE.store.load_index(require_recording(rid))
        if not index["recording"]["media"]:
            raise ValueError("Transcript only. Playback unavailable.")
        c = index["chapters"][int(cid)]
        return (
            *clip_preview(
                audio=audio_clip(rid, c["start"], c["end"]),
                description=f"<h3>{html.escape(c['title'])}</h3><p>{html.escape(c['summary'])}</p>",
            ),
            f'<span id="playback-offset" data-offset="{c["start"]}"></span>',
            output_file(index["recording"]["wav"]),
            transcript_html(index["segments"]),
            timeline_html(
                index["chapters"],
                index["recording"]["duration"],
                bookmarks=saved_moments(index["recording"]["id"]),
            ),
            rid,
            c["start"],
            c["end"],
        )
    except Exception as exc:
        raise friendly(exc) from exc


def bookmarks_view():
    marks = ENGINE.store.bookmarks()
    return (
        [[workspace.display_title(m["title"]), m["start"], m["end"], m["note"]] for m in marks],
        gr.update(
            choices=[
                (
                    f"{workspace.display_title(m['title'])} · {m['start']:.1f}s · {m['note'][:40]}",
                    m["id"],
                )
                for m in marks
            ],
            value=None,
        ),
        output_file(ENGINE.store.export_bookmarks()),
    )


def save_bookmark(rid, start, end, note, selected=None):
    try:
        ENGINE.store.bookmark(require_recording(rid), float(start), float(end), note or "")
        if selected and selected["recording_id"] == rid:
            events.record(ENGINE.store, "clip_bookmarked", selected)
        return *bookmarks_view(), "Bookmark saved."
    except Exception as exc:
        raise friendly(exc) from exc


def delete_bookmark(mark_id):
    if not mark_id:
        raise gr.Error("Choose a bookmark to delete.")
    ENGINE.store.delete_bookmark(mark_id)
    return *bookmarks_view(), "Bookmark deleted."


def play_bookmark(mark_id):
    try:
        m = next((m for m in ENGINE.store.bookmarks() if m["id"] == mark_id), None)
        if not m:
            raise ValueError("Choose a saved bookmark.")
        index = ENGINE.store.load_index(m["recording_id"])
        return (
            *clip_preview(
                audio=audio_clip(m["recording_id"], m["start"], m["end"]),
                description=f"<h3>{html.escape(workspace.display_title(m['title']))}</h3><p>{html.escape(m['note'])}</p>",
            ),
            f'<span id="playback-offset" data-offset="{m["start"]}"></span>',
            output_file(index["recording"]["wav"]),
            transcript_html(index["segments"]),
            timeline_html(
                index["chapters"],
                index["recording"]["duration"],
                bookmarks=saved_moments(index["recording"]["id"]),
            ),
            m["recording_id"],
            m["start"],
            m["end"],
        )
    except Exception as exc:
        raise friendly(exc) from exc


def evaluation_template():
    data = []
    for recording in ENGINE.store.list():
        data.append(
            {
                "recording_id": recording["id"],
                "query": "REPLACE with your actual question",
                "present": True,
                "expected_start": 0,
                "expected_end": min(10, recording["duration"]),
            }
        )
    path = ENGINE.store.root / "evaluation_template.json"
    path.write_text(json.dumps(data, indent=2))
    return output_file(str(path))


def backup_library():
    from .engine import LOCK

    try:
        with LOCK:
            return ENGINE.store.backup()
    except Exception as exc:
        raise friendly(exc) from exc


def restore_library(file):
    from .engine import LOCK

    try:
        if not file:
            raise ValueError("Upload a library backup ZIP first.")
        with LOCK:
            ENGINE.store.restore(file)
        return *refresh(), "Library restored. Saved recordings and indexes are available again."
    except Exception as exc:
        raise friendly(exc) from exc


def labels_view(rid):
    require_recording(rid)
    return [
        [
            c["query"],
            c["present"],
            c.get("expected_start"),
            c.get("expected_end"),
            c["source"],
            c["reviewed"],
        ]
        for c in ENGINE.store.cases([rid])
    ]


def as_bool(value):
    if isinstance(value, bool):
        return value
    if value in (1, "true", "True", "yes", "Yes"):
        return True
    if value in (0, None, "", "false", "False", "no", "No"):
        return False
    raise ValueError("Present and Reviewed must be true or false.")


def save_labels(rid, rows):
    try:
        require_recording(rid)
        if hasattr(rows, "values"):
            rows = rows.values.tolist()
        cases = []
        for row in rows:
            if not row or not str(row[0] or "").strip():
                continue
            query, present, start, end, source, reviewed = row
            present = as_bool(present)
            case = dict(
                recording_id=rid,
                query=str(query).strip(),
                present=present,
                source=str(source or "manual"),
                reviewed=as_bool(reviewed),
            )
            if present:
                case.update(expected_start=float(start), expected_end=float(end))
            cases.append(case)
        ENGINE.store.save_cases(rid, cases)
        return (
            labels_view(rid),
            f"Saved {len(cases)} answer labels. Future evaluations reuse them; changed labels invalidate cached reports.",
        )
    except Exception as exc:
        raise friendly(exc) from exc


def import_labels(file, rid):
    try:
        if not file:
            raise ValueError("Choose a label JSON file to import once.")
        cases = json.loads(Path(file).read_text())
        validate_cases(cases, ENGINE.store)
        for recording_id in set(c["recording_id"] for c in cases):
            ENGINE.store.save_cases(
                recording_id, [c for c in cases if c["recording_id"] == recording_id]
            )
        return (
            labels_view(rid) if rid else [],
            f"Imported {len(cases)} labels into the saved library. You do not need to upload this file again.",
        )
    except Exception as exc:
        raise friendly(exc) from exc


def evaluate(scope, methods, force=False, progress=gr.Progress()):
    try:
        summaries, csv_path, json_path, cached = run_saved_evaluation(
            ENGINE, scope or [], methods, progress, bool(force)
        )
        rows = [
            [
                s["method"],
                s["positive_queries"],
                s["absent_queries"],
                s["candidate_hit20"],
                s["hit1"],
                s["hit3"],
                s["mrr3"],
                s["recall5"],
                s["hit5"],
                s["mrr5"],
                s["ndcg5"],
                s["mean_search_seconds"],
                s["p95_search_seconds"],
                s["mean_context_coverage"],
                s["mean_first_clip_seconds"],
                s["median_search_seconds"],
                s["absent_queries_returning_candidates"],
            ]
            for s in summaries
        ]
        unreviewed = sum(not c.get("reviewed", False) for c in ENGINE.store.cases(scope or []))
        message = (
            "Loaded cached evaluation report."
            if cached
            else "Evaluated using saved answer labels and cached recording indexes."
        )
        if unreviewed:
            message += f" {unreviewed} labels have not been marked reviewed; spot-check caption alignment before relying on metrics."
        return rows, output_file(csv_path), output_file(json_path), message
    except Exception as exc:
        raise friendly(exc) from exc


def automatic_evaluation(enabled, scope, methods, progress=gr.Progress()):
    if not enabled:
        return gr.skip(), gr.skip(), gr.skip(), gr.skip()
    if not scope or not ENGINE.store.cases(scope):
        return (
            gr.skip(),
            gr.skip(),
            gr.skip(),
            "Index updated. Automatic evaluation skipped because no saved labels exist for the selected recordings.",
        )
    return evaluate(scope, methods, False, progress)


def build_demo():
    recordings = ENGINE.store.list()
    demo_id = next(
        (r["id"] for r in recordings if r["title"] == DEMO_TITLE and r["active_index"]), None
    )
    with gr.Blocks(
        title="Find the Moment", theme=workspace.theme(), css=CSS, js=JS, delete_cache=(3600, 86400)
    ) as demo:
        hits = gr.State([])
        identity = gr.State(events.session)
        selected_context = gr.State(None)
        bookmark_recording = gr.State(None)
        recent = gr.State({})
        history = gr.State([])
        related_state = gr.State([])
        status = gr.Markdown(elem_id="notice")
        with gr.Row(elem_id="shell"):
            add_source, nav, filter_sources, all_sources, listing, rail_library = workspace.sidebar(
                bool(recordings)
            )
            with gr.Column(elem_id="canvas", min_width=0):
                with gr.Row(elem_id="topbar"):
                    gr.Button(
                        "Toggle sidebar", elem_id="rail-toggle", size="sm", scale=0, min_width=36
                    )
                    drop = gr.Button("Upload recording", elem_id="drop-shortcut")
                    location = gr.HTML(elem_id="location")
                    gr.Button("Theme", elem_id="theme-toggle", scale=0, min_width=74, size="sm")
                with gr.Tabs(selected="search", elem_id="pages") as tabs:
                    with gr.Tab("Home", id="search", elem_id="page-search"):
                        with gr.Row(elem_id="workbench"):
                            with gr.Column(elem_id="main-search", min_width=0):
                                gr.HTML(
                                    '<div class="intro"><h1>What would you like to find?</h1><p>Search anything you&#39;ve watched or listened to.</p></div>',
                                    padding=False,
                                )
                                with gr.Row(elem_id="query-box", equal_height=True):
                                    query = gr.Textbox(
                                        label="Search your recordings",
                                        placeholder="Search your recordings or paste a link...",
                                        show_label=False,
                                        container=False,
                                        scale=5,
                                        min_width=0,
                                        max_lines=1,
                                        elem_id="moment-query",
                                    )
                                    search_button = gr.Button(
                                        "Search",
                                        variant="primary",
                                        scale=0,
                                        min_width=104,
                                        elem_id="find-button",
                                    )
                                with gr.Row(
                                    elem_id="scope-controls", visible=bool(recordings)
                                ) as scope_controls:
                                    mode = gr.Radio(
                                        ["Spoken content", "Sounds", "Both"],
                                        value="Spoken content",
                                        label="Search mode",
                                        show_label=False,
                                        container=False,
                                        elem_id="search-mode",
                                        min_width=215,
                                    )
                                    with gr.Accordion(
                                        "Sources", open=False, elem_id="scope-options"
                                    ):
                                        scope = gr.Dropdown(
                                            choices=choices(),
                                            multiselect=True,
                                            label="Search within",
                                            elem_id="scope",
                                        )
                                with gr.Row(visible=not recordings, elem_id="welcome") as welcome:
                                    paste = gr.Button(
                                        "Paste a link", elem_id="paste-shortcut", min_width=0
                                    )
                                    upload_shortcut = gr.Button(
                                        "Upload a file", elem_id="upload-shortcut", min_width=0
                                    )
                                    try_demo = gr.Button(
                                        "Try a demo", elem_id="demo-shortcut", min_width=0
                                    )
                                match_status = gr.Markdown(elem_id="found")
                                rejected_hits = gr.State([])
                                nearest_button = gr.Button(
                                    "View nearest matches", visible=False, elem_id="show-nearest"
                                )
                                extend_button = gr.Button("Import a longer excerpt", visible=False)
                                result_choice = gr.Dropdown(
                                    choices=[], label="Current moment", visible=False
                                )
                                ranked_cards = gr.Column(elem_id="ranked-cards")
                                with gr.Column(visible=False, elem_id="related") as related_panel:
                                    gr.Markdown("### Explore related questions")
                                    related_buttons = buttons(3, "related")
                                with gr.Column(elem_id="discovery") as discovery:
                                    gallery = gr.Column(elem_id="gallery")
                                    suggestion_buttons, suggestion_state, refresh_suggestions = (
                                        suggestions(ENGINE, scope, identity)
                                    )
                                    examples = []
                                    if demo_id:
                                        with gr.Column(elem_id="example-panel") as example_panel:
                                            gr.Markdown("### Try a question  ·  MIT 6.7960")
                                            with gr.Row():
                                                for name, question in example_queries():
                                                    examples.append(
                                                        (
                                                            gr.Button(
                                                                name, elem_classes="example-button"
                                                            ),
                                                            question,
                                                        )
                                                    )
                                            gr.Markdown(
                                                "[MIT OpenCourseWare · Lecture 1](https://ocw.mit.edu/courses/6-7960-deep-learning-fall-2024/resources/mit6_7960f24_lec01_mp4/) · First 5:10 · [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)"
                                            )

                                    topics = gr.Column(elem_id="topics")
                                dev_info = gr.Column(visible=False, elem_id="dev-info")
                            with gr.Column(
                                visible=False, elem_id="player", min_width=0
                            ) as playback:
                                with gr.Row(elem_id="player-nav"):
                                    gr.Markdown("### Now exploring")
                                    back = gr.Button(
                                        "Previous",
                                        elem_id="previous-moment",
                                        size="sm",
                                        scale=0,
                                        min_width=54,
                                    )
                                    forward = gr.Button(
                                        "Next",
                                        elem_id="next-moment",
                                        size="sm",
                                        scale=0,
                                        min_width=48,
                                    )
                                    collapse = gr.Button(
                                        "Hide",
                                        size="sm",
                                        elem_id="hide-player",
                                        scale=0,
                                        min_width=42,
                                    )
                                card = gr.HTML(elem_id="clip-info", padding=False)
                                clip_video = gr.Video(
                                    label="Moment",
                                    show_label=False,
                                    elem_id="clip-video",
                                    visible=False,
                                )
                                clip = gr.Audio(
                                    label="Moment",
                                    show_label=False,
                                    elem_id="clip-player",
                                    visible=False,
                                )
                                offset = gr.HTML(elem_id="offset-data", padding=False)
                                gr.HTML(
                                    '<input id="clip-seek" type="range" aria-label="Seek audio" min="0" max="1" step="0.05" value="0"><div class="transport"><button type="button" id="play-pause" aria-label="Play or pause">Play</button><button type="button" data-jump="-10" title="Back ten seconds">−10s</button><output id="elapsed">0:00</output><button type="button" data-jump="10" title="Forward ten seconds">+10s</button><select aria-label="Playback speed" id="rate" title="Playback speed"><option value="0.5">0.5×</option><option value="0.75">0.75×</option><option selected value="1">1×</option><option value="1.25">1.25×</option><option value="1.5">1.5×</option><option value="1.75">1.75×</option><option value="2">2×</option></select> <input type="range" aria-label="Volume" title="Volume" id="volume" min="0" max="1" step="0.05" value="1"></div>',
                                    padding=False,
                                )
                                timeline = gr.HTML(elem_id="timeline", padding=False)
                                full_audio = gr.Audio(
                                    label="Full recording",
                                    elem_id="recording-player",
                                    type="filepath",
                                    show_label=False,
                                )
                                with gr.Accordion(
                                    "Bookmark moment", open=False, elem_id="save-moment"
                                ):
                                    with gr.Row():
                                        bookmark_start = gr.Number(label="Start (s)", min_width=100)
                                        bookmark_end = gr.Number(label="End (s)", min_width=100)
                                    note = gr.Textbox(label="Note")
                                    save_mark = gr.Button("Save bookmark")
                                with gr.Row(elem_id="transcript-head"):
                                    gr.Markdown("### Transcript")
                                    gr.Checkbox(
                                        label="Auto-scroll",
                                        value=True,
                                        container=False,
                                        elem_id="follow",
                                        min_width=108,
                                    )
                                synced = gr.HTML(elem_id="synced", padding=False)
                    with gr.Tab("Settings", id="settings", elem_id="page-settings"):
                        gr.Markdown("## Settings")
                        developer = gr.Checkbox(
                            label="Developer mode",
                            value=False,
                            elem_id="developer-mode",
                            info="Show ranking controls, retrieval scores, evaluations and local diagnostics.",
                        )
                        show_history = gr.Checkbox(
                            label="Show recent searches on Home",
                            value=False,
                            info="This session only. Search text stays out of event logs.",
                        )
                        gr.Button("Clear session search history", size="sm").click(
                            lambda: ([], [], gr.update(visible=False)),
                            outputs=[history, related_state, related_panel],
                        )
                        with gr.Accordion("Playback and search preferences", open=False):
                            with gr.Row():
                                seconds = gr.Slider(2, 30, 6, step=2, label="Sound window seconds")
                                count = gr.Slider(1, 10, 5, step=1, label="Results")
                                padding = gr.Slider(
                                    0, 15, 3, step=1, label="Extra playback context seconds"
                                )
                            strategy = gr.Radio(
                                [
                                    "Matched passage",
                                    "Explanation",
                                    "Setup and conclusion",
                                    "Topic section",
                                ],
                                value="Explanation",
                                label="Playback boundaries",
                            )
                        with gr.Accordion("Relevance filter · experimental", open=False):
                            gr.Markdown(
                                "Select one recording on Home. Fit cutoffs using reviewed positive and negative labels or the supplied excerpt labels. The filter applies to spoken content in this session. An explicit Developer cutoff takes priority."
                            )
                            fit_button = gr.Button("Calibrate for selected recording")
                            calibration = gr.State(None)
                            fit_status = gr.Markdown()
                            strong_only = gr.Checkbox(
                                label="Hide weak matches when calibrated", value=False
                            )
                        with gr.Accordion("Data management", open=False):
                            gr.Markdown(
                                "A backup includes saved media, transcripts, indexes, chapters, and bookmarks. Restore works only into an empty library. "
                                "Colab disks and ordinary Space disks are temporary; keep a backup or configure durable storage."
                            )
                            refresh_button = gr.Button("Refresh library")
                            backup_button = gr.Button("Create portable library backup")
                            backup_file = gr.File(
                                label="Download library backup", interactive=False
                            )
                            restore_file = gr.File(
                                label="Upload a library backup ZIP",
                                type="filepath",
                                file_types=[".zip"],
                            )
                            restore_button = gr.Button("Restore into empty library")
                        with gr.Column(visible=False) as dev_settings:
                            gr.Markdown("### Speech ranking")
                            method = gr.Dropdown(
                                [feature_flags.AUTO, *SEARCH_METHODS],
                                value=feature_flags.default_selection(),
                                label="Speech ranking",
                                min_width=290,
                            )
                            passage_seconds = gr.Radio(
                                [
                                    (f"Standard · {PASSAGE_SECONDS}s", PASSAGE_SECONDS),
                                    (f"Short · {SHORT_PASSAGE_SECONDS}s", SHORT_PASSAGE_SECONDS),
                                ],
                                value=PASSAGE_SECONDS,
                                label="Transcript passage length",
                            )
                            cutoff = gr.Textbox(
                                label="Confidence cutoff for Spoken content",
                                placeholder="Optional · show all ranked results",
                                max_lines=1,
                            )
                            gr.Markdown(
                                "Leave blank to show ranked results. Use a cutoff calibrated for the same "
                                "search settings and a comparable collection. The cutoff uses BM25 for "
                                "Keyword, cosine similarity for Semantic and Hybrid, and the reranker score "
                                "for Hybrid + reranker."
                            )

                    with dev_info:
                        with gr.Accordion("Ranking details", open=True):
                            search_status = gr.Textbox(
                                label="Ranking and timings",
                                interactive=False,
                                elem_id="search-status",
                            )
                            results = gr.Dataframe(
                                headers=[
                                    "Rank",
                                    "Recording",
                                    "Mode",
                                    "Likely type",
                                    "Match start",
                                    "Match end",
                                    "Play start",
                                    "Play end",
                                    "Cosine similarity",
                                    "BM25 score",
                                    "Reranker score",
                                    "Matched text",
                                ],
                                interactive=False,
                            )
                    with gr.Tab("Library", id="library", elem_id="page-library"):
                        gr.Markdown("## Library")
                        with gr.Column(
                            visible=not recordings, elem_id="library-empty"
                        ) as library_empty:
                            gr.HTML(
                                '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4v16M9 4v16m5-15 6 14"/></svg><h3>Your library is empty</h3><p>Add a recording to start exploring.</p>'
                            )
                            library_add = gr.Button("Add source", variant="primary")
                        browser = gr.Column(visible=bool(recordings), elem_id="library-browser")
                        with gr.Accordion(
                            "Recording tools", open=False, visible=False, elem_id="source-tools"
                        ) as tools:
                            with gr.Row():
                                active = gr.Dropdown(
                                    choices=choices(), label="Saved recording", visible=False
                                )
                                process_button = gr.Button("Reprocess recording")
                            stats = gr.Textbox(label="Source details", interactive=False)
                            chapter_table = gr.Dataframe(
                                headers=[
                                    "Section",
                                    "Start seconds",
                                    "End seconds",
                                    "Title",
                                    "Likely type",
                                    "Summary",
                                    "Metadata source",
                                ],
                                datatype=["number", "number", "number", "str", "str", "str", "str"],
                                interactive=False,
                            )
                            with gr.Accordion(
                                "Recording transcript", open=False
                            ) as transcript_panel:
                                library_audio = gr.Audio(
                                    label="Recording", elem_id="library-audio", type="filepath"
                                )
                                library_timeline = gr.HTML()
                                library_transcript = gr.HTML()
                            chapter_choice = gr.Dropdown(
                                choices=[], label="Chapter to play or edit"
                            )
                            play_chapter = gr.Button("Play selected chapter")
                            with gr.Accordion("Edit chapter titles and boundaries", open=False):
                                title = gr.Textbox(label="Title")
                                label = gr.Dropdown(
                                    LABELS, value="Discussion", label="Section type"
                                )
                                with gr.Row():
                                    start = gr.Number(label="Start seconds")
                                    end = gr.Number(label="End seconds")
                                save_chapter = gr.Button("Save chapter changes")
                                split_time = gr.Number(
                                    label="Split at seconds (snaps to transcript boundary)"
                                )
                                with gr.Row():
                                    split = gr.Button("Split chapter")
                                    merge = gr.Button("Merge with following chapter")
                            with gr.Accordion("Correct transcript and reindex", open=False):
                                gr.Markdown(
                                    "Edit text and timestamps below. Saving rebuilds chapters and resets current chapter edits; previous index versions remain on disk."
                                )
                                transcript_editor = gr.Dataframe(
                                    headers=["Start seconds", "End seconds", "Text"],
                                    datatype=["number", "number", "str"],
                                    type="array",
                                    interactive=True,
                                )
                                save_transcript = gr.Button("Save corrections and rebuild index")
                            with gr.Accordion("Download transcript and chapters", open=False):
                                transcript_file = gr.File(
                                    label="Timestamped transcript", interactive=False
                                )
                                chapters_file = gr.File(label="Chapters JSON", interactive=False)
                    with gr.Tab("Saved", id="bookmarks", elem_id="page-bookmarks"):
                        gr.Markdown("## Saved moments")
                        marks = gr.Dataframe(
                            headers=["Recording", "Start", "End", "Note"], interactive=False
                        )
                        mark_choice = gr.Dropdown(choices=[], label="Saved bookmark")
                        with gr.Row():
                            refresh_marks = gr.Button("Refresh bookmarks")
                            play_mark = gr.Button("Play bookmark")
                            delete_mark = gr.Button("Delete selected bookmark")
                        confirm_mark = gr.Checkbox(label="Confirm bookmark deletion")
                        marks_file = gr.File(label="Export bookmarks JSON", interactive=False)
                    with gr.Tab("Insights", id="evaluation", elem_id="page-evaluation"):
                        gr.Markdown("## Insights")

                        overview = gr.HTML(elem_id="insight-dashboard")
                        nav["evaluation"].click(
                            lambda: analytics.dashboard(ENGINE.store), outputs=overview
                        )
                        insight_hint = gr.Markdown(
                            "Enable Developer mode in Settings for local analytics and evaluation.",
                            elem_id="insight-hint",
                        )
                        with gr.Column(visible=False) as dev_eval:
                            analytics.panels(ENGINE.store, active)
                            with gr.Accordion("Offline retrieval evaluation", open=False):
                                gr.Markdown(
                                    "Answer labels are saved in your recording library; JSON is optional. "
                                    "For the matching full MIT Lecture 01 filename/duration, official caption-based labels are preloaded. "
                                    "Select a recording in Library, then load or edit its labels below. "
                                    "The app cannot know correct answers from its own predictions. "
                                    "Evaluation compares warm-query retrieval; it does not measure first-load or transcription time. "
                                    "Positive hits require overlap covering 25% of the shorter target/match interval. "
                                    "The benchmark runner compares passage settings and tunes confidence cutoffs on separate development recordings."
                                )
                                load_labels = gr.Button(
                                    "Load labels for selected library recording"
                                )
                                label_editor = gr.Dataframe(
                                    headers=[
                                        "Query",
                                        "Present",
                                        "Expected start seconds",
                                        "Expected end seconds",
                                        "Label source",
                                        "Reviewed",
                                    ],
                                    datatype=["str", "bool", "number", "number", "str", "bool"],
                                    type="array",
                                    interactive=True,
                                )
                                save_label_button = gr.Button("Save answer labels")
                                with gr.Accordion("Optional JSON import/export", open=False):
                                    template_button = gr.Button(
                                        "Download evaluation template for saved recordings"
                                    )
                                    template_file = gr.File(interactive=False)
                                    eval_file = gr.File(
                                        label="Import label JSON once",
                                        file_types=[".json"],
                                        type="filepath",
                                    )
                                    import_label_button = gr.Button("Save labels from JSON")
                                eval_methods = gr.CheckboxGroup(
                                    SEARCH_METHODS,
                                    value=["Keyword", "Hybrid + reranker"],
                                    label="Methods to compare",
                                )
                                force_eval = gr.Checkbox(
                                    value=False,
                                    label="Recompute even if a matching report is cached",
                                )
                                auto_eval = gr.Checkbox(
                                    value=False,
                                    label="Automatically evaluate after transcript or chapter edits (using Search-selected recordings)",
                                )
                                eval_button = gr.Button(
                                    "Run saved evaluation over search-selected recordings"
                                )
                                eval_table = gr.Dataframe(
                                    headers=[
                                        "Method",
                                        "Positive queries",
                                        "Absent queries",
                                        "Candidate Hit@20",
                                        "Hit@1",
                                        "Hit@3",
                                        "MRR@3",
                                        "Recall@5",
                                        "HitRate@5",
                                        "MRR@5",
                                        "NDCG@5",
                                        "Mean seconds",
                                        "P95 seconds",
                                        "Mean context coverage",
                                        "Mean first clip seconds",
                                        "Median search seconds",
                                        "Absent queries returning candidates",
                                    ],
                                    interactive=False,
                                )
                                eval_csv = gr.File(label="Per-query results CSV", interactive=False)
                                eval_json = gr.File(label="Summary JSON", interactive=False)
                            with gr.Accordion("Local event data", open=False):
                                gr.Markdown(
                                    "Interaction counts stay in this library. No query text or transcript is recorded in events."
                                )
                                data_file = gr.File(label="Event export", interactive=False)
                                gr.Button("Export events").click(
                                    lambda: events.export(ENGINE.store), outputs=data_file
                                )
                                confirm_clear = gr.Checkbox(
                                    label="Clear local interaction history for all sessions"
                                )
                                gr.Button("Clear events").click(
                                    lambda yes: events.clear(ENGINE.store, yes),
                                    confirm_clear,
                                    status,
                                )
            with gr.Column(visible=False, elem_id="import-overlay") as overlay:
                importer = source_panel(ENGINE, identity)
                generated = importer.generated
        browse = [
            chapter_table,
            chapter_choice,
            transcript_editor,
            transcript_file,
            chapters_file,
            library_audio,
            library_transcript,
            library_timeline,
            stats,
        ]
        with browser:
            source_cards(
                ENGINE,
                active,
                scope,
                tabs,
                transcript_panel,
                view,
                browse,
                refresh,
                status,
                tools,
                recent,
            )
        play_outputs = [
            clip_video,
            clip,
            card,
            offset,
            full_audio,
            synced,
            timeline,
            bookmark_recording,
            bookmark_start,
            bookmark_end,
        ]
        result_outputs = [*play_outputs, selected_context]
        for player in [clip_video, clip]:
            player.play(lambda ctx: events.played(ENGINE.store, ctx), selected_context, queue=False)

        def update_related(ctx, rows):
            items = next(
                (
                    row.get("followups", [])
                    for row in rows
                    if ctx and row["result_id"] == ctx["result_id"]
                ),
                [],
            )
            return items, gr.update(visible=bool(items)), *updates(items, 3)

        selected_context.change(
            update_related,
            [selected_context, hits],
            [related_state, related_panel, *related_buttons],
            show_progress="hidden",
            trigger_mode="always_last",
        )

        bookmark_recording.change(
            lambda rid, ctx: ctx if ctx and ctx["recording_id"] == rid else None,
            [bookmark_recording, selected_context],
            selected_context,
        )
        shared = {"concurrency_limit": 1, "concurrency_id": "media-work"}
        with ranked_cards:
            result_ui.cards(
                ENGINE.store,
                hits,
                open_result,
                result_outputs,
                result_choice,
                playback,
                status,
                shared,
            )

        demo.load(refresh, [], [active, scope, *browse], **shared)

        refresh_button.click(refresh, [], [active, scope, *browse], **shared).success(
            lambda: gr.update(visible=False), outputs=tools
        )
        refresh_suggestions(
            process_button.click(process_selected, [active, generated], [*browse, status], **shared)
        )
        chapter_choice.input(
            chapter_fields, [active, chapter_choice], [title, label, start, end], **shared
        )
        edit_events = [
            save_chapter.click(
                chapter_edit,
                [active, chapter_choice, title, label, start, end],
                [*browse, status],
                **shared,
            ),
            split.click(
                chapter_split, [active, chapter_choice, split_time], [*browse, status], **shared
            ),
            merge.click(chapter_merge, [active, chapter_choice], [*browse, status], **shared),
            save_transcript.click(
                correct, [active, transcript_editor, generated], [*browse, status], **shared
            ),
        ]

        def show_playback():
            return gr.Tabs(selected="search"), gr.update(visible=True), None

        play_chapter.click(play_section, [active, chapter_choice], play_outputs, **shared).success(
            show_playback, outputs=[tabs, playback, selected_context]
        ).success(None, js="()=>window.ftmPlay()")

        def calibrate(ids, seconds):
            try:
                settings, _ = relevance.fit(ENGINE, ids, seconds)
            except ValueError as exc:
                raise gr.Error(str(exc)) from None
            available = [k for k, v in settings["thresholds"].items() if v is not None]
            return (
                settings,
                f"Fit on {settings['count']} labels. Active cutoffs for {', '.join(available) or 'no methods'}. Small samples can hide useful results.",
            )

        fit_button.click(calibrate, [scope, passage_seconds], [calibration, fit_status], **shared)

        def reveal(rows):
            if not rows:
                raise gr.Error("Run a calibrated search first.")
            events.record(ENGINE.store, "nearest_revealed", rows[0]["context"])
            return (
                rows,
                gr.update(choices=[(str(j + 1), str(j)) for j in range(len(rows))], value="0"),
                *open_result("0", rows),
                gr.update(visible=True),
                "**Nearest matches** · These results fell below the cutoff.",
                gr.update(visible=False),
            )

        nearest_button.click(
            reveal,
            rejected_hits,
            [hits, result_choice, *result_outputs, playback, match_status, nearest_button],
            **shared,
        )
        search_inputs = [
            query,
            scope,
            mode,
            method,
            seconds,
            count,
            strategy,
            padding,
            passage_seconds,
            cutoff,
            identity,
            history,
        ]
        search_outputs = [
            hits,
            results,
            result_choice,
            search_status,
            *result_outputs,
            playback,
            match_status,
            history,
            related_state,
            related_panel,
            *related_buttons,
            rejected_hits,
            nearest_button,
            extend_button,
        ]

        workspace.discovery(
            ENGINE.store, listing, filter_sources, scope, tabs, recent, gallery, query
        )
        import_outputs = [overlay, *importer.fields]

        def longer(ids):
            recording = ENGINE.store.get(ids[0])
            url = (
                "https://www.youtube.com/watch?" + urlencode({"v": recording["video_id"]})
                if recording.get("video_id")
                else ""
            )
            if not url:
                gr.Info(
                    "Paste the original link and choose a longer range. Source URLs are not retained."
                )
            return importer.open("Paste URL", url)

        extend_button.click(longer, scope, import_outputs)
        for button, kind in [
            (add_source, "Paste URL"),
            (library_add, "Paste URL"),
            (paste, "Paste URL"),
            (upload_shortcut, "Upload file"),
            (drop, "Upload file"),
            (try_demo, "Try a demo"),
        ]:
            button.click(
                lambda k=kind: importer.open(k), outputs=import_outputs, show_progress="hidden"
            )

        def clear_search():
            return (
                [],
                gr.update(visible=False),
                "",
                gr.update(visible=False),
                None,
                [],
                "",
                gr.update(visible=True),
                [],
                gr.update(visible=False),
                gr.update(visible=False),
            )

        clear_outputs = [
            hits,
            playback,
            match_status,
            related_panel,
            selected_context,
            results,
            search_status,
            discovery,
            rejected_hits,
            nearest_button,
            extend_button,
        ]

        for name, button in nav.items():
            if name == "search":
                button.click(
                    lambda: (gr.Tabs(selected="search"), "", *clear_search()),
                    outputs=[tabs, query, *clear_outputs],
                    **shared,
                )
            else:
                button.click(
                    lambda key=name: gr.Tabs(selected=key), outputs=tabs, show_progress="hidden"
                )
        importer.close.click(lambda: gr.update(visible=False), outputs=overlay, queue=False)
        nav["bookmarks"].click(bookmarks_view, outputs=[marks, mark_choice, marks_file])
        developer.change(
            lambda on: [*[gr.update(visible=on) for _ in range(3)], gr.update(visible=not on)],
            developer,
            [dev_settings, dev_info, dev_eval, insight_hint],
            queue=False,
        )
        all_sources.click(
            lambda: ([v for _, v in choices()], gr.Tabs(selected="search"), ""),
            outputs=[scope, tabs, query],
            **shared,
        )

        def header(ids):
            options = dict((rid, title) for title, rid in choices())
            label = workspace.scope_label(options, ids)
            return (
                f'<div class="crumb">{html.escape(label)}</div>',
                gr.update(visible=not options),
                gr.update(visible=not options),
                *[gr.update(visible=bool(options)) for _ in range(3)],
            )

        scope.change(
            header,
            scope,
            [location, welcome, library_empty, scope_controls, rail_library, browser],
            show_progress="hidden",
        )
        if demo_id:
            scope.change(
                lambda ids: gr.update(visible=demo_id in (ids or [])), scope, example_panel
            )

        scope.change(clear_search, outputs=clear_outputs, show_progress="hidden", **shared)

        def finish(ids, seen):
            if not ids:
                return [gr.skip()] * (len(browse) + 7)
            options = choices()
            last = ids[-1]
            gr.Info("Ready to search")
            return (
                gr.update(choices=options, value=last),
                gr.update(choices=options, value=list(dict.fromkeys(ids))),
                *view(last),
                gr.Tabs(selected="search"),
                "",
                workspace.remember(seen, last),
                gr.update(visible=False),
                gr.update(visible=False),
            )

        importer.job.success(
            finish,
            [importer.imported, recent],
            [active, scope, *browse, tabs, query, recent, overlay, tools],
            **shared,
        ).success(None, js="()=>window.ftmFocus()")

        with topics:

            @gr.render(
                concurrency_limit=1,
                concurrency_id="workspace-render",
                inputs=[history, show_history],
                show_progress="hidden",
            )
            def recent_topics(values, enabled):
                if enabled and values:
                    gr.Markdown("### Recent searches")
                    for text in list(dict.fromkeys(reversed(values)))[:4]:
                        gr.Button(text, elem_classes="example-button").click(
                            lambda q=text: q, outputs=query, queue=False
                        ).success(None, js="()=>window.ftmFocus()")

        def submit(evt: gr.EventData, *values):
            args = list(values[:-4])
            text = args[0].strip()
            try:
                source, item = workspace.suggestion_click(evt.target.elem_id, *values[-2:])
            except ValueError as exc:
                raise gr.Error(str(exc)) from exc
            if item is None and workspace.is_link(text):
                updates = list(importer.open("Paste URL", text))
                updates[3:8] = preview_links(ENGINE, text, None, None)
                return dict(zip(import_outputs, updates))
            clicked = None
            if item:
                args[0] = item["question"]
                args[2] = "Spoken content"
                clicked = dict(
                    recording_id=item["recording_id"],
                    suggestion_id=item["passage_id"],
                    impression_id=item.get("impression_id"),
                )
            if not args[0].strip():
                raise gr.Error("Enter a question or paste a link.")
            if not args[1]:
                raise gr.Error("Add a source or select a recording first.")
            response = search(
                *args,
                query_source=source,
                clicked=clicked,
                strong_only=values[-4],
                calibration=values[-3],
            )
            out = dict(zip(search_outputs, response))
            out[discovery] = gr.update(visible=False)
            if item:
                out.update({query: args[0], mode: args[2]})
            return out

        triggers = [
            search_button.click,
            query.submit,
            *[b.click for b in suggestion_buttons + related_buttons],
        ]
        submission = gr.on(
            triggers,
            submit,
            [*search_inputs, strong_only, calibration, suggestion_state, related_state],
            [*search_outputs, discovery, query, mode, *import_outputs],
            trigger_mode="once",
            show_progress="minimal",
            show_progress_on=[match_status],
            **shared,
        )
        submission.then(None, js="()=>window.ftmDone()")
        for button, question in examples:
            button.click(
                lambda q=question: (
                    q,
                    [demo_id],
                    "Spoken content",
                    "Explanation",
                    15,
                    PASSAGE_SECONDS,
                    None,
                ),
                [],
                [query, scope, mode, strategy, padding, passage_seconds, cutoff],
                **shared,
            ).success(
                None, js="()=>setTimeout(()=>document.querySelector('#find-button').click(),200)"
            )
        for action, step in [(back, -1), (forward, 1)]:

            def move(rows, ctx, direction=step):
                if not rows or not ctx:
                    raise gr.Error("Search first to browse moments.")
                i, _ = result_ui.selected(rows, ctx["result_id"])
                pos = (i + direction) % len(rows)
                result = open_result(str(pos), rows)
                events.record(ENGINE.store, "result_selected", rows[pos]["context"])
                return str(pos), *result

            action.click(move, [hits, selected_context], [result_choice, *result_outputs], **shared)
        collapse.click(lambda: gr.update(visible=False), outputs=playback, queue=False)
        result_choice.input(open_result, [result_choice, hits], result_outputs, **shared)
        save_mark.click(
            save_bookmark,
            [bookmark_recording, bookmark_start, bookmark_end, note, selected_context],
            [marks, mark_choice, marks_file, status],
            **shared,
        )
        refresh_marks.click(bookmarks_view, [], [marks, mark_choice, marks_file], **shared)
        delete_mark.click(
            lambda mid, yes: (
                (*delete_bookmark(mid), False)
                if yes
                else (*[gr.skip()] * 3, "Confirm deletion first.", False)
            ),
            [mark_choice, confirm_mark],
            [marks, mark_choice, marks_file, status, confirm_mark],
            **shared,
        )
        play_mark.click(play_bookmark, [mark_choice], play_outputs, **shared).success(
            show_playback, outputs=[tabs, playback, selected_context]
        ).success(None, js="()=>window.ftmPlay()")
        template_button.click(evaluation_template, [], [template_file], **shared)
        load_labels.click(labels_view, [active], [label_editor], **shared)
        save_label_button.click(
            save_labels, [active, label_editor], [label_editor, status], **shared
        )
        import_label_button.click(
            import_labels, [eval_file, active], [label_editor, status], **shared
        )
        eval_button.click(
            evaluate,
            [scope, eval_methods, force_eval],
            [eval_table, eval_csv, eval_json, status],
            **shared,
        )
        for event in edit_events:
            refresh_suggestions(event)
            event.success(
                automatic_evaluation,
                [auto_eval, scope, eval_methods],
                [eval_table, eval_csv, eval_json, status],
                **shared,
            )
        backup_button.click(backup_library, [], [backup_file], **shared)
        restore_button.click(
            restore_library, [restore_file], [active, scope, *browse, status], **shared
        )
    return demo


def main():
    import secrets

    password = os.getenv("APP_PASSWORD")
    if os.getenv("COLAB_SHARE") == "1" and not password:
        password = secrets.token_urlsafe(12)
        print("Colab demo login username:", os.getenv("APP_USERNAME", "calvin"))
        print("Colab demo login password:", password, flush=True)
    auth = (os.getenv("APP_USERNAME", "calvin"), password) if password else None
    build_demo().queue().launch(auth=auth, share=os.getenv("COLAB_SHARE") == "1")
