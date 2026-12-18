"""Card browser. Keep selection and filters in the current Gradio session."""

from collections import Counter
from html import escape

import gradio as gr

from .engine import LOCK
from .feature_flags import suggestions_enabled
from .recommendations import cached, schedule
from .workspace import display_title, remember, source_info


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

    def kinds():
        return ["All", *sorted({r["kind"] or "Media" for r in store.list()})]

    with gr.Row(elem_id="filters", equal_height=True):
        query = gr.Textbox(
            label="Find sources",
            placeholder="Title or creator",
            scale=2,
            min_width=150,
            max_lines=1,
        )
        kind = gr.Dropdown(kinds(), value="All", label="Type", min_width=110, filterable=False)
        status = gr.Dropdown(
            ["All", "Ready", "Not indexed"],
            value="All",
            label="Status",
            min_width=110,
            filterable=False,
        )
        order = gr.Dropdown(
            ["Recent", "Title", "Duration"],
            value="Recent",
            label="Sort by",
            min_width=110,
            filterable=False,
        )
        layout = gr.Radio(
            ["Grid", "List"],
            value="Grid",
            label="View",
            container=False,
            show_label=False,
            elem_id="library-layout",
            min_width=120,
            scale=0,
        )

    multi = gr.State([])
    with gr.Row(visible=False, elem_id="bulk") as bulk:
        search = gr.Button("Search selected", variant="primary", size="sm")
        clear = gr.Button("Clear selection", size="sm")

    def refresh_options(current, selected):
        options = kinds()
        available = {row["id"] for row in store.list()}
        return gr.update(choices=options, value=current if current in options else "All"), [
            rid for rid in selected if rid in available
        ]

    active.change(refresh_options, [kind, multi], [kind, multi], show_progress="hidden")
    multi.change(
        lambda ids: (gr.update(visible=bool(ids)), f"Search selected ({len(ids)})"),
        multi,
        [bulk, search],
        queue=False,
    )
    clear.click(lambda: [], outputs=multi)

    def select_sources(ids):
        if not ids:
            raise gr.Error("Choose at least one source.")
        return ids, gr.Tabs(selected="search")

    search.click(select_sources, multi, [scope, tabs]).success(None, js="()=>window.ftmFocus()")

    @gr.render(
        concurrency_limit=1,
        concurrency_id="workspace-render",
        inputs=[query, kind, status, order, active, recent, layout, multi],
        show_progress="hidden",
    )
    def cards(term, source_type, ready, sort, current, seen, style, selected):
        counts = Counter(b["recording_id"] for b in store.bookmarks())
        rows = filtered(store.list(), term, source_type, ready, sort)
        if not rows:
            if store.list():
                gr.Markdown("### No matches\nTry a different title or change your filters.")
                gr.Button("Clear filters", size="sm").click(
                    lambda: ("", "All", "All"), outputs=[query, kind, status]
                )
            return
        show_questions = suggestions_enabled()
        with gr.Row(elem_classes="library-" + style.lower()):
            for row in rows:
                rid = row["id"]
                with gr.Column(elem_classes="source-card", key=rid + style, min_width=0):

                    def toggle(checked, ids, key=rid):
                        return [v for v in ids if v != key] + ([key] if checked else [])

                    pick = gr.Checkbox(
                        value=rid in selected,
                        label="Select",
                        container=False,
                        elem_classes="pick-source",
                    )
                    pick.input(
                        toggle,
                        inputs=[pick, multi],
                        outputs=multi,
                        show_progress="hidden",
                        concurrency_id="selection",
                        concurrency_limit=1,
                    )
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
                            return (
                                key,
                                *view(key),
                                gr.update(
                                    visible=True,
                                    open=True,
                                    label=display_title(store.get(key)["title"]),
                                ),
                                gr.update(open=transcript),
                            )

                        for label, transcript in [
                            ("View transcript", True),
                            ("Chapters and tools", False),
                        ]:
                            gr.Button(label, size="sm").click(
                                lambda key=rid, show_text=transcript: inspect(key, show_text),
                                outputs=[active, *browse, tools, playback],
                                show_progress="minimal",
                            ).success(
                                None,
                                js="()=>{document.querySelector('#source-tools')?.scrollIntoView({block:'start'});return []}",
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
                            return *refresh(), gr.update(visible=False)

                        outputs = [active, scope, *browse, tools]
                        gr.Button("Rename").click(rename, name, outputs)
                        confirm = gr.Checkbox(
                            label="Permanently remove this source, its files, labels and bookmarks"
                        )

                        def remove(yes, key=rid):
                            if not yes:
                                raise gr.Error("Confirm removal first.")
                            with LOCK:
                                store.remove(key)
                            return *refresh(), gr.update(visible=False)

                        gr.Button("Remove source", variant="stop").click(remove, confirm, outputs)
