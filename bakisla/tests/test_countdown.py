"""Mutfak zamanlayıcıları."""

import unittest

from core.countdown import CountdownTimer, TimerBoard


class TimerBoardTest(unittest.TestCase):
    def test_parallel_timers(self):
        board = TimerBoard(limit=2)
        self.assertTrue(board.start(60, "Adım 1", ("Çorba", 1), now=0.0))
        self.assertTrue(board.start(30, "Adım 4", ("Çorba", 4), now=0.0))
        self.assertFalse(board.start(10, "Adım 5", ("Çorba", 5), now=0.0))   # yer yok
        self.assertEqual([t.label for t in board.update(31.0)], ["Adım 4"])
        self.assertEqual(board.update(32.0), [])                             # bir kez haber verir
        self.assertEqual(board.finished().label, "Adım 4")
        board.remove(board.finished())
        self.assertIsNone(board.finished())
        self.assertEqual(board.find(("Çorba", 1)).state, CountdownTimer.RUNNING)

    def test_same_step_cannot_start_twice(self):
        board = TimerBoard()
        board.start(60, "Adım 1", ("Çorba", 1), now=0.0)
        self.assertFalse(board.start(60, "Adım 1", ("Çorba", 1), now=0.0))


if __name__ == "__main__":
    unittest.main()
