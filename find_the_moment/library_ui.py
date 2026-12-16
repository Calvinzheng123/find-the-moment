"""Card browser. Keep selection and filters in the current Gradio session."""

from collections import Counter
from html import escape

import gradio as gr

from .engine import LOCK
from .feature_flags import suggestions_enabled
from .recommendations import cached, schedule
from .workspace import remember, source_info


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
        rows.sort(key=lambda r: -(r["duration"] or 0))
    return rows


def source_cards(
    engine, active, scope, tabs, playback, view, browse, refresh, status_box, tools, recent
):
    store = engine.store
    with gr.Row(elem_id="filters"):
        query = gr.Textbox(label="Find sources", placeholder="Title or creator")
        kind = gr.Dropdown(["All"], value="All", label="Type")
        status = gr.Dropdown(["All", "Ready", "Not indexed"], value="All", label="Status")
        order = gr.Dropdown(["Recent", "Title", "Duration"], value="Recent", label="Sort by")

    layout = gr.Radio(
        ["Grid", "List"], value="Grid", show_label=False, container=False, elem_id="library-layout"
    )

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

    def select_sources(ids):
        if not ids:
            raise gr.Error("Choose at least one source.")
        return ids, gr.Tabs(selected="search")

    gr.Button("Search selected sources").click(select_sources, multi, [scope, tabs]).success(
        None, js="()=>window.ftmFocus()"
    )

    @gr.render(
        concurrency_limit=1,
        concurrency_id="workspace-render",
        inputs=[query, kind, status, order, active, recent, layout],
        show_progress="hidden",
    )
    def cards(term, source_type, ready, sort, current, seen, style):
        counts = Counter(b["recording_id"] for b in store.bookmarks())
        rows = filtered(store.list(), term, source_type, ready, sort)
        if not rows:
            gr.Markdown("No sources found. Add a recording or adjust your filters.")
        show_questions = suggestions_enabled()
        with gr.Row(elem_classes="library-" + style.lower()):
            for row in rows:
                rid = row["id"]
                with gr.Column(elem_classes="source-card", key=rid + style, min_width=0):
                    gr.HTML(source_info(row, seen.get(rid), counts[rid]))
                    gr.Button("Search this source", size="sm").click(
                        lambda previous, key=rid: (
                            [key],
                            gr.Tabs(selected="search"),
                            remember(previous, key),
                        ),
                        recent,
                        [scope, tabs, recent],
                    ).success(None, js="()=>window.ftmFocus()")
                    with gr.Accordion("More actions", open=False):

                        def inspect(key, transcript):
                            return key, *view(key), gr.update(open=True), gr.update(open=transcript)

                        gr.Button("View transcript", size="sm").click(
                            lambda key=rid: inspect(key, True),
                            outputs=[active, *browse, tools, playback],
                            scroll_to_output=True,
                        )
                        gr.Button("View chapters", size="sm").click(
                            lambda key=rid: inspect(key, False),
                            outputs=[active, *browse, tools, playback],
                            scroll_to_output=True,
                        )
                        export_btn = gr.Button("Export transcript", size="sm")
                        export = gr.File(label="Transcript", visible=False, interactive=False)
                        export_btn.click(
                            lambda key=rid: gr.update(value=view(key)[3], visible=True),
                            outputs=export,
                        )
                        if show_questions:
                            for q in cached(store, rid).get("questions", []):
                                gr.HTML(escape(q["question"]))
                            gr.Button("Regenerate suggestions").click(
                                lambda key=rid: schedule(engine, key), outputs=status_box
                            )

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
