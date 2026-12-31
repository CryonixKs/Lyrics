"""Offline tests for LyricsPlus V2 responses and mirror fallback."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from providers.lyricsplus import LyricsPlusProvider


class FakeResponse:
    def __init__(self, payload=None, status=200):
        self._payload = payload or {}
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))


class LyricsPlusTests(unittest.TestCase):
    def test_word_payload_preserves_syllabus_timing(self):
        payload = {
            "type": "Word",
            "metadata": {"source": "Apple"},
            "lyrics": [{
                "time": 19764, "duration": 2136, "text": "When you were here before",
                "syllabus": [
                    {"time": 19764, "duration": 341, "text": "When "},
                    {"time": 20105, "duration": 221, "text": "you were "},
                ],
            }],
        }
        lines, parts, level = LyricsPlusProvider.parse_payload(payload)
        self.assertEqual(lines, [(19.764, "When you were here before")])
        self.assertEqual(parts[0], [(19.764, 0.341, "When "), (20.105, 0.221, "you were ")])
        self.assertEqual(level, "word")

    def test_line_payload_is_supported(self):
        payload = {"type": "Line", "lyrics": [
            {"time": 160, "duration": 4970, "text": "Hello"}
        ]}
        self.assertEqual(
            LyricsPlusProvider.parse_payload(payload),
            ([(0.16, "Hello")], [[]], "line"),
        )

    def test_invalid_payload_is_ignored(self):
        for payload in ({}, {"type": "None"}, {"type": "Word", "lyrics": []}):
            self.assertEqual(LyricsPlusProvider.parse_payload(payload), ([], [], "none"))

    def test_falls_back_to_next_mirror(self):
        session = Mock()
        session.get.side_effect = [
            FakeResponse(status=503),
            FakeResponse({"type": "Line", "lyrics": [
                {"time": 1000, "duration": 2000, "text": "Found"}
            ]}),
        ]
        provider = LyricsPlusProvider(
            base_urls=["https://mirror-one.test/", "https://mirror-two.test"],
            session=session,
        )
        result = provider.fetch(SimpleNamespace(
            title="Song", artist="Artist", album="Album", duration=180
        ))
        self.assertTrue(result.found)
        self.assertEqual(result.lines, [(1.0, "Found")])
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(session.get.call_args_list[0].args[0],
                         "https://mirror-two.test/v2/lyrics/get")

    def test_invalid_track_metadata_does_not_call_network(self):
        session = Mock()
        result = LyricsPlusProvider(session=session).fetch(
            SimpleNamespace(title="", artist="Artist")
        )
        self.assertFalse(result.found)
        session.get.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
