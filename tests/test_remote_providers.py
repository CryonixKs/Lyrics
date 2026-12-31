"""Offline tests for the documented TTML and remote provider adapters."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from providers.remote import BetterLyricsKugouProvider, BetterLyricsProvider
from providers.ttml import parse_ttml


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
