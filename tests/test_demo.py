"""The presentation examples should stay usable without downloading media in tests."""

import unittest
from unittest.mock import patch

from find_the_moment import demo


class DemoTests(unittest.TestCase):
    def test_example_queries(self):
        examples = demo.example_queries()
        self.assertEqual([label for label, _ in examples], list(demo.EXAMPLES.values()))
        self.assertEqual(len({query for _, query in examples if query.strip()}), 3)

    @patch("dotenv.load_dotenv")
    @patch("find_the_moment.engine.Engine")
    @patch("find_the_moment.demo.subprocess.run")
    def test_saved_demo_is_reused(self, run, engine, load_dotenv):
        store = engine.return_value.store
        store.list.return_value = [{"title": demo.DEMO_TITLE, "id": "saved"}]
        store.load_index.return_value = {"segments": [{}]}
        with patch("builtins.print"):
            demo.main()
        run.assert_not_called()
        engine.return_value.import_recording.assert_not_called()
