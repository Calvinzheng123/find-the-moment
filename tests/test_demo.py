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

    def test_catalog_and_chimes(self):
        import tempfile

        import soundfile as sf

        with tempfile.TemporaryDirectory() as folder:
            for name, item in demo.CATALOG.items():
                path = demo.make_sample(folder, name)
                if item.get("sound"):
                    audio, sr = sf.read(path)
                    self.assertEqual(max(abs(audio[: 6 * sr])), 0)
                    self.assertGreater(max(abs(audio[6 * sr : 8 * sr])), 0.5)
                else:
                    for question, i in item["examples"]:
                        self.assertIn(item["lines"][i], path.read_text())
                        self.assertIn(question, demo.sample_guide(name))
