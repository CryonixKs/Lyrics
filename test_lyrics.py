"""Dependency-free feature tests. Run with: python test_lyrics.py"""
import unittest
from datetime import date, datetime
from pathlib import Path

from lyrics_features import (
    effective_theme,
    format_clock,
    frame_interval_ms,
    get_greeting,
    get_welcome_message,
    is_christmas_day,
    theme_accent,
)


class GreetingTests(unittest.TestCase):
    def test_greeting_time_ranges(self):
        self.assertEqual(get_greeting(5), "Buenos días")
        self.assertEqual(get_greeting(11), "Buenos días")
        self.assertEqual(get_greeting(12), "Buenas tardes")
        self.assertEqual(get_greeting(18), "Buenas tardes")
        self.assertEqual(get_greeting(19), "Buenas noches")
        self.assertEqual(get_greeting(4), "Buenas noches")

    def test_welcome_copy_is_not_empty(self):
        for hour in (8, 14, 22):
            self.assertTrue(get_welcome_message(hour).strip())

    def test_invalid_hour_is_rejected(self):
        with self.assertRaises(ValueError):
            get_greeting(24)


class SeasonalThemeTests(unittest.TestCase):
    def test_christmas_theme_runs_december_24_through_january_1(self):
        for day in (
            date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 31),
            date(2027, 1, 1),
        ):
            with self.subTest(day=day):
                self.assertTrue(is_christmas_day(day))
        for day in (date(2026, 12, 23), date(2027, 1, 2), date(2027, 2, 1)):
            with self.subTest(day=day):
                self.assertFalse(is_christmas_day(day))

    def test_selected_theme_is_restored_outside_christmas(self):
        self.assertEqual(effective_theme("Sakura", date(2026, 12, 24)), "Christmas")
        self.assertEqual(effective_theme("Sakura", date(2027, 1, 1)), "Christmas")
        self.assertEqual(effective_theme("Sakura", date(2027, 1, 2)), "Sakura")

    def test_christmas_accent_is_valid_hex(self):
        self.assertRegex(theme_accent("Christmas"), r"^#[0-9a-fA-F]{6}$")


class ClockAndPerformanceTests(unittest.TestCase):
    def test_clock_uses_local_24_hour_format(self):
        self.assertEqual(format_clock(datetime(2026, 12, 24, 7, 5)), "07:05")
        self.assertEqual(format_clock(datetime(2026, 12, 24, 19, 42)), "19:42")

    def test_animation_frame_rate_can_be_reduced(self):
        self.assertEqual(frame_interval_ms(True), 33)
        self.assertEqual(frame_interval_ms(False), 66)


class ApplicationWiringTests(unittest.TestCase):
    def test_requested_features_are_connected_to_the_app(self):
        source = Path(__file__).with_name("Lyrics.py").read_text(encoding="utf-8")
        for marker in (
            "format_clock()",
            "get_greeting()",
            "get_welcome_message()",
            "self.paint_ambient_animation",
            "def paint_competitive",
            "def refresh_seasonal_theme",
            "frame_interval_ms(self.settings.get",
            '"ambient_animation": True',
            'if self.settings.get("visualizer_enabled", True):\n                self.switch_audio_capture(bool(value))',
            'def christmas_theme_active',
            '"christmas_preview": False',
            '"Probar tema navideño"',
            'duration = 6.5',
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
