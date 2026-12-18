"""Session-local navigation and discovery components for the Gradio workspace."""

import re
from datetime import datetime
from html import escape

import gradio as gr

from .artwork import artwork


def theme():
    # Gradio 5 compares the first font with built-in Font objects during startup.
    return gr.themes.Soft(
        primary_hue="violet",
        neutral_hue="slate",
        font=[gr.themes.Font("Inter"), "ui-sans-serif", "system-ui", "sans-serif"],
    )


def is_link(text):
    return bool(re.match(r"^https?://", (text or "").strip(), re.I))


def suggestion_click(target, suggested, related):
    """Resolve an updated Gradio button by its stable element ID."""
    match = re.fullmatch(r"(suggested|related)-(\d+)", target or "")
    if not match:
        return "manual", None
    origin, index = match.groups()
    items = suggested if origin == "suggested" else related
    if int(index) >= len(items):
        raise ValueError("Suggestions changed. Choose a current question.")
    return origin, items[int(index)]


def remember(recent, rid):
    return {rid: datetime.now().strftime("%H:%M"), **{k: v for k, v in recent.items() if k != rid}}


def display_title(title):
    return (
        re.sub(
            r"\.(mp4|m4a|webm|wav|flac|mp3|mov|ogg|mkv|aac|opus|avi|vtt|srt|txt)$",
            "",
            title,
            flags=re.I,
        )
        or title
    )


def duration_label(seconds):
    if not seconds:
        return "Untimed"
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}:{seconds:02d}"


def source_info(row, accessed=None, bookmarks=None):
    """Show real media previews when available, with type icons as a fallback."""
    title = escape(display_title(row["title"]))
    kind = escape(row.get("kind") or "Recording")
    tone = "text" if not row["media"] else "podcast" if kind == "Podcast" else "media"
    path = {
        "text": "M6 5h12v14H6z M9 9h6 M9 12h6 M9 15h3",
        "podcast": "M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 10v2a7 7 0 0 0 14 0v-2 M12 19v3",
        "media": "M3 10v4 M7 6v12 M11 3v18 M15 7v10 M19 5v14 M23 10v4",
    }[tone]
    art = artwork(row) or f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{path}"/></svg>'
    badge = (
        f'<span class="duration">{duration_label(row["duration"])}</span>'
        if row["duration"]
        else ""
    )
    info = [kind]
    if row.get("creator"):
        info.insert(0, escape(row["creator"]))
    if bookmarks is not None:
        info.append(datetime.fromtimestamp(row["created"]).strftime("%b %d"))
        if bookmarks:
            info.append(f"{bookmarks} saved")
    if accessed:
        info.append("Opened " + escape(accessed))
    ready = '<span class="ready">Ready</span>' if row["active_index"] else "Needs indexing"
    return f"""<div class="source-info"><div class="art {tone}">{art}{badge}</div>
    <div><h3>{title}</h3><small>{" · ".join(info)} · {ready}</small></div></div>"""


def excerpt(text, limit=260):
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "…"


def scope_label(options, ids):
    if not ids:
        return "Choose a recording" if options else "Home"
    if len(ids) == 1:
        return options.get(ids[0], "Recording")
    if set(ids) == set(options):
        return f"All recordings · {len(ids)}"
    return f"{len(ids)} recordings selected"


def sidebar(populated):
    with gr.Column(elem_id="rail", min_width=0):
        gr.HTML(
            '<div class="brand"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M4 13v6M10 7v18M16 3v26M22 10v12M28 13v6"/></svg>Find the Moment</div>'
        )
        add = gr.Button("Add source", variant="primary", elem_id="add-source")
        nav = {
            key: gr.Button(label, elem_id="nav-" + key, elem_classes="nav-link")
            for key, label in [
                ("search", "Home"),
                ("library", "Library"),
                ("bookmarks", "Saved"),
                ("evaluation", "Insights"),
                ("settings", "Settings"),
            ]
        }
        with gr.Column(visible=populated, elem_id="rail-library") as rail_library:
            gr.HTML('<div class="eyebrow">Recordings</div>')
            term = gr.Textbox(
                show_label=False,
                placeholder="Find a recording",
                container=False,
                elem_id="rail-filter",
            )
            all_sources = gr.Button(
                "All recordings", elem_id="all-sources", elem_classes="nav-link"
            )
            listing = gr.Column(elem_id="rail-list")
    return add, nav, term, all_sources, listing, rail_library


def discovery(store, listing, term, scope, tabs, recent, gallery, query):
    def select(button, rid):
        def choose(previous):
            return [rid], gr.Tabs(selected="search"), remember(previous, rid), ""

        button.click(choose, recent, [scope, tabs, recent, query], show_progress="hidden").success(
            None, js="()=>window.ftmFocus()"
        )

    with listing:

        @gr.render(
            concurrency_limit=1,
            concurrency_id="workspace-render",
            inputs=[term, scope, recent],
            show_progress="hidden",
        )
        def sources(value, ids, seen):
            rows = [r for r in store.list() if (value or "").casefold() in r["title"].casefold()]
            order = list(seen)
            rows.sort(key=lambda r: order.index(r["id"]) if r["id"] in order else len(order))
            if not rows:
                gr.Markdown("No matches" if value else "No recordings yet")
            for r in rows:
                rid = r["id"]
                classes = ["rail-source", "indexed" if r["active_index"] else "waiting"]
                if ids == [rid]:
                    classes.append("chosen")
                select(
                    gr.Button(display_title(r["title"]), key="rail" + rid, elem_classes=classes),
                    rid,
                )

    with gallery:

        @gr.render(
            concurrency_limit=1,
            concurrency_id="workspace-render",
            inputs=[scope, recent],
            show_progress="hidden",
        )
        def cards(ids, seen):
            rows = store.list()
            if not rows:
                return
            lookup = {row["id"]: row for row in rows}
            continued = [lookup[rid] for rid in seen if rid in lookup][:2]
            remaining = [r for r in rows if r not in continued][:3]
            for title, group in [
                ("Continue exploring", continued),
                ("Recently imported", remaining),
            ]:
                if not group:
                    continue
                gr.Markdown("### " + title)
                with gr.Row(elem_classes="gallery-grid"):
                    for row in group:
                        rid = row["id"]
                        with gr.Column(elem_classes="tile", min_width=0, key="tile" + rid):
                            gr.HTML(source_info(row, seen.get(rid)))
                            select(
                                gr.Button(
                                    "Explore " + display_title(row["title"]),
                                    elem_classes="tile-link",
                                ),
                                rid,
                            )
