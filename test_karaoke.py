"""Tests for Lyricsfile parsing and LRCLIB word-sync selection."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from providers.lyricsfile import parse_lyricsfile
from providers.lrclib import LRCLibProvider


SAMPLE = """version: "1.0"
metadata:
  title: Example Song
  artist: Example Artist
lines:
  - text: "Hello world"
    start_ms: 1200
    end_ms: 2800
    words:
      - text: "Hello "
        start_ms: 1200
        end_ms: 1900
      - text: "world"
        start_ms: 1900
        end_ms: 2800
"""


class LyricsfileParserTests(unittest.TestCase):
    def test_parses_word_timings_in_seconds_and_preserves_spaces(self):
        lines, words = parse_lyricsfile(SAMPLE)
        self.assertEqual(lines, [(1.2, "Hello world")])
        self.assertEqual(words, [[
            ("Hello ", 1.2, 1.9),
            ("world", 1.9, 2.8),
        ]])

    def test_unknown_version_is_ignored(self):
        lines, words = parse_lyricsfile(SAMPLE.replace('"1.0"', '"2.0"'))
        self.assertEqual((lines, words), ([], []))

    def test_empty_and_non_string_sources_are_safe(self):
        self.assertEqual(parse_lyricsfile(""), ([], []))
        self.assertEqual(parse_lyricsfile(None), ([], []))

    def test_malformed_yaml_is_reported_as_value_error(self):
        with self.assertRaises(ValueError):
            parse_lyricsfile("version: [broken")

    def test_rejects_negative_and_boolean_timestamps(self):
        invalid = SAMPLE.replace("start_ms: 1200", "start_ms: true", 1)
        lines, words = parse_lyricsfile(invalid)
        self.assertEqual((lines, words), ([], []))

    def test_document_size_is_bounded(self):
        with self.assertRaises(ValueError):
            parse_lyricsfile(" " * 1_000_001)


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = payload

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, *args, **kwargs):
        return self.responses.pop(0)


class LRCLibWordSyncTests(unittest.TestCase):
    def test_prefers_word_synced_lyricsfile(self):
        record = {
            "hasWordSync": True,
            "lyricsfile": SAMPLE,
            "syncedLyrics": "[00:01.20]Hello world",
            "duration": 180,
        }
        session = FakeSession([FakeResponse(200, record)])
        track = SimpleNamespace(
            title="Example Song", artist="Example Artist",
            album="Example Album", duration=180,
        )
        with patch("providers.lrclib.requests.Session", return_value=session):
            result = LRCLibProvider().fetch(track)

        self.assertTrue(result.found)
        self.assertTrue(result.synced)
        self.assertEqual(result.word_lines[0][0][0], "Hello ")
        self.assertEqual(result.lines, [(1.2, "Hello world")])

    def test_uses_existing_lrc_when_word_sync_is_unavailable(self):
        record = {
            "hasWordSync": False,
            "syncedLyrics": "[00:01.20]Hello world",
            "duration": 180,
        }
        session = FakeSession([FakeResponse(200, record)])
        track = SimpleNamespace(
            title="Example Song", artist="Example Artist",
            album="Example Album", duration=180,
        )
        with patch("providers.lrclib.requests.Session", return_value=session):
            result = LRCLibProvider().fetch(track)

        self.assertTrue(result.synced)
        self.assertEqual(result.lines, [(1.2, "Hello world")])
        self.assertEqual(result.word_lines, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
