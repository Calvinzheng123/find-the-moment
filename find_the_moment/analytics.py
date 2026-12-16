"""Descriptive single-library analytics. Do not infer experiment effects."""

from collections import Counter
from datetime import date

import numpy as np

from .recommendations import cached, normalize


def ratio(n, d):
    return round(n / d, 4) if d else None


def percentile(values, q):
    return round(float(np.percentile(values, q)), 2) if values else None


def summarize(rows, rid="", start="", end="", method="All", origin="All", source="All"):
    for bound in [start, end]:
        if bound:
            date.fromisoformat(bound)

    def include(row):
        day = row["timestamp_utc"][:10]
        return (
            (not start or day >= start)
            and (not end or day <= end)
            and (
                not rid
                or rid == "All"
                or rid == row.get("recording_id")
                or rid in row.get("scope", [])
            )
        )

    completed = {
        r["search_id"]: r
        for r in rows
        if r["event_name"] == "search_completed"
        and include(r)
        and all(
            expected == "All" or r.get(field) == expected
            for expected, field in [
                (method, "effective_ranking_method"),
                (origin, "query_source"),
                (source, "resolution_source"),
            ]
        )
    }
    n = len(completed)
    selections = {}
    played = set()
    bookmarked = set()
    feedback = Counter()
    displayed = {
        r["impression_id"]
        for r in rows
        if r["event_name"] == "suggestions_displayed" and include(r)
    }
    clicked = set()
    for r in rows:
        sid = r.get("search_id")
        name = r["event_name"]
        if name == "suggestion_clicked" and r.get("impression_id") in displayed:
            clicked.add(r["impression_id"])
        if sid not in completed:
            continue
        if name == "result_selected":
            selections.setdefault(sid, r["result_rank"])
        if name == "clip_played":
            played.add(sid)
        if name == "clip_bookmarked":
            bookmarked.add(sid)
        if name == "relevance_feedback":
            feedback[r["feedback_type"]] += 1
    metrics = {
        "Completed searches": n,
        "Selection rate": ratio(len(selections), n),
        "Playback conversion": ratio(len(played), n),
        "Bookmark rate": ratio(len(bookmarked), n),
        "Mean first selected rank": ratio(sum(selections.values()), len(selections)),
        "Suggestion CTR (source and date only)": ratio(len(clicked), len(displayed)),
    }
    metrics.update({f"Feedback · {k}": v for k, v in feedback.items()})
    diagnostics = []
    for field in ["latency_ms", "retrieval_ms", "reranking_ms"]:
        times = [r[field] for r in completed.values() if r.get(field) is not None]
        diagnostics.append([field, len(times), percentile(times, 50), percentile(times, 95)])
    return [[k, v] for k, v in metrics.items()], diagnostics


def recommendation_stats(store):
    rows = [r for r in store.list() if r["active_index"]]
    generated = valid = duplicates = covered = chapters = visited = 0
    diversity = []
    for row in rows:
        data = cached(store, row["id"])
        questions = data.get("questions", [])
        covered += bool(questions)
        accepted = data.get("accepted", 0)
        rejected = data.get("rejected", {})
        generated += accepted + sum(rejected.values())
        valid += accepted + rejected.get("duplicate", 0)
        duplicates += rejected.get("duplicate", 0)
        chapters += data.get("chapters", 0)
        visited += len({q["chapter"] for q in questions if q["chapter"] is not None})
        if len(questions) > 1:
            vs = normalize([q["vector"] for q in questions])
            diversity.append(float(np.mean(1 - (vs @ vs.T)[np.triu_indices(len(vs), 1)])))
    return [
        ["Question coverage", ratio(covered, len(rows))],
        ["Evidence + retrieval acceptance", ratio(valid, generated)],
        ["Near-duplicate rate", ratio(duplicates, valid)],
        ["Intra-list cosine distance", ratio(sum(diversity), len(diversity))],
        ["Chapter coverage", ratio(visited, chapters)],
    ]


def panels(store, active):
    import gradio as gr

    from .core import SEARCH_METHODS
    from .events import read

    with gr.Accordion("Recommendation evaluation", open=False):
        gr.Markdown(
            "Automatic checks only. Coverage counts indexed sources with at least one suggestion. Human feedback appears below."
        )
        quality = gr.Dataframe(headers=["Heuristic", "Value"], interactive=False)
        gr.Button("Check recommendations").click(
            lambda: recommendation_stats(store), outputs=quality
        )
    with gr.Accordion("Local interaction analytics", open=False):
        gr.Markdown(
            "Rates count unique completed searches. First rank uses searches with a selection. CTR counts displayed lists clicked at least once. Blank values have no denominator."
        )
        with gr.Row():
            recording = gr.Dropdown(
                ["All", *((r["title"], r["id"]) for r in store.list())],
                value="All",
                label="Recording in scope",
            )
            start = gr.Textbox(label="From UTC · YYYY-MM-DD")
            end = gr.Textbox(label="Through UTC · YYYY-MM-DD")
        active.change(
            lambda: gr.update(
                choices=["All", *((r["title"], r["id"]) for r in store.list())], value="All"
            ),
            outputs=recording,
        )
        with gr.Row():
            method = gr.Dropdown(
                ["All", *SEARCH_METHODS, "Sound"], value="All", label="Effective ranking"
            )
            origin = gr.Dropdown(
                ["All", "manual", "suggested", "related"], value="All", label="Query source"
            )
            source = gr.Dropdown(
                ["All", "manual", "Confidence", "fallback", "reranker unavailable"],
                value="All",
                label="Resolution",
            )
        update = gr.Button("Refresh analytics and diagnostics")
        metrics = gr.Dataframe(headers=["Metric", "Value"], interactive=False)
    with gr.Accordion("Ranking performance diagnostics", open=False):
        gr.Markdown(
            "Uses the filters above. Timings are in milliseconds. Reranking is reported only when measured."
        )
        timings = gr.Dataframe(headers=["Stage", "Samples", "Median", "P95"], interactive=False)
    update.click(
        lambda *args: summarize(read(store), *args),
        [recording, start, end, method, origin, source],
        [metrics, timings],
    )
