import unittest
from unittest.mock import patch

from labs.app import APP_NAME, APP_VERSION, LyricsLabsAPI, psutil


class LyricsLabsAPITests(unittest.TestCase):
    def setUp(self):
        self.api = LyricsLabsAPI()

    def test_app_info_identifies_experimental_build(self):
        info = self.api.get_app_info()
        self.assertEqual(info["name"], APP_NAME)
        self.assertEqual(info["version"], APP_VERSION)
        self.assertEqual(info["channel"], "experimental")

    @unittest.skipIf(psutil is None, "psutil is optional")
    def test_system_stats_have_valid_separate_cpu_and_ram_values(self):
        stats = self.api.get_system_stats()
        self.assertTrue(stats["available"])
        for key in ("cpu_system_percent", "cpu_process_percent", "ram_system_percent", "ram_process_percent"):
            self.assertGreaterEqual(stats[key], 0, key)
        self.assertLessEqual(stats["cpu_system_percent"], 100)
        self.assertLessEqual(stats["ram_system_percent"], 100)
        self.assertGreater(stats["ram_system_total_gb"], 0)
        self.assertGreaterEqual(stats["ram_process_mb"], 0)

    @unittest.skipIf(psutil is None, "psutil is optional")
    def test_cpu_sample_is_primed_on_api_initialization(self):
        with patch.object(psutil, "cpu_percent", return_value=0.5) as system_cpu:
            api = LyricsLabsAPI()
            self.assertIsNotNone(api._process)
            system_cpu.assert_called_once_with(interval=None)


class CanvasFrameOptimizationTests(unittest.TestCase):
    def test_canvas_frames_are_throttled_and_not_deep_copied(self):
        import ast
        import pathlib
        import time

        source_path = pathlib.Path(__file__).resolve().parents[1] / "Lyrics.py"
        source = source_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        method = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "on_canvas_frame":
                method = node
                break
        self.assertIsNotNone(method, "Lyrics.on_canvas_frame must exist")

        isolated = ast.Module(body=[method], type_ignores=[])
        ast.fix_missing_locations(isolated)
        namespace = {"time": time}
        exec(compile(isolated, str(source_path), "exec"), namespace)
        on_canvas_frame = namespace["on_canvas_frame"]

        class FakeImage:
            def __init__(self):
                self.copy_called = False

            def isNull(self):
                return False

            def copy(self):
                self.copy_called = True
                raise AssertionError("The frame should not be deep-copied")

        class FakeFrame:
            def __init__(self):
                self.image = FakeImage()
                self.conversions = 0

            def toImage(self):
                self.conversions += 1
                return self.image

        class FakeWindow:
            pass

        window = FakeWindow()
        first = FakeFrame()
        second = FakeFrame()
        third = FakeFrame()

        with patch("time.monotonic", side_effect=[1.0, 1.01, 1.04]):
            on_canvas_frame(window, first)
            on_canvas_frame(window, second)
            on_canvas_frame(window, third)

        self.assertIs(window.canvas_frame, first.image)
        self.assertIs(window.canvas_frame, third.image)
        self.assertEqual(first.conversions, 1)
        self.assertEqual(second.conversions, 0, "Intermediate frame should be skipped")
        self.assertEqual(third.conversions, 1)
        self.assertFalse(first.image.copy_called)
        self.assertFalse(third.image.copy_called)


if __name__ == "__main__":
    unittest.main(verbosity=2)
