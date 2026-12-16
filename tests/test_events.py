import tempfile
import unittest
from unittest.mock import Mock

from find_the_moment import events
from find_the_moment.storage import Store


class EventTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(folder.name)
        self.identity = events.session()

    def test_privacy_and_session(self):
        self.assertNotEqual(self.identity, events.session())
        events.record(
            self.store,
            "search_started",
            self.identity,
            query="never store",
            url="signed",
            text="secret",
        )
        row = events.read(self.store)[0]
        self.assertFalse({"query", "url", "text"} & row.keys())
        self.assertEqual(row["session_id"], self.identity["session_id"])

    def test_impression_deduplication(self):
        items = [dict(recording_id="r", question="what?")]
        old = events.impressions(self.store, items, [], self.identity, ["r"])
        events.impressions(self.store, items, old, self.identity, ["r"])
        self.assertEqual(len(events.read(self.store)), 1)

    def test_play_signal(self):
        events.played(self.store, None)
        events.played(self.store, dict(self.identity, result_id="id", search_id="search"))
        self.assertEqual([r["search_id"] for r in events.read(self.store)], ["search"])

    def test_write_failure(self):
        with self.assertLogs("find_the_moment.events"):
            self.assertFalse(events.record(Mock(), "search_failed", self.identity))

    def test_analytics(self):
        from find_the_moment.analytics import summarize

        ctx = dict(
            self.identity, search_id="s", scope=["r"], result_rank=3, query_source="suggested"
        )
        events.record(self.store, "search_completed", ctx, latency_ms=37)
        for _ in range(2):
            events.record(self.store, "result_selected", ctx)
            events.record(self.store, "clip_played", ctx)
        rows = events.read(self.store)
        metrics, perf = summarize(rows, rid="r")
        self.assertEqual(dict(metrics)["Playback conversion"], 1)
        self.assertEqual(dict(metrics)["Mean first selected rank"], 3)
        self.assertEqual(perf[0][3], 37)
        self.assertEqual(dict(summarize(rows, origin="manual")[0])["Completed searches"], 0)
