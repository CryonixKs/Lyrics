"""Offline tests for remote lyrics providers and timed lyric parsers."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from providers.bini import BiniLyricsProvider
from providers.qrc import parse_qrc_detailed
from providers.remote import (
    BetterLyricsKugouProvider, BetterLyricsPortatoProvider, BetterLyricsProvider,
    parse_qrc,
)
from providers.ttml import parse_ttml, parse_ttml_detailed


TRACK = SimpleNamespace(
    title="Example Song", artist="Example Artist",
    album="Example Album", duration=180,
)

TTML = """<?xml version="1.0"?>
<tt xmlns="http://www.w3.org/ns/ttml">
  <body><div>
    <p begin="00:00:01.000" end="00:00:03.000">
      <span begin="00:00:01.000" end="00:00:02.000">Hello </span>
      <span begin="00:00:02.000" end="00:00:03.000">world</span>
    </p>
  </div></body>
</tt>"""


class Response:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code = status
        self.payload = payload or {}
        self.text = text

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class ParserTests(unittest.TestCase):
    def test_ttml_preserves_syllable_timing(self):
        self.assertEqual(parse_ttml(TTML), [(1.0, "Hello world")])
        lines, parts, level = parse_ttml_detailed(TTML)
        self.assertEqual(lines, [(1.0, "Hello world")])
        self.assertEqual(level, "syllable")
        self.assertEqual(parts[0], [(1.0, 1.0, "Hello "), (2.0, 1.0, "world")])

    def test_ttml_rejects_malformed_or_oversized_xml(self):
        self.assertEqual(parse_ttml("<broken"), [])
        self.assertEqual(parse_ttml("x" * 2_000_001), [])

    def test_qrc_preserves_word_timing(self):
        qrc = """<QrcInfos><LyricInfo><Lyric_1 LyricContent="[ti:Song]
[ar:Artist]
[1000,900]Hello (1000,300)world(1300,600)
"/></LyricInfo></QrcInfos>"""
        self.assertEqual(parse_qrc(qrc, "Song", "Artist"), [(1.0, "Hello world")])
        lines, parts = parse_qrc_detailed(qrc, "Song", "Artist")
        self.assertEqual(lines, [(1.0, "Hello world")])
        self.assertEqual(parts[0], [(2.0, 0.3, "Hello "), (2.3, 0.6, "world")])


class RemoteProviderTests(unittest.TestCase):
    @patch("providers.remote.requests.get")
    def test_betterlyrics_reads_ttml(self, get):
        get.return_value = Response(payload={"ttml": TTML})
        result = BetterLyricsProvider().fetch(TRACK)
        self.assertTrue(result.found)
        self.assertTrue(result.synced)
        self.assertEqual(result.sync_level, "syllable")
        self.assertEqual(result.lines, [(1.0, "Hello world")])
        self.assertIn("/getLyrics", get.call_args.args[0])

    @patch("providers.remote.requests.get")
    def test_betterlyrics_404_is_a_miss(self, get):
        get.return_value = Response(status=404)
        self.assertFalse(BetterLyricsProvider().fetch(TRACK).found)

    @patch("providers.remote.requests.get")
    def test_kugou_provider_parses_lrc(self, get):
        get.return_value = Response(payload={
            "lyrics": "[00:01.00]First line\n[00:03.50]Second line"
        })
        result = BetterLyricsKugouProvider().fetch(TRACK)
        self.assertTrue(result.found)
        self.assertTrue(result.synced)
        self.assertEqual(result.lines, [(1.0, "First line"), (3.5, "Second line")])

    @patch("providers.remote.requests.get")
    def test_portato_provider_keeps_word_parts(self, get):
        qrc = """<QrcInfos><LyricInfo><Lyric_1 LyricContent="[1000,900]Hello (1000,300)world(1300,600)
"/></LyricInfo></QrcInfos>"""
        get.return_value = Response(payload={"lyrics": qrc})
        result = BetterLyricsPortatoProvider().fetch(TRACK)
        self.assertTrue(result.found)
        self.assertEqual(result.sync_level, "word")
        self.assertEqual(len(result.parts[0]), 2)

    @patch("providers.bini.requests.get")
    def test_bini_search_then_downloads_ttml(self, get):
        search = Response(payload={"results": [
            {"lyricsUrl": "https://example.test/lyrics.ttml"}
        ]})
        lyric = Response(text=TTML)
        get.side_effect = [search, lyric]
        result = BiniLyricsProvider().fetch(TRACK)
        self.assertTrue(result.found)
        self.assertEqual(result.provider, "BiniLyrics")
        self.assertEqual(result.lines, [(1.0, "Hello world")])
        self.assertEqual(get.call_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
