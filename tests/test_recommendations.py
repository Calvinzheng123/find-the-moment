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
        f.engine.models.generate_json = Mock(side_effect=OSError())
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
        result = generate(index, models)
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
        _, item = next(candidates(index, model))
        self.assertEqual(item["evidence"], line)
        model.generate_json.return_value = dict(item, sentence=3)
        _, item = next(candidates(index, model))
        self.assertIsNone(item["evidence"])
        model.generate_json.return_value = []
        self.assertEqual(next(candidates(index, model)), (0, {}))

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
