import unittest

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
    def test_system_stats_have_valid_cpu_and_memory_values(self):
        stats = self.api.get_system_stats()
        self.assertTrue(stats["available"])
        self.assertGreaterEqual(stats["cpu_percent"], 0)
        self.assertLessEqual(stats["cpu_percent"], 100)
        self.assertGreaterEqual(stats["ram_percent"], 0)
        self.assertLessEqual(stats["ram_percent"], 100)
        self.assertGreater(stats["ram_total_gb"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
