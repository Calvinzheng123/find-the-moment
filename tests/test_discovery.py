import unittest

import test_workflows


class DiagnosticsTests(unittest.TestCase):
    def test_timings(self):
        fixture = test_workflows.Workflows()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        timing = {}
        fixture.engine.search(
            "example", [r["id"] for r in fixture.engine.store.list()], timing=timing
        )
        self.assertEqual(set(timing), {"Retrieval", "Reranking"})

    def test_card_identity_and_escape(self):
        from find_the_moment.result_ui import highlight, selected

        rows = [{"result_id": "a"}, {"result_id": "b"}]
        self.assertEqual(selected(rows, "b")[0], 1)
        with self.assertRaises(ValueError):
            selected(rows, "old")
        self.assertEqual(highlight("<b>Test</b>", "test"), "&lt;b&gt;<mark>Test</mark>&lt;/b&gt;")

    def test_timeline_markers(self):
        from find_the_moment.ui_assets import timeline_html

        item = dict(start=12, end=19, text="<script>")
        output = timeline_html([], 100, [item], [dict(start=4, end=6, note="saved")], item)
        for expected in [
            "playhead",
            'aria-current="true"',
            "Bookmark 1",
            "Match 1",
            "&lt;script&gt;",
        ]:
            self.assertIn(expected, output)

    def test_top_five(self):
        from find_the_moment.evaluation import top_five

        case = dict(recording_id="a", expected_start=5, expected_end=10)
        hit = dict(recording_id="a", start=4, end=8)
        rows = [dict(hit, recording_id="b")] * 4 + [hit]
        self.assertEqual(top_five(rows, case)["mrr5"], 0.2)
        self.assertIsNone(top_five([], dict(case, present=False))["ndcg5"])
