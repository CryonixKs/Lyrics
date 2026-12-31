"""Offline tests for the documented TTML and remote provider adapters."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from providers.bini import BiniLyricsProvider
from providers.remote import BetterLyricsKugouProvider, BetterLyricsProvider
from providers.ttml import parse_ttml, parse_ttml_detailed
from providers.qrc import parse_qrc_detailed
from providers.qrc import parse_qrc_detailed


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
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self.payload = payload or {}
    def json(self):
        return self.payload
    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class TTMLParserTests(unittest.TestCase):
    def test_parses_paragraph_start_and_combines_spans(self):
        self.assertEqual(parse_ttml(TTML), [(1.0, "Hello world")])
        lines, parts, level = parse_ttml_detailed(TTML)
        self.assertEqual(level, "syllable")
        self.assertEqual(parts[0], [(1.0, 1.0, "Hello "), (2.0, 1.0, "world")])
        lines, parts, level = parse_ttml_detailed(TTML)
        self.assertEqual(level, "syllable")
        self.assertEqual(parts[0], [(1.0, 1.0, "Hello "), (2.0, 1.0, "world")])

    def test_rejects_malformed_or_oversized_xml(self):
        self.assertEqual(parse_ttml("<broken"), [])
        self.assertEqual(parse_ttml("x" * 2_000_001), [])


class RemoteProviderTests(unittest.TestCase):
    @patch("providers.remote.requests.get")
    def test_betterlyrics_reads_ttml(self, get):
        get.return_value = Response(payload={"ttml": TTML})
        result = BetterLyricsProvider().fetch(TRACK)
        self.assertTrue(result.found)
        self.assertTrue(result.synced)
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
        self.assertEqual(
            result.lines, [(1.0, "First line"), (3.5, "Second line")]
        )


class QRCParserTests(unittest.TestCase):
    def test_parses_qq_word_timed_line(self):
        from providers.remote import parse_qrc
        qrc = """<QrcInfos><LyricInfo><Lyric_1 LyricContent="[ti:Song]
[ar:Artist]
[1000,900]Hello (1000,300)world(1300,600)
"/></LyricInfo></QrcInfos>"""
        self.assertEqual(parse_qrc(qrc, "Song", "Artist"), [(1.0, "Hello world")])
        lines, parts = parse_qrc_detailed(qrc, "Song", "Artist")
        self.assertEqual(lines, [(1.0, "Hello world")])
        self.assertEqual(parts[0], [(2.0, 0.3, "Hello "), (2.3, 0.6, "world")])
        lines, parts = parse_qrc_detailed(qrc, "Song", "Artist")
        self.assertEqual(lines, [(1.0, "Hello world")])
        self.assertEqual(parts[0], [(2.0, 0.3, "Hello "), (2.3, 0.6, "world")])



class BiniLyricsTests(unittest.TestCase):
    @patch("providers.bini.requests.get")
    def test_bini_search_then_downloads_ttml(self, get):
        search = Response(payload={"results": [{"lyricsUrl": "https://example.test/lyrics.ttml"}]})
        lyric = SimpleNamespace(status_code=200, text=TTML, raise_for_status=lambda: None)
        get.side_effect = [search, lyric]
        result = BiniLyricsProvider().fetch(TRACK)
        self.assertTrue(result.found)
        self.assertEqual(result.provider, "BiniLyrics")
        self.assertEqual(result.lines, [(1.0, "Hello world")])
        self.assertEqual(get.call_count, 2)

if __name__ == "__main__":
    unittest.main(verbosity=2)
