"""Dependency-free feature tests. Run with: python test_lyrics.py"""
import io
import stat
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path

from LyricsUpdater import validate_archive

from lyrics_features import (
    effective_theme,
    format_clock,
    frame_interval_ms,
    get_greeting,
    get_welcome_message,
    is_christmas_day,
    theme_accent,
    valid_update_download_url,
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
            'duration = 6.5',
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)
        self.assertNotIn("christmas_preview", source)
        self.assertNotIn("Probar tema navideño", source)
        self.assertIn("El tema navideño se activa automáticamente", source)




class UpdateUrlValidationTests(unittest.TestCase):
    def test_accepts_official_versioned_release_asset(self):
        self.assertTrue(valid_update_download_url(
            "1.0.5",
            "https://github.com/CryonixKs/Lyrics/releases/download/1.0.5/Lyrics-1.0.5-Windows.zip",
        ))

    def test_rejects_non_github_hosts(self):
        self.assertFalse(valid_update_download_url(
            "1.0.5",
            "https://example.com/CryonixKs/Lyrics/releases/download/1.0.5/Lyrics-1.0.5-Windows.zip",
        ))

    def test_rejects_wrong_repository_or_asset(self):
        self.assertFalse(valid_update_download_url(
            "1.0.5",
            "https://github.com/other/repo/releases/download/1.0.5/Lyrics-1.0.5-Windows.zip",
        ))

    def test_rejects_version_path_mismatch_and_query_strings(self):
        self.assertFalse(valid_update_download_url(
            "1.0.5",
            "https://github.com/CryonixKs/Lyrics/releases/download/1.0.4/Lyrics-1.0.4-Windows.zip",
        ))
        self.assertFalse(valid_update_download_url(
            "1.0.5",
            "https://github.com/CryonixKs/Lyrics/releases/download/1.0.5/Lyrics-1.0.5-Windows.zip?mirror=1",
        ))


class UpdaterArchiveTests(unittest.TestCase):
    def make_archive(self, entries):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name, data, mode in entries:
                info = zipfile.ZipInfo(name)
                if mode is not None:
                    info.create_system = 3
                    info.external_attr = mode << 16
                archive.writestr(info, data)
        buffer.seek(0)
        return zipfile.ZipFile(buffer, "r")

    def test_accepts_valid_root_installation(self):
        with self.make_archive([
            ("Lyrics.exe", b"exe", None),
            ("_internal/base_library.zip", b"runtime", None),
        ]) as archive:
            self.assertTrue(validate_archive(archive))

    def test_accepts_valid_nested_installation(self):
        with self.make_archive([
            ("Lyrics/Lyrics.exe", b"exe", None),
            ("Lyrics/_internal/base_library.zip", b"runtime", None),
        ]) as archive:
            self.assertTrue(validate_archive(archive))

    def test_rejects_parent_directory_traversal(self):
        with self.make_archive([
            ("Lyrics.exe", b"exe", None),
            ("_internal/runtime", b"runtime", None),
            ("../outside.txt", b"bad", None),
        ]) as archive:
            with self.assertRaises(ValueError):
                validate_archive(archive)

    def test_rejects_windows_style_traversal(self):
        with self.make_archive([
            ("Lyrics.exe", b"exe", None),
            ("_internal/runtime", b"runtime", None),
            (r"..\\outside.txt", b"bad", None),
        ]) as archive:
            with self.assertRaises(ValueError):
                validate_archive(archive)

    def test_rejects_symbolic_links(self):
        symlink_mode = stat.S_IFLNK | 0o777
        with self.make_archive([
            ("Lyrics.exe", b"exe", None),
            ("_internal/runtime", b"runtime", None),
            ("_internal/link", b"target", symlink_mode),
        ]) as archive:
            with self.assertRaises(ValueError):
                validate_archive(archive)

    def test_rejects_archive_without_required_application(self):
        with self.make_archive([
            ("readme.txt", b"not an app", None),
        ]) as archive:
            with self.assertRaises(ValueError):
                validate_archive(archive)

    def test_rejects_empty_internal_directory(self):
        with self.make_archive([
            ("Lyrics.exe", b"exe", None),
            ("_internal/", b"", None),
        ]) as archive:
            with self.assertRaises(ValueError):
                validate_archive(archive)



if __name__ == "__main__":
    unittest.main(verbosity=2)
