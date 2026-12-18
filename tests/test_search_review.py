"""Search replay safeguards using temporary indexes and deterministic vectors."""

import os
import unittest
from unittest.mock import patch

import test_workflows

from find_the_moment import analytics, events, media, relevance
from find_the_moment.profiling import current, measure, profiled
from find_the_moment.question_ui import display, home_questions
from find_the_moment.recommendations import related
from find_the_moment.result_ui import passage_title


class ReviewTests(unittest.TestCase):
    def setUp(self):
        f = self.f = test_workflows.Workflows()
        f.setUp()
        self.addCleanup(f.tearDown)
        self.store = f.store
        self.rid = f.ids[0]

    @profiled
    def search(self, method="Hybrid + reranker"):
        hits, _, _ = self.f.engine.search("dropout", [self.rid], method=method)
        return hits, current.get().fields()

    def test_cache_reuse_and_generation_changes(self):
        first, cold = self.search()
        second, warm = self.search()
        self.assertFalse(cold["query_cache_hit"])
        self.assertTrue(warm["query_cache_hit"])
        self.assertEqual(first, second)
        for name in (
            "sqlite",
            "passage_loading",
            "bm25",
            "semantic",
            "rrf",
            "rerank_compute",
            "query_embedding",
        ):
            self.assertIn(name + "_ms", warm)
        self.assertNotIn("dropout", str(warm))
        self.store.rename(self.rid, "Edited")
        self.assertFalse(self.search()[1]["query_cache_hit"])
        self.f.build(self.rid, [dict(s, text=s["text"] + " new") for s in self.f.segments])
        self.assertFalse(self.search()[1]["query_cache_hit"])
        with patch.dict(os.environ, FTM_EMBEDDING_REVISION="different"):
            self.assertFalse(self.search()[1]["query_cache_hit"])

    def test_disk_vectors_are_revision_scoped(self):
        index = self.store.load_index(self.rid)
        self.store.save_sounds(self.rid, 6, [], index["vectors"])
        self.store.save_passage_variant(index, 15, index["passages"], index["vectors"])
        self.assertIsNotNone(self.store.load_passage_variant(index, 15))
        self.assertIsNotNone(self.store.load_sounds(self.rid, 6))
        with patch.dict(os.environ, FTM_EMBEDDING_REVISION="other"):
            self.assertIsNone(self.store.load_passage_variant(index, 15))
            self.assertIsNone(self.store.load_sounds(self.rid, 6))
            with patch.object(
                self.f.engine.models, "encode", wraps=self.f.engine.models.encode
            ) as encode:
                for _ in range(2):
                    self.f.engine.speech_passages(
                        index, relevance.PASSAGE_SECONDS, lambda *a, **k: None
                    )
                self.assertEqual(encode.call_count, 1)

    def test_keyword_does_not_encode_query(self):
        with patch.object(self.f.engine.models, "encode", side_effect=AssertionError):
            self.assertTrue(self.search("Keyword")[0])

    def test_nested_timer_and_cleanup(self):
        @profiled
        def run():
            with measure("query_embedding"), measure("model_init"):
                pass
            return current.get().fields()

        with patch("find_the_moment.profiling.perf_counter", side_effect=[0, 1, 4, 5]):
            fields = run()
        self.assertEqual(fields["temperature"], "cold")
        self.assertEqual(fields["query_embedding_ms"], 2000)
        self.assertEqual(fields["model_init_ms"], 3000)
        self.assertIsNone(current.get())

    def test_video_cache_checks_file_and_index(self):
        source = self.f.root / "video.mp4"
        source.write_bytes(b"fixture")
        output = self.f.root / "clip.mp4"
        row = dict(video=source, wav=source, active_index="first")

        def render(*args):
            output.touch()
            return str(output)

        with patch.object(media, "video_clip", side_effect=render) as mock:
            for _ in range(2):
                media.cached_clip(row, 1, 2, self.f.root)
            self.assertEqual(mock.call_count, 1)
            output.unlink()
            media.cached_clip(row, 1, 2, self.f.root)
            source.write_bytes(b"changed audio")
            media.cached_clip(row, 1, 2, self.f.root)
            row["active_index"] = "second"
            media.cached_clip(row, 1, 2, self.f.root)
            self.assertEqual(mock.call_count, 4)

    def test_calibration_cannot_transfer_between_searches(self):
        indexes = {self.rid: self.store.load_index(self.rid)}
        config = dict(
            signature=relevance.signature(indexes, 30), thresholds={"Hybrid": 0.0, "Keyword": 2.5}
        )
        self.assertEqual(relevance.threshold(config, indexes, 30, "Hybrid"), 0)
        self.assertIsNone(relevance.threshold(config, indexes, 30, "Hybrid + reranker"))
        self.assertIsNone(relevance.threshold(config, indexes, 15, "Hybrid"))
        self.assertIsNone(relevance.threshold(config, {}, 30, "Hybrid"))
        with patch.dict(os.environ, FTM_EMBEDDING_REVISION="changed"):
            self.assertIsNone(relevance.threshold(config, indexes, 30, "Hybrid"))
        self.f.build(self.rid, self.f.segments)
        indexes[self.rid] = self.store.load_index(self.rid)
        self.assertIsNone(relevance.threshold(config, indexes, 30, "Keyword"))

    def test_calibration_requires_both_labels_and_does_not_use_test_split(self):
        with self.assertRaises(ValueError):
            relevance.fit(self.f.engine, [self.rid], relevance.PASSAGE_SECONDS)
        cases = [
            dict(
                present=True,
                query="dropout",
                recording_id=self.rid,
                expected_start=0,
                expected_end=20,
            ),
            dict(present=False, query="gradient", recording_id=self.rid),
        ]
        with patch.object(relevance, "labels", return_value=cases) as labels:
            config, report = relevance.fit(self.f.engine, [self.rid], relevance.PASSAGE_SECONDS)
        self.assertEqual(labels.call_args.args[1], "dev")
        self.assertEqual(config["count"], 2)
        self.assertEqual(set(report), set(relevance.SEARCH_METHODS))
        self.assertNotIn("test", report["Hybrid"])

    def test_opt_in_rejection_preserves_ranked_snapshot_and_event(self):
        with patch.dict(os.environ, MEDIA_LIBRARY_DIR=str(self.store.root)):
            from find_the_moment import web
        index = self.store.load_index(self.rid)
        config = dict(
            signature=relevance.signature({self.rid: index}, relevance.PASSAGE_SECONDS),
            thresholds={"Hybrid": 1.1},
        )
        args = ("dropout", [self.rid], "Spoken content", "Hybrid", 6, 5, "Explanation", 3)
        with (
            patch.object(web, "ENGINE", self.f.engine),
            patch.object(web, "open_result", return_value=()),
            patch.object(web.feature_flags, "suggestions_enabled", return_value=False),
        ):
            baseline = web.search(*args, calibration=config)
            rejected = web.search(*args, calibration=config, strong_only=True)
            self.assertTrue(baseline[0])
            self.assertFalse(rejected[0])
            self.assertEqual([h["text"] for h in baseline[0]], [h["text"] for h in rejected[-3]])
            completed = events.read(self.store)[-1]
            self.assertFalse(completed["strong_match"])
            self.assertEqual(completed["result_count"], 0)
            self.assertNotIn("dropout", str(completed))
            self.assertEqual(completed["search_id"], rejected[-3][0]["context"]["search_id"])

    def test_followups_require_evidence_before_mmr(self):
        hit = dict(
            recording_id=self.rid,
            mode="Speech",
            text="dropout prevents overfitting",
            title="Lecture",
        )
        items = [
            dict(question=t + "?", evidence=t, vector=self.f.engine.models.encode(t), score=1)
            for t in ["dropout", "gradient"]
        ]
        result = related(self.f.engine, "dropout definition", [hit], [], questions=items)
        self.assertEqual([r["question"] for r in result], ["dropout?"])
        self.assertEqual(result[0]["source_title"], "Lecture")

    def test_home_balances_sources_and_removes_duplicates(self):
        a = dict(question="A?", score=1, vector=[1, 0, 0])
        b = dict(question="B?", score=0.95, vector=[0, 1, 0])
        c = dict(question="C?", score=0.5, vector=[0, 0, 1])
        result = home_questions({"one": [a, b], "two": [a, c]})
        self.assertEqual([q["question"] for q in result], ["A?", "C?", "B?"])
        self.assertEqual(display(dict(a, source_title="Course.MP4")), "Course   ·   A?")

    def test_title_uses_matched_sentence(self):
        hit = dict(
            mode="Speech",
            text="We meet here today. How does dropout work?",
            excerpt="<mark>dropout</mark>",
            chapter_title="Introduction",
        )
        self.assertEqual(passage_title(hit), "How does dropout work?")

    def test_dashboard_counts_distinct_conversions_and_missing_data(self):
        self.assertIn("Insufficient data", analytics.dashboard(self.store))
        for sid in ["one", "two"]:
            events.record(
                self.store,
                "search_completed",
                dict(search_id=sid),
                latency_ms=10,
                temperature="warm",
                sqlite_ms=1,
            )
        for sid in ["one", "one", "orphan"]:
            events.record(self.store, "clip_played", dict(search_id=sid))
        for event in ["suggestions_displayed", "suggestion_clicked", "suggestion_clicked"]:
            events.record(self.store, event, dict(impression_id="one"))
        page = analytics.dashboard(self.store)
        self.assertIn("1 / 2 searches", page)
        self.assertIn("1 / 1 lists", page)
        self.assertIn("50.0%", page)
        self.assertIn("SQLite reads", page)
        self.assertIn("n=2", page)
