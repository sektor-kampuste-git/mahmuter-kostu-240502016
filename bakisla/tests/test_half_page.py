"""Akan sayfa: yarıların yenilenme sırası ve bölme çizgisinin yeri."""

import unittest

import numpy as np

from core.half_page import HalfPageFlow, ink_profile, quiet_row


def look(flow, position, seconds):
    """Belirli bir yere verilen süre bakar; kaç kez yarı yenilendiğini döndürür."""
    return sum(flow.update(position, 0.1) for _ in range(int(round(seconds * 10))))


class HalfPageFlowTest(unittest.TestCase):
    def test_reads_whole_piece_without_buttons(self):
        flow = HalfPageFlow(3)
        seen = []
        for _ in range(3):
            look(flow, 0.2, 5)
            seen.append(("üst", flow.upper))
            look(flow, 0.8, 5)
            seen.append(("alt", flow.lower))
        self.assertEqual(seen, [("üst", 0), ("alt", 0), ("üst", 1), ("alt", 1), ("üst", 2), ("alt", 2)])

    def test_visible_half_never_changes_under_the_reader(self):
        flow = HalfPageFlow(2)
        look(flow, 0.2, 5)
        look(flow, 0.8, 5)
        self.assertEqual((flow.upper, flow.lower), (1, 0))  # alt yarı okunurken yalnızca üst değişti
        look(flow, 0.2, 5)
        self.assertEqual((flow.upper, flow.lower), (1, 1))

    def test_quick_glances_change_nothing(self):
        flow = HalfPageFlow(2)
        look(flow, 0.2, 5)
        self.assertEqual(look(flow, 0.8, 1.0), 0)   # aşağı kısa bakış
        look(flow, 0.2, 1.0)
        self.assertEqual(look(flow, 0.8, 1.0), 0)   # önceki kısa bakışla toplanmaz

    def test_looking_down_before_reading_the_top_is_ignored(self):
        flow = HalfPageFlow(2)
        self.assertEqual(look(flow, 0.8, 10), 0)

    def test_looking_away_freezes_and_last_page_stays(self):
        flow = HalfPageFlow(2)
        look(flow, 0.2, 5)
        look(flow, None, 60)
        self.assertFalse(flow.is_split)
        flow.go_to(1)
        look(flow, 0.2, 5)
        look(flow, 0.8, 5)
        self.assertEqual((flow.upper, flow.lower), (1, 1))


class QuietRowTest(unittest.TestCase):
    def test_split_avoids_staff_lines(self):
        page = np.full((1000, 200), 255, dtype=np.uint8)
        page[470:530, :] = 0  # tam ortada bir dizek
        row = quiet_row([ink_profile(page)])
        self.assertGreaterEqual(min(abs(row - 470), abs(row - 530)), 10)  # dizeğe en az 10 piksel
        self.assertFalse(470 <= row < 530)

    def test_blank_page_splits_in_the_middle(self):
        page = np.full((1000, 200), 255, dtype=np.uint8)
        self.assertEqual(quiet_row([ink_profile(page), ink_profile(page)]), 500)


if __name__ == "__main__":
    unittest.main()
