"""Göz kapatma hareketleri: süreye göre kırpma, seçme ve duraklatma."""

import unittest

from core.eye_gestures import BLINK, PAUSE, SELECT, EyeClosureDetector, LidMonitor

FRAME = 1 / 15  # gerçek kameradaki kare aralığı


def close_for(detector, seconds, steady=True, start=10.0):
    """Gözleri verilen süre kapalı tutup açar; oluşan hareketleri döndürür."""
    events, now = [], start
    while now < start + seconds:
        events.append(detector.update(True, now, steady))
        now += FRAME
    events.append(detector.update(False, start + seconds, steady))
    return [e for e in events if e is not None]


class EyeClosureTest(unittest.TestCase):
    def test_natural_blink(self):
        self.assertEqual(close_for(EyeClosureDetector(), 0.2), [BLINK])

    def test_short_deliberate_closure_selects(self):
        self.assertEqual(close_for(EyeClosureDetector(), 0.9), [SELECT])

    def test_long_closure_pauses_once_while_still_closed(self):
        self.assertEqual(close_for(EyeClosureDetector(), 4.0), [PAUSE])

    def test_between_select_and_pause_does_nothing(self):
        self.assertEqual(close_for(EyeClosureDetector(), 1.8), [])

    def test_looking_down_is_not_a_gesture(self):
        self.assertEqual(close_for(EyeClosureDetector(), 0.9, steady=False), [])
        self.assertEqual(close_for(EyeClosureDetector(), 4.0, steady=False), [])

    def test_squinting_is_not_a_gesture(self):
        detector = EyeClosureDetector()
        for frame in range(40):
            self.assertIsNone(detector.update(True, frame * FRAME, full=False))
        self.assertIsNone(detector.update(False, 40 * FRAME))

    def test_face_loss_cancels_closure(self):
        detector = EyeClosureDetector()
        detector.update(True, 0.0)
        detector.cancel()
        self.assertIsNone(detector.update(False, 1.0))


class LidMonitorTest(unittest.TestCase):
    def setUp(self):
        self.lids = LidMonitor()
        self.now = 0.0
        self.feed(0.36, 30)

    def feed(self, openness, frames, closed=False):
        """Aynı açıklıkta kareler gönderir; son karenin sonucunu döndürür."""
        result = False
        for _ in range(frames):
            self.now += FRAME
            result = self.lids.is_lowered(openness, closed, self.now)
        return result

    def test_half_closed_frame_is_caught(self):
        self.assertTrue(self.feed(0.19, 1))    # sabit 0.10 eşiği bunu "açık" sayardı
        self.assertFalse(self.feed(0.36, 1))

    def test_looking_at_the_bottom_of_the_screen_is_open(self):
        self.assertFalse(self.feed(0.27, 10))

    def test_adapts_when_openness_changes_for_good(self):
        self.assertTrue(self.feed(0.20, 30))
        self.assertFalse(self.feed(0.20, 60))

    def test_long_closure_never_becomes_normal(self):
        self.assertTrue(self.feed(0.05, 150, closed=True))


if __name__ == "__main__":
    unittest.main()
