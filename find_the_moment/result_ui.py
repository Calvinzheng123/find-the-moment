"""Render immutable search snapshots. A card always targets its own result ID."""

import re
from html import escape

import gradio as gr

from .events import record


def highlight(text, query):
    words = sorted(set(re.findall(r"\w{3,}", query)[:32]), key=len, reverse=True)
    if not words:
        return escape(text)
    parts = re.split(r"\b(" + "|".join(map(re.escape, words)) + r")\b", text, flags=re.I)
    return "".join(f"<mark>{escape(s)}</mark>" if i % 2 else escape(s) for i, s in enumerate(parts))


def selected(rows, key):
    for i, item in enumerate(rows):
        if item["result_id"] == key:
            return i, item
    raise ValueError("That search has changed. Choose a current result.")


def cards(store, hits, open_result, result_outputs, choice, playback, status, shared):
    @gr.render(inputs=hits)
    def show(rows):
        for i, item in enumerate(rows):
            key = item["result_id"]
            with gr.Column(elem_classes=["result-card"] + (["first"] if not i else []), key=key):
                gr.HTML(
                    f"<h3>{i + 1} · {escape(item['title'])}</h3><small>{item['interval']}</small><p>{item['excerpt']}</p>"
                )

                def choose(current, uid=key):
                    index, row = selected(current, uid)
                    result = open_result(str(index), current)
                    record(store, "result_selected", row["context"])
                    return str(index), *result

                with gr.Row():
                    play = gr.Button("Play clip", visible=item["playable"], size="sm")
                    play.click(choose, hits, [choice, *result_outputs], **shared).success(
                        None,
                        js="""()=>{
                          const play = (tries) => {
                            const entry = window.momentPlayer?.('#result-video,#result-audio');
                            const el = entry?.player;
                            if (!el && tries) return setTimeout(()=>play(tries-1),100);
                            if (!el) return;
                            entry.box.scrollIntoView({block:'center'});
                            el.currentTime=0;
                            el.play().catch(()=>{});
                          };
                          setTimeout(()=>play(40),150);
                        }""",
                    )
                    gr.Button("View transcript", size="sm").click(
                        choose, hits, [choice, *result_outputs], **shared
                    ).success(lambda: gr.update(open=True), outputs=playback, scroll_to_output=True)

                    def save(current, uid=key):
                        _, row = selected(current, uid)
                        store.bookmark(row["recording_id"], row["play_start"], row["play_end"], "")
                        record(store, "clip_bookmarked", row["context"])
                        return "Bookmark saved."

                    gr.Button("Bookmark", size="sm", visible=item["playable"]).click(
                        save, hits, status
                    )
                with gr.Row():
                    for label, code in [
                        ("Relevant", "relevant"),
                        ("Irrelevant", "irrelevant"),
                        ("Right content, wrong time", "incorrect_timestamp"),
                    ]:

                        def feedback(current, uid=key, value=code):
                            _, row = selected(current, uid)
                            ok = record(
                                store, "relevance_feedback", row["context"], feedback_type=value
                            )
                            return "Feedback saved." if ok else "Feedback unavailable."

                        gr.Button(
                            label,
                            size="sm",
                            visible=code != "incorrect_timestamp" or item["start"] is not None,
                        ).click(feedback, hits, status)
