"""Offline checks for the media workspace and its rendering helpers."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import gradio as gr
import soundfile as sf
from PIL import Image

from find_the_moment import workspace
from find_the_moment.artwork import artwork
from find_the_moment.demo import CATALOG, CHIME_SECONDS
from find_the_moment.import_ui import (
    demo_label,
    demo_questions,
    preview_cover,
    preview_html,
    preview_row,
)
from find_the_moment.importer import origin, podcast
from find_the_moment.library_ui import filtered
from find_the_moment.question_ui import display
from find_the_moment.result_ui import explanation, highlight, selected
from find_the_moment.ui_assets import timeline_html, transcript_html


class WorkspaceTests(unittest.TestCase):
    def test_theme_startup_with_builtin_comparison(self):
        with (
            patch("gradio.blocks.analytics.version_check"),
            patch("gradio.blocks.analytics.initiated_analytics") as initiated,
        ):
            gr.Blocks(theme=workspace.theme(), analytics_enabled=True)
            initiated.assert_called_once()

    def test_demo_cards_only_reveal_queries(self):
        for name, sample in CATALOG.items():
            guide = demo_questions(name)
            for query, _ in sample["examples"]:
                self.assertIn(query, guide)
            for answer in sample.get("lines", []):
                self.assertNotIn(answer, guide)
            medium = (
                workspace.duration_label(CHIME_SECONDS) if sample.get("sound") else "Transcript"
            )
            self.assertIn(medium, demo_label(name))

    def test_podcast_itunes_cover(self):
        xml = b'<rss xmlns:i="https://example.org/itunes"><channel><i:image href="/art.png"/><item><enclosure url="clip.mp3"/></item></channel></rss>'
        meta = podcast(xml, "https://example.org/shows/feed.xml")
        self.assertEqual(meta["thumbnail"], "https://example.org/art.png")

    @patch("find_the_moment.import_ui.fetch")
    def test_cover_is_resized_and_bounded(self, fetch):
        data = io.BytesIO()
        Image.new("RGB", (800, 800)).save(data, "PNG")
        fetch.return_value = ({}, data.getvalue())
        thumb, cover = preview_cover("cover", single=True)
        fetch.assert_called_once_with("cover", 8_000_000)
        self.assertEqual(thumb.size, (240, 240))
        self.assertTrue(cover.startswith(b"\xff\xd8"))
        preview_cover("cover", single=False)
        self.assertEqual(fetch.call_args.args[1], 2_000_000)

    def test_waveform_and_missing_artwork(self):
        with tempfile.TemporaryDirectory() as folder:
            row = dict(directory=folder, media=True, duration=1)
            self.assertEqual(artwork(row), "")
            sf.write(Path(folder) / "recording.wav", [0.0] * 8000 + [0.6] * 8000, 16000)
            wave = artwork(row)
            self.assertIn('class="wave"', wave)
            self.assertIn("v54", wave)
            self.assertIn("v2M", wave)
            self.assertEqual(artwork(dict(row, media=False)), "")

    @patch("find_the_moment.artwork.subprocess.run")
    def test_video_frame_falls_back_to_waveform(self, run):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "source.video").touch()
            sf.write(Path(folder) / "recording.wav", [0.2] * 1600, 16000)
            run.side_effect = FileNotFoundError
            self.assertIn('class="wave"', artwork(dict(directory=folder, media=True, duration=0.1)))

    def test_route_links_only_to_preview(self):
        self.assertTrue(workspace.is_link("  HTTPS://example.org/feed "))
        for text in ("how do feeds work?", "listen to http://example.org", "file:///tmp/x", ""):
            self.assertFalse(workspace.is_link(text))

    def test_suggestion_routing_preserves_attribution(self):
        first = {"question": "What is learning?", "impression_id": "abc"}
        next_item = {"question": "How does it work?", "passage_id": "p"}
        for key, expected in [
            ("suggested-0", ("suggested", first)),
            ("related-0", ("related", next_item)),
            ("find-button", ("manual", None)),
            ("moment-query", ("manual", None)),
        ]:
            self.assertEqual(workspace.suggestion_click(key, [first], [next_item]), expected)
        with self.assertRaises(ValueError):
            workspace.suggestion_click("related-1", [first], [next_item])

    def test_unknown_question_category_has_no_label(self):
        question = {"question": "How?", "category": "other"}
        self.assertEqual(display(question), "How?")
        self.assertTrue(display(dict(question, category="comparison")).startswith("Compare"))

    def test_scope_and_session_recency(self):
        choices = {"a": "First", "b": "Second", "c": "Third"}
        self.assertEqual(workspace.scope_label({}, []), "Home")
        self.assertEqual(workspace.scope_label(choices, ["b"]), "Second")
        self.assertEqual(workspace.scope_label(choices, ["b", "c"]), "2 recordings selected")
        self.assertEqual(workspace.scope_label(choices, list(choices)), "All recordings · 3")
        before = {"a": "12:30", "b": "12:20"}
        self.assertEqual(list(workspace.remember(before, "b")), ["b", "a"])
        self.assertEqual(list(before), ["a", "b"])

    def test_card_and_excerpt_escape_untrusted_text(self):
        row = dict(
            title="<script>",
            creator="A & B",
            kind="Podcast",
            duration=90,
            media=True,
            active_index=True,
        )
        card = workspace.source_info(row)
        self.assertIn("&lt;script&gt;", card)
        self.assertIn("A &amp; B", card)
        self.assertIn("1:30", card)
        self.assertEqual(highlight("<x> Wind windy", "wind"), "&lt;x&gt; <mark>Wind</mark> windy")
        self.assertEqual(workspace.excerpt("one two three", 8), "one two…")

    def test_duplicate_check_uses_selected_episode_and_excerpt(self):
        store = Mock()
        url = "https://example.org/show.mp3"
        feed = dict(title="Feed", episodes=[("<episode>", url)], durations=[120], kind="Podcast")
        self.assertEqual(preview_row(store, "feed", feed, None, None)[4], "Select an episode")
        store.lookup.assert_not_called()
        with patch("find_the_moment.import_ui.canonical", return_value=url):
            row = preview_row(store, "feed", feed, "0:10", "75", "0")
        store.lookup.assert_called_once_with(origin(url, 10, 75))
        preview = preview_html([row])
        self.assertIn("&lt;episode&gt;", preview)
        self.assertIn("2:00", preview)
        self.assertIn("Saved", preview)

    def test_library_filters_and_untimed_duration_sort(self):
        a = dict(title="A", creator=None, active_index=False, kind="Text", duration=None)
        b = dict(title="B", creator="NASA", active_index=True, kind="Podcast", duration=80)
        self.assertEqual(filtered([a, b], "nasa", "Podcast", "Ready", "Recent"), [b])
        self.assertEqual(filtered([a, b], "", "All", "All", "Duration"), [b, a])

    def test_transcript_and_timeline_keep_absolute_time(self):
        hit = dict(start=60, end=70, text="A < B", context={"result_rank": 3})
        track = timeline_html([], 120, [hit], [], hit)
        self.assertIn("Match 3 · 1:00", track)
        self.assertIn("left:50.000%", track)
        self.assertIn('aria-current="true"', track)
        transcript = transcript_html([hit], hit)
        self.assertIn('data-recording-seek="60.000"', transcript)
        self.assertIn("A &lt; B", transcript)
        self.assertNotIn("button", transcript_html([hit], hit, playable=False))

    def test_explanation_uses_effective_method_and_actual_signals(self):
        item = dict(mode="Speech", context={"effective_ranking_method": "Hybrid + reranker"})
        self.assertNotIn("cross-encoder", explanation(item))
        item["rerank_score"] = 0.0
        self.assertIn("cross-encoder", explanation(item))
        item["context"]["effective_ranking_method"] = "Hybrid"
        self.assertNotIn("cross-encoder", explanation(item))
        self.assertIn("Audio", explanation(dict(mode="Sound")))

    def test_stale_result_cannot_select_new_search(self):
        with self.assertRaises(ValueError):
            selected([dict(result_id="new")], "old")
