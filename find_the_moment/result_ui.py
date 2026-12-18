"""Render immutable search snapshots. A card always targets its own result ID."""

import re
from html import escape

import gradio as gr

from .core import tokens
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


def explanation(item):
    """Explain only signals used by the effective ranking method."""
    if item["mode"] == "Sound":
        return "Audio similarity compares your description with the sound in this window."
    method = item["context"]["effective_ranking_method"]
    if method == "Keyword":
        return "Keyword ranking uses the frequency and rarity of your search terms."
    if method == "Semantic":
        return "Semantic ranking compares the meaning of your query with the transcript."
    text = "Hybrid ranking combines keyword matches with similarity in meaning."
    if method == "Hybrid + reranker" and "rerank_score" in item:
        text += " A cross-encoder also scored this passage together with your question."
    return text


def passage_title(item):
    if item["mode"] == "Sound":
        return "Sound match"
    text = " ".join(item["text"].split())
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 4]
    terms = set(tokens(" ".join(re.findall(r"<mark>(.*?)</mark>", item["excerpt"]))))
    best = max(sentences or [text], key=lambda s: len(terms & set(tokens(s))))
    if not best:
        return item.get("section_type") or item["title"]
    return best if len(best) <= 76 else best[:76].rsplit(" ", 1)[0] + "…"


def cards(store, hits, open_result, result_outputs, choice, playback, status, shared):
    @gr.render(concurrency_limit=1, concurrency_id="workspace-render", inputs=hits)
    def show(rows):
        for i, item in enumerate(rows):
            key = item["result_id"]
            with gr.Column(elem_classes=["result-card"], elem_id="hit-" + key, key=key):
                heading = passage_title(item)
                gr.HTML(
                    f'<div class="result-title"><span>{i + 1:02}</span><h3>{escape(heading)}</h3></div><small>{escape(item["title"])} · {escape(item["interval"])}</small><p>{item["excerpt"]}</p>',
                    padding=False,
                )

                def choose(current, uid=key):
                    index, row = selected(current, uid)
                    result = open_result(str(index), current)
                    record(store, "result_selected", row["context"])
                    return str(index), *result, gr.update(visible=True)

                outputs = [choice, *result_outputs, playback]
                with gr.Row(elem_classes="card-actions"):
                    gr.Button(
                        "Play moment",
                        visible=item["playable"],
                        size="sm",
                        elem_classes="play-moment",
                    ).click(choose, hits, outputs, **shared).success(
                        None, js="()=>window.ftmPlay()"
                    )
                    gr.Button("View transcript", size="sm", elem_classes="see-text").click(
                        choose, hits, outputs, **shared
                    ).success(None, js="()=>window.ftmReveal()")

                    def save(current, uid=key):
                        _, row = selected(current, uid)
                        store.bookmark(row["recording_id"], row["play_start"], row["play_end"], "")
                        record(store, "clip_bookmarked", row["context"])
                        gr.Info("Bookmark saved")
                        return ""

                    gr.Button("Bookmark", size="sm", visible=item["playable"]).click(
                        save, hits, status
                    )
                with gr.Accordion("Why this result? · Feedback", open=False):
                    gr.Markdown(explanation(item))
                    with gr.Row(elem_classes="feedback"):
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
                                gr.Info("Feedback saved" if ok else "Feedback unavailable")
                                return ""

                            gr.Button(
                                label,
                                size="sm",
                                visible=code != "incorrect_timestamp" or item["start"] is not None,
                            ).click(feedback, hits, status)
