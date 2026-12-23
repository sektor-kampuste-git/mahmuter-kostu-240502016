"""Okuma takibi ve yer imleri."""

import tempfile
import unittest
from pathlib import Path

from core.bookmarks import Bookmarks
from core.reading_tracker import ReadingTracker


class ReadingTrackerTest(unittest.TestCase):
    def test_remembers_last_paragraph_after_looking_away(self):
        tracker = ReadingTracker([20, 20], words_per_minute=180)
        for _ in range(20):
            tracker.update(1, 0.1)
        for _ in range(20):
            tracker.update(None, 0.1)
        self.assertIsNone(tracker.current)
        self.assertEqual(tracker.last_read, 1)

    def test_returning_three_times_needs_help(self):
        tracker = ReadingTracker([20, 20], words_per_minute=180)
        for _ in range(4):
            for index in (0, 1):
                for _ in range(5):
                    tracker.update(index, 0.1)
        self.assertEqual(tracker.stats[0].returns, 3)
        self.assertTrue(tracker.stats[0].needs_help)


class BookmarksTest(unittest.TestCase):
    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.path = Path(self._folder.name) / "yerler.json"

    def tearDown(self):
        self._folder.cleanup()

    def test_round_trip_and_removal(self):
        Bookmarks(self.path).set("Dolaşım Sistemi", 8, 5)
        self.assertEqual(Bookmarks(self.path).get("Dolaşım Sistemi", 8), 5)
        self.assertIsNone(Bookmarks(self.path).get("Dolaşım Sistemi", 9))  # metin değişmiş
        Bookmarks(self.path).set("Dolaşım Sistemi", 8, None)
        self.assertIsNone(Bookmarks(self.path).get("Dolaşım Sistemi", 8))

    def test_broken_file_is_ignored(self):
        self.path.write_text("bozuk", encoding="utf-8")
        self.assertIsNone(Bookmarks(self.path).get("x", 3))


if __name__ == "__main__":
    unittest.main()
