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


if __name__ == "__main__":
    unittest.main(verbosity=2)
