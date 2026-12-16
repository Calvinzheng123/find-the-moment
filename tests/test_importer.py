import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_workflows import FakeModels

from find_the_moment.engine import Engine
from find_the_moment.importer import canonical, episodes, import_one, parse_transcript
from find_the_moment.storage import Store


class Imports(unittest.TestCase):
    @patch("socket.getaddrinfo")
    def test_network(self, dns):
        for address in ["127.0.0.1", "10.0.0.3", "169.254.169.254", "::1"]:
            dns.return_value = [(0, 0, 0, 0, (address, 80))]
            with self.assertRaises(ValueError):
                canonical("https://example.org")
        dns.return_value = [(0, 0, 0, 0, ("8.8.8.8", 443))]
        self.assertEqual(
            canonical("https://youtu.be/abcdefghijk#x"),
            canonical("https://www.youtube.com/watch?v=abcdefghijk"),
        )
        with self.assertRaises(ValueError):
            canonical("file:///tmp/test")

    def test_formats(self):
        for ext in [".srt", ".vtt"]:
            self.assertEqual(
                parse_transcript(b"1\n00:00:01,200 --> 00:00:04,000\nHello", ext)[0]["start"], 1.2
            )
        self.assertEqual(
            episodes(
                b'<rss><channel><item><title>One</title><enclosure url="ep.mp3"/></item></channel></rss>',
                "https://example.org/feed",
            )[0][1],
            "https://example.org/ep.mp3",
        )
        with self.assertRaises(ValueError):
            parse_transcript(b"broken", ".srt")

    def test_untimed_and_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = Engine(Store(Path(folder) / "library"), FakeModels())
            path = Path(folder) / "notes.txt"
            path.write_text("An example of dropout in the training phase.")

            def load():
                return import_one(
                    engine, path, "", 0, None, False, "Whisper", lambda *a, **kw: None
                )[0]

            rid = load()
            self.assertEqual(load(), rid)
            self.assertIsNone(engine.search("dropout", [rid], method="Keyword")[0][0]["start"])
            path.write_text("")
            with self.assertRaises(ValueError):
                load()
            self.assertEqual(len(engine.store.list()), 1)
            self.assertIsNone(engine.store.get(rid)["wav"])

    def test_migrate_rename_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "db")
            store.migrate()
            path = Path(tmp) / "notes.txt"
            path.write_text("An example definition of dropout.")
            rid, _ = import_one(
                Engine(store, FakeModels()),
                path,
                "",
                0,
                None,
                False,
                "Whisper",
                lambda *a, **kw: None,
            )
            store.rename(rid, "Renamed")
            self.assertEqual(store.get(rid)["title"], "Renamed")
            store.remove(rid)
            self.assertEqual(store.list(), [])

    @patch("find_the_moment.remote.urllib3.HTTPSConnectionPool")
    @patch("socket.getaddrinfo")
    def test_redirect_public_to_private_is_blocked(self, dns, pool):
        from find_the_moment.remote import fetch

        dns.side_effect = [[(0, 0, 0, 0, (host, 443))] for host in ["8.8.8.8", "127.0.0.1"]]
        response = pool.return_value.urlopen.return_value.__enter__.return_value
        response.status = 302
        response.headers = {"Location": "https://localhost/private"}
        with self.assertRaisesRegex(ValueError, "public"):
            fetch("https://example.org/audio", 1024)
        pool.assert_called_once()

    def test_legacy_and_transcript_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = Store(root / "legacy")
            with store.connect() as db:
                for table in ("events", "sources", "origins", "recommendations"):
                    db.execute(f"DROP TABLE {table}")
            archive = Path(store.backup())
            self.addCleanup(archive.unlink)
            restored = Store(root / "restored")
            restored.restore(archive)
            txt = root / "example.txt"
            txt.write_text("Native grasses help with runoff.")
            rid, _ = import_one(
                Engine(restored, FakeModels()),
                txt,
                "",
                0,
                None,
                False,
                "Whisper",
                lambda *a, **kw: None,
            )
            archive = Path(restored.backup())
            self.addCleanup(archive.unlink)
            copy = Store(root / "copy")
            copy.restore(archive)
            self.assertIsNone(copy.get(rid)["wav"])
            self.assertEqual(copy.load_index(rid)["segments"][0]["text"], txt.read_text())

    @patch("socket.getaddrinfo")
    def test_dual_stack_requires_all_public(self, dns):
        from find_the_moment.remote import resolve

        dns.return_value = [(0, 0, 0, 0, (ip, 443)) for ip in ("2606:4700:4700::1111", "1.1.1.1")]
        self.assertEqual(resolve("https://example.org")[1], "1.1.1.1")
        dns.return_value.append((0, 0, 0, 0, ("::1", 443)))
        with self.assertRaises(ValueError):
            resolve("https://example.org")

    @patch("find_the_moment.media.PublicYoutube.extract_info")
    def test_youtube_restriction_is_sanitized(self, extract):
        from yt_dlp.utils import DownloadError

        from find_the_moment.media import YoutubeUnavailable, youtube_info

        extract.side_effect = DownloadError("Sign in to confirm. sensitive details")
        with self.assertRaisesRegex(YoutubeUnavailable, "sign-in") as err:
            youtube_info("https://www.youtube.com/watch?v=abcdefghijk")
        self.assertNotIn("sensitive details", str(err.exception))

    @patch("socket.getaddrinfo")
    def test_episode_metadata_and_saved_interval(self, dns):
        from unittest.mock import Mock

        from find_the_moment.import_ui import preview_row
        from find_the_moment.importer import origin, podcast

        dns.return_value = [(0, 0, 0, 0, ("1.1.1.1", 443))]
        feed = "https://example.org/feed"
        data = b"""<rss xmlns:itunes="urn:test"><channel><title>Space</title>
          <itunes:author>Host</itunes:author><item><title>Gravity</title>
          <itunes:duration>02:35</itunes:duration><enclosure url="ep.mp3"/></item>
          </channel></rss>"""
        info = podcast(data, feed)
        store = Mock()
        self.assertEqual(preview_row(store, feed, info, "", "")[4], "Select an episode")
        store.lookup.assert_not_called()
        self.assertEqual(
            preview_row(store, feed, info, "0:04", "35", "0")[:5],
            ["Gravity", "Podcast", "Host", 155, "Saved"],
        )
        store.lookup.assert_called_once_with(origin("https://example.org/ep.mp3", 4, 35))
