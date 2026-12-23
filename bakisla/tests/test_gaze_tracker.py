"""Göz örneklerinden bakış noktasına: göz kapatma hareketleri gerçek akışta (sahte kamerayla)."""

import unittest
from unittest import mock

import numpy as np

from core import gaze_tracker
from core.eye_gestures import PAUSE, SELECT
from core.eye_tracker import EyeSample
from core.gaze_tracker import GazeTracker
from core.pose_monitor import PoseReference
from core.smoothing import GazeSmoother


class FakeCamera:
    """latest_sample() ile test tarafından hazırlanan örneği verir."""

    sample = None

    def latest_sample(self):
        return self.sample


class FakeMapper:
    """İris değerini doğrudan ekran koordinatı sayan eşleme."""

    is_ready = True

    def predict(self, row):
        return float(row[0]), float(row[1])


class GestureFlowTest(unittest.TestCase):
    def setUp(self):
        self.camera = FakeCamera()
        self.tracker = GazeTracker(self.camera, FakeMapper(), GazeSmoother(alpha=0.5), (1920, 1080))
        self.tracker.pose.set_reference(PoseReference(0.0, 0.0, 0.0, 0.0, 100.0))
        self.now, self.frame = 100.0, 0

    def feed(self, seconds, point=(500, 400), closed=False, pitch=0.0, yaw=0.0):
        """Verilen süre boyunca 15 kare/sn hızında örnek gönderir; son durumu döndürür."""
        state = None
        for _ in range(int(round(seconds * 15))):
            self.frame += 1
            self.now += 1 / 15
            self.camera.sample = EyeSample(
                frame_id=self.frame, timestamp=self.now, face_found=True, eyes_open=not closed,
                both_closed=closed, features=np.array(point, dtype=float),
                head=np.array([yaw, pitch, 0.0, 0.0]), eye_distance_px=100.0)
            with mock.patch.object(gaze_tracker.time, "monotonic", return_value=self.now):
                state = self.tracker.update()
        return state

    def gestures(self):
        """Biriken hareketlerin tamamı."""
        found = []
        while (gesture := self.tracker.consume_gesture()) is not None:
            found.append(gesture)
        return found

    def test_select_uses_the_point_before_the_lid_moved(self):
        self.feed(2.0, point=(500, 400))
        self.feed(0.14, point=(500, 900))   # kapak inerken iris ölçümü aşağı kayar
        self.feed(0.9, closed=True)
        self.feed(0.2)
        gesture, = self.gestures()
        self.assertEqual(gesture.kind, SELECT)
        self.assertLess(abs(gesture.point[1] - 400), 40)

    def test_resting_eyes_give_no_gaze_point(self):
        self.feed(1.0)
        self.assertIsNotNone(self.feed(0.2, closed=True).point)
        self.assertIsNone(self.feed(1.0, closed=True).point)
        self.assertFalse(self.tracker.looking)

    def test_long_closure_pauses_but_not_when_looking_down(self):
        self.feed(1.0)
        self.feed(2.5, closed=True)
        self.assertEqual([g.kind for g in self.gestures()], [PAUSE])
        self.feed(1.0)
        self.gestures()
        self.feed(2.5, closed=True, pitch=0.4)
        self.assertEqual(self.gestures(), [])

    def test_turned_head_is_not_looking(self):
        self.feed(1.0)
        self.assertTrue(self.tracker.looking)
        self.feed(0.5, yaw=0.6)
        self.assertFalse(self.tracker.looking)


if __name__ == "__main__":
    unittest.main()
