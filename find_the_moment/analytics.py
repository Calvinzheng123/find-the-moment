"""Descriptive single-library analytics. Do not infer experiment effects."""

from collections import Counter
from datetime import date
from html import escape

import numpy as np

from .profiling import STAGES
from .recommendations import cached, normalize
from .workspace import display_title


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
    for field in ["latency_ms", "retrieval_ms", "reranking_ms", *(k + "_ms" for k in STAGES)]:
        times = [r[field] for r in completed.values() if r.get(field) is not None]
        diagnostics.append([field, len(times), percentile(times, 50), percentile(times, 95)])
    for label in ("warm", "cold"):
        times = [
            r["latency_ms"]
            for r in completed.values()
            if r.get("temperature") == label and "latency_ms" in r
        ]
        diagnostics.append(
            [label + " callback", len(times), percentile(times, 50), percentile(times, 95)]
        )
    return [[k, v] for k, v in metrics.items()], diagnostics


def recommendation_counts(store):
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
    return {
        "Question coverage": (covered, len(rows)),
        "Evidence + retrieval acceptance": (valid, generated),
        "Near-duplicate rate": (duplicates, valid),
        "Intra-list cosine distance": (sum(diversity), len(diversity)),
        "Chapter coverage": (visited, chapters),
    }


def recommendation_stats(store):
    return [[key, ratio(n, d)] for key, (n, d) in recommendation_counts(store).items()]


def pct(n, d):
    return f"{100 * n / d:.1f}%" if d else "—"


def duration(ms):
    if ms is None:
        return "—"
    if ms >= 1000:
        return f"{ms / 1000:.2f} s"
    return f"{ms:.2f} ms" if ms >= 0.01 else "<0.01 ms"


def dashboard(store):
    from .events import read

    rows = read(store)
    completed = {r["search_id"]: r for r in rows if r["event_name"] == "search_completed"}

    def ids(event, key="search_id"):
        return {r[key] for r in rows if r["event_name"] == event and r.get(key)}

    n = len(completed)
    played = ids("clip_played") & completed.keys()
    saved = ids("clip_bookmarked") & completed.keys()
    selected = ids("result_selected") & completed.keys()
    shown = ids("suggestions_displayed", "impression_id")
    clicks = shown & ids("suggestion_clicked", "impression_id")
    times = [r["latency_ms"] for r in completed.values() if r.get("latency_ms") is not None]

    def bar(label, value, fraction, detail):
        width = min(100, max(0, 100 * fraction))
        return f'<div class="stat-row"><span>{escape(label)}</span><b>{value}</b><small>{detail}</small><div><i style="width:{width:.2f}%"></i></div></div>'

    def rate(label, a, b):
        return bar(label, pct(a, b), a / b if b else 0, f"{a} / {b}" if b else "Insufficient data")

    cards = [
        ("Completed searches", n, "Unique searches"),
        ("Playback conversion", pct(len(played), n), f"{len(played)} / {n} searches"),
        ("Bookmark rate", pct(len(saved), n), f"{len(saved)} / {n} searches"),
        ("Suggestion CTR", pct(len(clicks), len(shown)), f"{len(clicks)} / {len(shown)} lists"),
        ("Median search latency", duration(percentile(times, 50)), f"{len(times)} timed searches"),
    ]
    tiles = "".join(
        f"<article><small>{name}</small><strong>{value}</strong><small>{detail}</small></article>"
        for name, value, detail in cards
    )
    engagement = "".join(
        rate(k, len(v), n)
        for k, v in [("Selected", selected), ("Played", played), ("Bookmarked", saved)]
    )
    quality = ""
    for key, (a, b) in recommendation_counts(store).items():
        if key == "Intra-list cosine distance":
            quality += bar(
                key,
                f"{a / b:.3f}" if b else "—",
                a / b / 2 if b else 0,
                f"{b} list{'s' if b != 1 else ''}" if b else "Insufficient data",
            )
        else:
            quality += rate(key, a, b)
    breakdown = ""
    for phase in ("warm", "cold"):
        group = [r for r in completed.values() if r.get("temperature") == phase]
        durations = [r["latency_ms"] for r in group if r.get("latency_ms") is not None]
        breakdown += f"<p>{phase.title()} · n={len(durations)} · Median {duration(percentile(durations, 50))} · P95 {duration(percentile(durations, 95))}</p>"
        measurements = []
        for field, title in STAGES.items():
            samples = [r[field + "_ms"] for r in group if field + "_ms" in r]
            if samples:
                measurements.append((title, float(np.median(samples)), len(samples)))
        scale = max([v for _, v, _ in measurements] + [0.001])
        for title, v, count in measurements:
            breakdown += bar(title, duration(v), v / scale, f"n={count}")
    methods = ""
    for name in sorted(
        {r.get("effective_ranking_method") or "Unknown" for r in completed.values()}
    ):
        group = {
            k
            for k, r in completed.items()
            if (r.get("effective_ranking_method") or "Unknown") == name
        }
        latencies = [completed[k]["latency_ms"] for k in group if "latency_ms" in completed[k]]
        methods += rate(name, len(group & played), len(group))
        methods += (
            f"<small>Median {duration(percentile(latencies, 50))} · {len(latencies)} timed</small>"
        )

    def panel(title, body, note):
        return (
            f"<article><h3>{title}</h3><p>{note}</p>{body or '<p>Insufficient data</p>'}</article>"
        )

    legacy = sum("temperature" not in row for row in completed.values())
    return (
        f'<div class="insight-cards">{tiles}</div>'
        "<p>Local activity only. Small or manually assigned samples cannot establish a ranking advantage. A dash means insufficient data.</p>"
        '<div class="insight-grid">'
        + panel(
            "Search engagement",
            engagement,
            "Unique searches with each action. Actions may overlap.",
        )
        + panel(
            "Recommendation quality",
            quality,
            "Coverage uses indexed recordings. Acceptance uses all candidates. Duplicates use accepted candidates before deduplication. Distance averages lists with at least two questions.",
        )
        + panel(
            "Search latency",
            breakdown,
            f"Stage medians scaled within each group. {legacy} older searches lack stage profiles and omit follow-ups from total latency.",
        )
        + panel(
            "Playback by ranking method",
            methods,
            "Share of completed searches with playback, grouped by effective ranking. Descriptive only.",
        )
        + "</div>"
    )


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
                ["All", *((display_title(r["title"]), r["id"]) for r in store.list())],
                value="All",
                label="Recording in scope",
            )
            start = gr.Textbox(label="From UTC · YYYY-MM-DD")
            end = gr.Textbox(label="Through UTC · YYYY-MM-DD")
        active.change(
            lambda: gr.update(
                choices=["All", *((display_title(r["title"]), r["id"]) for r in store.list())],
                value="All",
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
