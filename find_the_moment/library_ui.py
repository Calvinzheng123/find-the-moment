"""Card browser. Keep selection and filters in the current Gradio session."""

from collections import Counter
from datetime import datetime
from html import escape

import gradio as gr

from .engine import LOCK
from .feature_flags import suggestions_enabled
from .recommendations import cached, schedule


def filtered(rows, query, kind, status, order):
    rows = [
        r
        for r in rows
        if (query or "").casefold() in (r["title"] + " " + (r["creator"] or "")).casefold()
        and (kind == "All" or kind == (r["kind"] or "Media"))
        and (status == "All" or bool(r["active_index"]) == (status == "Ready"))
    ]
    if order == "Title":
        rows.sort(key=lambda r: r["title"].casefold())
    if order == "Duration":
        rows.sort(key=lambda r: -r["duration"])
    return rows


def source_cards(engine, active, scope, tabs, playback, view, browse, refresh, status_box):
    store = engine.store
    with gr.Row():
        query = gr.Textbox(label="Find sources", placeholder="Title or creator")
        kind = gr.Dropdown(["All"], value="All", label="Type")
        status = gr.Dropdown(["All", "Ready", "Not indexed"], value="All", label="Status")
        order = gr.Dropdown(["Recent", "Title", "Duration"], value="Recent", label="Sort by")

    def types():
        return gr.update(
            choices=["All", *sorted({r["kind"] or "Media" for r in store.list()})], value="All"
        )

    active.change(types, outputs=kind)
    multi = gr.Dropdown(choices=[], multiselect=True, label="Choose several sources")
    active.change(
        lambda: gr.update(choices=[(r["title"], r["id"]) for r in store.list()], value=[]),
        outputs=multi,
    )
    gr.Button("Search selected sources").click(
        lambda ids: (ids, gr.Tabs(selected="search")), multi, [scope, tabs]
    )

    @gr.render(inputs=[query, kind, status, order, active])
    def cards(term, source_type, ready, sort, current):
        counts = Counter(b["recording_id"] for b in store.bookmarks())
        rows = filtered(store.list(), term, source_type, ready, sort)
        if not rows:
            gr.Markdown("No sources found. Add a recording or adjust your filters.")
        show_questions = suggestions_enabled()
        for row in rows:
            rid = row["id"]
            duration = f"{row['duration'] / 60:.1f} min" if row["duration"] else "Untimed"
            date = datetime.fromtimestamp(row["created"]).date()
            with gr.Column(elem_classes="source-card", key=rid):
                gr.HTML(
                    f"<small>{'◉' if row['media'] else '¶'} {escape(row['kind'] or 'Media')} · {date} · {duration}</small><h3>{escape(row['title'])}</h3>{escape(row['creator'] or '')} · {'Ready' if row['active_index'] else 'Not indexed'} · {counts[rid]} bookmarks"
                )
                with gr.Row():
                    gr.Button("Search this source", size="sm").click(
                        lambda key=rid: ([key], gr.Tabs(selected="search")), outputs=[scope, tabs]
                    )
                    gr.Button("View transcript", size="sm").click(
                        lambda key=rid: (
                            key,
                            *view(key),
                            gr.Tabs(selected="search"),
                            gr.update(open=True),
                        ),
                        outputs=[active, *browse, tabs, playback],
                    )
                    gr.Button("View chapters", size="sm").click(
                        lambda key=rid: (key, *view(key)),
                        outputs=[active, *browse],
                        scroll_to_output=True,
                    )
                with gr.Accordion("Suggested questions", open=False, visible=show_questions):
                    for q in cached(store, rid).get("questions", []):
                        gr.HTML(escape(q["question"]))
                    gr.Button("Regenerate suggestions").click(
                        lambda key=rid: schedule(engine, key), outputs=status_box
                    )
                with gr.Accordion("Manage source", open=False):
                    name = gr.Textbox(label="Source title", value=row["title"])

                    def rename(value, key=rid):
                        store.rename(key, value)
                        return refresh()

                    outputs = [active, scope, *browse]
                    gr.Button("Rename").click(rename, name, outputs)
                    confirm = gr.Checkbox(
                        label="Permanently remove this source, its files, labels and bookmarks"
                    )

                    def remove(yes, key=rid):
                        if not yes:
                            raise gr.Error("Confirm removal first.")
                        with LOCK:
                            store.remove(key)
                        return refresh()

                    gr.Button("Remove source", variant="stop").click(remove, confirm, outputs)
