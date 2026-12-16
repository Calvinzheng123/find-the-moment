import unittest
from unittest.mock import Mock

import test_workflows

from find_the_moment.recommendations import cached, generate, mmr, rebuild, validate


class Questions(unittest.TestCase):
    def test_diversity(self):
        items = [
            dict(score=s, vector=v)
            for s, v in [(1, [1, 0]), (0.9, [1, 0]), (0.8, [0, 1]), (0.1, [0, 0])]
        ]
        self.assertEqual(mmr(items, 2), [items[0], items[2]])
        self.assertEqual(mmr([]), [])
        self.assertEqual(mmr(items), mmr(items))

    def test_evidence(self):
        text = "Rain gardens filter water from the sidewalk."
        data = {"question": "How do rain gardens filter water?", "evidence": text}
        self.assertIsNone(validate(data, [dict(text=text)], 0))
        self.assertEqual(validate(data, [], 0), "reference")
        self.assertEqual(
            validate(dict(data, evidence="invented evidence"), [dict(text=text)], 0), "evidence"
        )
        self.assertEqual(
            validate(
                dict(data, question="Why do rain gardens cost 10 dollars?"), [dict(text=text)], 0
            ),
            "unsupported",
        )

    def test_cache_and_invalidation(self):
        f = test_workflows.Workflows()
        f.setUp()
        self.addCleanup(f.tearDown)
        store = f.engine.store
        rid = store.list()[0]["id"]
        f.engine.models.generate_text = Mock(side_effect=OSError())
        rebuild(f.engine, rid)
        self.assertIn("questions", cached(store, rid))
        store.save_chapters(rid, store.load_index(rid)["chapters"])
        self.assertEqual(cached(store, rid), {})

    def test_generation(self):
        text = "Rain gardens filter water from the sidewalk."
        models = test_workflows.FakeModels()
        models.generate_json = Mock(
            return_value=dict(question="How do rain gardens filter water?", evidence=text)
        )
        index = dict(
            recording=dict(id="demo"),
            chapters=[],
            passages=[dict(text=text, start=None, end=None)],
            vectors=models.encode([text]),
        )
        result = generate(index, models, strategy="numbered")
        self.assertEqual(result["questions"][0]["rank"], 1)
        self.assertEqual(len(result["questions"]), 1)

    def test_session_exclusions(self):
        from unittest.mock import patch

        from find_the_moment.recommendations import related

        models = test_workflows.FakeModels()
        item = dict(
            question="What is dropout?",
            vector=models.encode("dropout"),
            score=0.9,
            chapter=1,
            evidence="dropout",
        )
        hits = [dict(recording_id="r", text="dropout")]
        engine = Mock(models=models)
        with patch("find_the_moment.recommendations.cached", return_value={"questions": [item]}):
            self.assertFalse(related(engine, "example", hits, ["What is dropout?"]))
            self.assertTrue(related(engine, "example", hits, []))
            self.assertFalse(related(engine, "What is dropout?", hits, []))

    def test_numbered_evidence_and_malformed_outputs(self):
        from find_the_moment.recommendations import candidates

        line = "Rain gardens filter water before it reaches the river."
        model = Mock()
        index = {"passages": [{"text": "The topic is water. " + line}]}
        model.generate_json.return_value = {
            "question": "How do rain gardens filter water?",
            "sentence": 2,
        }
        _, item = next(candidates(index, model, strategy="numbered"))
        self.assertEqual(item["evidence"], line)
        model.generate_json.return_value = dict(item, sentence=3)
        _, item = next(candidates(index, model, strategy="numbered"))
        self.assertIsNone(item["evidence"])
        model.generate_json.return_value = []
        self.assertEqual(
            next(candidates(index, model, strategy="numbered")),
            (0, {"failure": "invalid_structure"}),
        )

    def test_chapter_sampling_and_fallback_duplicates(self):
        import numpy as np

        from find_the_moment.recommendations import duplicate, sample_passages

        index = dict(
            passages=[dict(start=i, end=i + 1) for i in range(40)],
            chapters=[dict(start=0, end=2), dict(start=2, end=40)],
        )
        selected = sample_passages(index)
        self.assertEqual(len(set(selected)), 18)
        self.assertTrue(any(i < 2 for i in selected))
        self.assertEqual(selected, sample_passages(index))
        item = dict(
            question="What does the recording say about “Rain gardens”?",
            evidence="Rain gardens slow runoff.",
            model="extractive",
        )
        other = dict(
            question="How can rain gardens help?",
            evidence="Rain gardens collect water.",
            vector=[1, 0],
        )
        self.assertTrue(duplicate(item, np.array([0, 1]), [other]))

    def test_extractive_spoken_transitions(self):
        from find_the_moment.recommendations import extract

        for line, phrase in [
            ("And then the final project is due in May.", "the final project"),
            ("Machine learning generally requires training data.", "Machine learning"),
        ]:
            question = next(extract(line))
            self.assertIn(f"“{phrase}”", question["question"])
            self.assertEqual(question["evidence"], line)


class Diagnostics(unittest.TestCase):
    def setUp(self):
        import os
        from unittest.mock import patch

        self.enterContext(patch.dict(os.environ, {"FTM_GENERATE_QUESTIONS": "1"}))
        self.model = test_workflows.FakeModels()
        self.model.generate_text = Mock(
            return_value="What is one necessary component of deep learning?"
        )
        self.model.generate_json = Mock()
        self.line = "One necessary component of deep learning is the idea of neural networks."
        text = "So what is deep learning? " + self.line
        self.index = dict(
            recording=dict(id="sample"),
            chapters=[],
            passages=[dict(text=text, start=None, end=None)],
            vectors=self.model.encode([text]),
        )

    def run_trace(self, strategy="focused"):
        trace = []
        result = generate(self.index, self.model, strategy=strategy, trace=trace)
        self.assertTrue(all("_trace" not in q for q in result["questions"]))
        return result, trace

    def test_prompt_anchor_and_cache_parity(self):
        result, trace = self.run_trace()
        self.assertEqual(self.model.generate_text.call_args.args[0], self.line)
        self.assertEqual(trace[0]["sentence"], 2)
        self.assertEqual(trace[0]["selection"], 1)
        self.assertEqual(trace[1]["reason"], "same_evidence")
        self.assertEqual(result["questions"][0]["evidence"], self.line)
        self.assertEqual(result, generate(self.index, self.model))

    def test_numbered_alignment_is_diagnostic_only(self):
        self.model.generate_json.return_value = dict(
            question="What are neural networks?", sentence=1
        )
        result, trace = self.run_trace("numbered")
        self.assertEqual(trace[0]["reason"], "vague")
        self.assertTrue(trace[0]["other_sentence_passes"])
        self.assertNotIn("rank", trace[0])
        self.assertEqual(result["questions"][0]["model"], "extractive")

    def test_parse_and_reference_failures_are_distinct(self):
        import json

        from find_the_moment.models import MissingJSON

        for response, reason in [
            (MissingJSON(), "missing_json"),
            (json.JSONDecodeError("bad", "{", 0), "malformed_json"),
            ([], "invalid_structure"),
            (dict(sentence=99), "invalid_sentence"),
            (dict(question="What are neural networks?"), "missing_evidence"),
            (dict(evidence="A fabricated quotation."), "evidence_mismatch"),
        ]:
            with self.subTest(reason=reason):
                self.model.generate_json.side_effect = [response]
                result, trace = self.run_trace("numbered")
                self.assertEqual(trace[0]["reason"], reason)
                self.assertEqual(result["rejected"][reason], 1)
                self.assertEqual(result["questions"][0]["model"], "extractive")

    def test_no_relaxation_for_invented_premises(self):
        for question in [
            "What causes deep learning neural networks?",
            "What is not one necessary component of deep learning?",
            "What is one necessary component of deep learning? What next?",
            "What are the 900 neural networks?",
        ]:
            self.model.generate_text.return_value = question
            result, trace = self.run_trace()
            self.assertTrue(trace[0]["reason"])
            self.assertNotIn("rank", trace[0])
            self.assertEqual(result["questions"][0]["model"], "extractive")

    def test_retrieval_miss_excluded_from_duplicate_denominator(self):
        from unittest.mock import patch

        from find_the_moment.recommendation_diagnostics import summarize

        with patch("find_the_moment.recommendations.retrieve", return_value=[]):
            result, trace = self.run_trace()
        summary = summarize(trace)
        self.assertEqual(summary["retrieval_failures"], 2)
        self.assertIsNone(summary["semantic_duplicate_rate"])
        self.assertEqual(result["questions"], [])

    def test_trace_unavailable_does_not_count_a_raw_question(self):
        from find_the_moment.recommendation_diagnostics import summarize

        self.model.generate_text.side_effect = OSError()
        result, trace = self.run_trace()
        self.assertEqual(summarize(trace[:1])["raw"], 0)
        self.assertEqual(trace[0]["reason"], "model_unavailable")
        self.assertEqual(result["questions"][0]["model"], "extractive")

    def test_duplicate_reason_and_rate(self):
        import numpy as np

        from find_the_moment.recommendation_diagnostics import summarize
        from find_the_moment.recommendations import duplicate_reason

        item = dict(question="What happened to rainfall?", evidence="rain", model="extractive")
        other = dict(question="Which rivers flooded?", evidence="rivers", vector=[1.0, 0.0])
        reason = duplicate_reason(item, np.array([1.0, 0.0]), [other])
        self.assertEqual(reason, "semantic_duplicate")
        stats = summarize([dict(reason=r, seconds=1, rank=1) for r in [None, reason]])
        self.assertEqual(stats["semantic_duplicate_rate"], 0.5)

    def test_diagnostic_comparison_is_read_only(self):
        from pathlib import Path

        from find_the_moment.recommendation_diagnostics import compare, indexes

        fixture = test_workflows.Workflows()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        root = Path(fixture.engine.store.root)
        before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
        saved = list(indexes([root, root]))
        self.assertEqual(len(saved), len(fixture.engine.store.list()))
        for _, index in saved:
            run = compare("example", index, self.model, "focused")
            self.assertEqual(run["accepted"], sum(g["accepted"] for g in run["summary"].values()))
            self.assertEqual(run["selected"], sum(g["selected"] for g in run["summary"].values()))
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in root.rglob("*")})

    def test_intermediate_control_uses_one_sentence_and_original_position(self):
        self.model.generate_json.return_value = {
            "sentence": 1,
            "question": "What is one necessary component of deep learning?",
        }
        result, trace = self.run_trace("single_json")
        self.assertEqual(self.model.generate_json.call_args.args[0], "1. " + self.line)
        self.assertEqual(trace[0]["sentence"], 2)
        self.assertEqual(result["questions"][0]["passage_id"], 0)

    def test_definition_requires_more_than_a_function(self):
        from find_the_moment.recommendations import focused_check

        item = dict(
            question="What are native sedges?",
            evidence="Native sedges filter water before it drains into the soil.",
        )
        self.assertEqual(focused_check(item), "unsupported_definition")
