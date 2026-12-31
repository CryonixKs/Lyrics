"""Offline tests for provider fallback and translation."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from providers.base import LyricsResult
from providers.manager import LyricsProviderManager
from providers.translator import MyMemoryTranslator


class FakeProvider:
    def __init__(self, name, result=None, error=None):
        self.name, self.result, self.error = name, result, error
    def fetch(self, track):
        if self.error:
            raise self.error
        return self.result or LyricsResult(found=False, provider=self.name)


class MultiProviderTests(unittest.TestCase):
    def test_falls_back_when_first_provider_has_no_lyrics(self):
        manager = LyricsProviderManager([
            FakeProvider("First"),
            FakeProvider("Second", LyricsResult(
                lines=[(1.0, "Found")], synced=True, found=True
            )),
        ])
        result = manager.fetch_result(SimpleNamespace())
        self.assertEqual(result.provider, "Second")
        self.assertEqual(result.lines, [(1.0, "Found")])

    def test_manual_provider_is_tried_first_then_fallback(self):
        manager = LyricsProviderManager([
            FakeProvider("A"),
            FakeProvider("B", LyricsResult(found=True, lines=[(0, "B")]))
        ])
        manager.select("B")
        self.assertEqual(manager.fetch_result(SimpleNamespace()).provider, "B")

    def test_unknown_manual_provider_is_rejected(self):
        manager = LyricsProviderManager([])
        with self.assertRaises(ValueError):
            manager.select("Missing")

    def test_provider_errors_do_not_stop_fallback(self):
        manager = LyricsProviderManager([
            FakeProvider("Broken", error=RuntimeError("offline")),
            FakeProvider("Working", LyricsResult(found=True, lines=[(0, "ok")]))
        ])
        self.assertEqual(manager.fetch_result(SimpleNamespace()).provider, "Working")


class TranslationTests(unittest.TestCase):
    @patch("providers.translator.requests.get")
    def test_translation_keeps_line_timestamp(self, get):
        response = SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"responseData": {"translatedText": "Hola"}}
        )
        get.return_value = response
        translated = MyMemoryTranslator().translate_lines([(2.5, "Hello")])
        self.assertEqual(translated, [(2.5, "Hola")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
