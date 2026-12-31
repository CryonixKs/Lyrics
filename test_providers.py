"""Pruebas unitarias de los proveedores de letras; no requieren internet."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from providers.base import LyricsResult
from providers.lrclib import LRCLibProvider, parse_lrc
from providers.manager import LyricsProviderManager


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
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)


def track(duration=180):
    return SimpleNamespace(
        title="Example Song",
        artist="Example Artist",
        album="Example Album",
        duration=duration,
    )


class ParseLrcTests(unittest.TestCase):
    def test_parses_and_sorts_timestamps(self):
        self.assertEqual(
            parse_lrc("[00:02.50]Second\n[00:01.00]First"),
            [(1.0, "First"), (2.5, "Second")],
        )

    def test_empty_input_is_safe(self):
        self.assertEqual(parse_lrc(""), [])


class ProviderTests(unittest.TestCase):
    def test_exact_match_returns_synced_lyrics(self):
        session = FakeSession([
            FakeResponse(200, {
                "syncedLyrics": "[00:01.00]Hello",
                "duration": 180,
            }),
        ])
        with patch("providers.lrclib.requests.Session", return_value=session):
            result = LRCLibProvider().fetch(track())

        self.assertTrue(result.found)
        self.assertTrue(result.synced)
        self.assertEqual(result.lines, [(1.0, "Hello")])

    def test_search_falls_back_to_plain_lyrics(self):
        session = FakeSession([
            FakeResponse(404),
            FakeResponse(200, [{
                "plainLyrics": "First line\nSecond line",
                "duration": 180,
            }]),
        ])
        with patch("providers.lrclib.requests.Session", return_value=session):
            result = LRCLibProvider().fetch(track())

        self.assertTrue(result.found)
        self.assertFalse(result.synced)
        self.assertEqual(
            result.lines,
            [(0, "First line"), (0, "Second line")],
        )

    def test_rejects_results_from_a_different_version(self):
        session = FakeSession([
            FakeResponse(404),
            FakeResponse(200, [{
                "syncedLyrics": "[00:01.00]Wrong version",
                "duration": 240,
            }]),
        ])
        with patch("providers.lrclib.requests.Session", return_value=session):
            result = LRCLibProvider().fetch(track(duration=180))

        self.assertFalse(result.found)

    def test_invalid_track_is_not_sent_to_service(self):
        result = LRCLibProvider().fetch(
            SimpleNamespace(title="", artist="", album="", duration=0)
        )
        self.assertFalse(result.found)

    def test_http_errors_are_not_silently_ignored(self):
        session = FakeSession([
            FakeResponse(500),
        ])
        with patch("providers.lrclib.requests.Session", return_value=session):
            with self.assertRaises(RuntimeError):
                LRCLibProvider().fetch(track())


class ManagerTests(unittest.TestCase):
    def test_preserves_legacy_tuple_contract(self):
        provider = SimpleNamespace(
            name="Test",
            fetch=lambda _: LyricsResult(
                lines=[(1.0, "Hi")], synced=True, found=True
            ),
        )
        manager = LyricsProviderManager([provider])
        self.assertEqual(manager.fetch(track()), ([(1.0, "Hi")], True, ""))

    def test_empty_provider_list_stays_empty(self):
        manager = LyricsProviderManager([])
        self.assertEqual(manager.available_providers(), ["Auto"])
        self.assertEqual(
            manager.fetch(track()),
            ([], False, "No encontré la letra de esta canción"),
        )

    def test_priority_reorders_providers(self):
        first = SimpleNamespace(name="First", fetch=lambda _: None)
        second = SimpleNamespace(name="Second", fetch=lambda _: None)
        manager = LyricsProviderManager([first, second])
        manager.set_priority(["Second", "First"])
        self.assertEqual(
            manager.available_providers(),
            ["Auto", "Second", "First"],
        )

    def test_manual_selection_keeps_automatic_fallback(self):
        first = SimpleNamespace(name="First", fetch=lambda _: LyricsResult(found=False))
        second = SimpleNamespace(name="Second", fetch=lambda _: LyricsResult(
            lines=[(0.0, "Fallback")], found=True
        ))
        manager = LyricsProviderManager([first, second])
        manager.select("First")
        result = manager.fetch_result(track())
        self.assertEqual(result.provider, "Second")
        self.assertEqual(manager.last_attempts, ["First", "Second"])

    def test_successful_results_are_cached(self):
        calls = {"count": 0}
        def fetch(_):
            calls["count"] += 1
            return LyricsResult(lines=[(0.0, "Cached")], found=True)
        provider = SimpleNamespace(name="Cache", fetch=fetch)
        manager = LyricsProviderManager([provider])
        manager.fetch_result(track())
        manager.fetch_result(track())
        self.assertEqual(calls["count"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
