"""Bakış takibi: göz örneklerini ekran üzerindeki bakış noktasına çevirir.

EyeTracker (kamera + iris), GazeMapper (kalibrasyon eşlemesi) ve
GazeSmoother (titreme azaltma) burada birleştirilir.
"""

import time
from dataclasses import dataclass
from typing import Optional, Tuple

from core.eye_tracker import EyeTracker
from core.gaze_mapper import GazeMapper
from core.smoothing import GazeSmoother

Point = Tuple[float, float]


@dataclass
class GazeState:
    """Bir karedeki bakış durumu."""

    point: Optional[Point]  # Ekranda bakılan yer; bilinmiyorsa None
    face_visible: bool


class GazeTracker:
    """Son göz örneğini alıp yumuşatılmış ekran bakış noktasını hesaplar."""

    # Yüz bu süreden uzun görünmezse "yüz yok" sayılır (kısa kayıpları tolere eder).
    FACE_LOST_SECONDS = 0.5

    def __init__(self, eye_tracker: EyeTracker, mapper: GazeMapper,
                 smoother: GazeSmoother, screen_size: Tuple[int, int]) -> None:
        """Bağımlı nesneleri ve ekran boyutunu saklar."""
        self.eye_tracker = eye_tracker
        self.mapper = mapper
        self.smoother = smoother
        self.screen_w, self.screen_h = screen_size
        self._last_frame_id = -1
        self._last_face_time = 0.0
        self._point: Optional[Point] = None

    def update(self) -> GazeState:
        """Yeni kare geldiyse bakış noktasını günceller ve durumu döndürür."""
        now = time.monotonic()
        sample = self.eye_tracker.latest_sample()

        if sample is not None and sample.frame_id != self._last_frame_id:
            self._last_frame_id = sample.frame_id
            if sample.face_found:
                self._last_face_time = now
            # Göz kırpılırken iris ölçümü bozulur; o karede son noktayı koru.
            if sample.face_found and sample.eyes_open and sample.model_input is not None:
                raw = self.mapper.predict(sample.model_input)
                if raw is not None:
                    self._point = self.smoother.update(self._clamp(raw))

        face_visible = (now - self._last_face_time) < self.FACE_LOST_SECONDS
        if not face_visible:
            self.smoother.reset()
            self._point = None
        return GazeState(point=self._point, face_visible=face_visible)

    def set_mapper(self, mapper: GazeMapper) -> None:
        """Kalibrasyonda seçilen yeni eşlemeyi kullanmaya başlar."""
        self.mapper = mapper
        self.reset()

    def reset(self) -> None:
        """Bakış geçmişini temizler (yeniden kalibrasyon için)."""
        self.smoother.reset()
        self._point = None

    def _clamp(self, point: Point) -> Point:
        """Noktayı ekran sınırları içine çeker."""
        x = min(max(point[0], 0.0), self.screen_w - 1.0)
        y = min(max(point[1], 0.0), self.screen_h - 1.0)
        return x, y
