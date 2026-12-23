"""Göz molası: ekrana bakma süresi ve göz kırpma sıklığı."""

import unittest

from core.eye_health import EyeHealth


class EyeHealthTest(unittest.TestCase):
    def test_only_looking_time_counts(self):
        health = EyeHealth(break_minutes=1)
        for _ in range(59):
            health.update(1.0, True)
        health.update(10.0, False)  # kısa uzaklaşma süreyi ne ilerletir ne sıfırlar
        self.assertFalse(health.break_due)
        health.update(1.0, True)
        self.assertTrue(health.break_due)

    def test_twenty_seconds_away_counts_as_break(self):
        health = EyeHealth(break_minutes=1)
        health.update(70.0, True)
        for _ in range(20):
            health.update(1.0, False)
        self.assertFalse(health.break_due)

    def test_blink_rate(self):
        health = EyeHealth()
        self.assertIsNone(health.blink_rate)
        for second in range(120):
            health.update(1.0, True)
            if second % 5 == 0:
                health.add_blink()
        self.assertAlmostEqual(health.blink_rate, 12.0)
        self.assertIn("dakikada 12", health.summary())


if __name__ == "__main__":
    unittest.main()
