"""Gradio question controls shared by suggestions and related search."""

from itertools import zip_longest

import gradio as gr

from .events import impressions
from .feature_flags import suggestions_enabled
from .recommendations import cached, pending, schedule


def buttons(count, prefix="suggested"):
    return [
        gr.Button(visible=False, size="sm", elem_id=f"{prefix}-{i}", elem_classes="example-button")
        for i in range(count)
    ]


def display(item):
    category = {
        "definition": "Understand",
        "explanation": "Dive deeper",
        "example": "Example",
        "comparison": "Compare",
        "conclusion": "Key takeaway",
    }.get(item.get("category"))
    return (category + "   ·   " if category else "") + item["question"]


def updates(items, count):
    return [
        gr.update(value=display(items[i]), visible=True)
        if i < len(items)
        else gr.update(visible=False)
        for i in range(count)
    ]


def suggestions(engine, scope, identity):
    with gr.Column(visible=False, elem_id="suggested") as panel:
        with gr.Row():
            label = gr.Markdown()
            regenerate = gr.Button(
                "Refresh suggestions", size="sm", scale=0, min_width=145, elem_id="regenerate"
            )
        controls = buttons(5)
        state = gr.State([])
        timer = gr.Timer(4, active=False)

    def load(ids, previous, identity):
        ids = ids or []
        try:
            if not ids or not suggestions_enabled():
                return [], "", gr.update(active=False), gr.update(visible=False), *updates([], 5)
            busy = pending(engine, ids)
            groups = [cached(engine.store, rid).get("questions", []) for rid in ids]
            items = [q for row in zip_longest(*groups) for q in row if q][:5]
            message = (
                "### Explore this recording"
                if len(ids) == 1 and items
                else "### Explore these recordings"
                if items
                else "No questions available yet. Refresh suggestions to try again."
            )
            if busy:
                message = (
                    'Generating questions… You can search now.<div class="busy-placeholder"></div>'
                )
            items = impressions(engine.store, items, previous, identity, ids)
            return (
                items,
                message,
                gr.update(active=busy),
                gr.update(visible=True),
                *updates(items, 5),
            )
        except Exception:
            return (
                [],
                "Suggestions unavailable.",
                gr.update(active=False),
                gr.update(visible=True),
                *updates([], 5),
            )

    outputs = [state, label, timer, panel, *controls]
    scope.change(load, [scope, state, identity], outputs, show_progress="hidden")
    timer.tick(load, [scope, state, identity], outputs, show_progress="hidden")

    def refresh(ids, previous, identity):
        for rid in (ids or [])[:20]:
            schedule(engine, rid)
        return load(ids, previous, identity)

    regenerate.click(refresh, [scope, state, identity], outputs)

    def refresh_after(event):
        event.success(load, [scope, state, identity], outputs, show_progress="hidden")

    return controls, state, refresh_after
