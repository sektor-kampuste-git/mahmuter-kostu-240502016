"""Bakış takibi: göz örneklerini ekran üzerindeki bakış noktasına çevirir.

Burada birleşen parçalar:
    EyeTracker      kamera + iris + baş duruşu
    GazeMapper      kalibrasyonla öğrenilen eşleme (ham tahmin)
    DriftCorrector  sabit kaymayı düzelten küçük ofset (hızlı düzelt, seçimlerden öğrenme)
    GazeSmoother    titreme azaltma
    PoseMonitor     başın kalibrasyondaki konumdan uzaklaşıp uzaklaşmadığı

Kullanıcı başını çevirip geri döndüğünde:
    1. Yüz kaybolunca bakış noktası "yok" olur, hiçbir seçim yapılmaz.
    2. Yüz geri gelince ilk 0.35 saniye yok sayılır: MediaPipe yüzü yeniden bulurken ilk
       kareler sıçrayabilir ve imleç bir an yanlış bir butona düşebilir.
    3. Duruş kalibrasyondakinden farklıysa ekranda yön gösterilir (PoseMonitor).
"""

import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, List, Optional, Tuple

from core.drift import DriftCorrector
from core.eye_tracker import EyeTracker
from core.gaze_mapper import GazeMapper
from core.pose_monitor import PoseMonitor, PoseState
from core.smoothing import GazeSmoother

Point = Tuple[float, float]

RAW_HISTORY_SECONDS = 2.0  # seçimlerden öğrenmek için saklanan ham tahmin süresi


@dataclass
class GazeState:
    """Bir karedeki bakış durumu."""

    point: Optional[Point]  # Ekranda bakılan yer; bilinmiyorsa None
    face_visible: bool


class GazeTracker:
    """Son göz örneğini alıp düzeltilmiş ve yumuşatılmış ekran bakış noktasını hesaplar."""

    # Yüz bu süreden uzun görünmezse "yüz yok" sayılır (kısa kayıpları tolere eder).
    FACE_LOST_SECONDS = 0.5
    # Yüz geri geldikten sonra bu kadar süre bakış noktası verilmez (ilk karelerdeki sıçrama).
    REACQUIRE_SECONDS = 0.35

    def __init__(self, eye_tracker: EyeTracker, mapper: GazeMapper,
                 smoother: GazeSmoother, screen_size: Tuple[int, int]) -> None:
        """Bağımlı nesneleri ve ekran boyutunu saklar."""
        self.eye_tracker = eye_tracker
        self.mapper = mapper
        self.smoother = smoother
        self.screen_w, self.screen_h = screen_size
        self.drift = DriftCorrector(screen_size)
        self.pose = PoseMonitor()
        self.pose_state: Optional[PoseState] = None
        self._raw: Deque[Tuple[float, Point]] = deque()
        self._last_frame_id = -1
        self._last_face_time = -1e9  # başta yüz "çok uzun süredir yok" sayılır
        self._grace_until = 0.0
        self._point: Optional[Point] = None

    def update(self) -> GazeState:
        """Yeni kare geldiyse bakış noktasını günceller ve durumu döndürür."""
        now = time.monotonic()
        sample = self.eye_tracker.latest_sample()

        if sample is not None and sample.frame_id != self._last_frame_id:
            self._last_frame_id = sample.frame_id
            if sample.face_found:
                if now - self._last_face_time >= self.FACE_LOST_SECONDS:
                    self._grace_until = now + self.REACQUIRE_SECONDS  # yüz yeni geri geldi
                self._last_face_time = now
                self.pose_state = self.pose.update(sample.head, sample.eye_distance_px, now)
            # Göz kırpılırken iris ölçümü bozulur; o karede son noktayı koru.
            if sample.face_found and sample.eyes_open and sample.model_input is not None and now >= self._grace_until:
                raw = self.mapper.predict(sample.model_input)
                if raw is not None:
                    self._remember_raw(now, raw)
                    self._point = self.smoother.update(self._clamp(self.drift.apply(raw)))

        face_visible = (now - self._last_face_time) < self.FACE_LOST_SECONDS
        if not face_visible:
            self.smoother.reset()
            self._point = None
            self.pose_state = None
        point = self._point if now >= self._grace_until else None
        return GazeState(point=point, face_visible=face_visible)

    def _remember_raw(self, now: float, raw: Point) -> None:
        """Ham (düzeltilmemiş) tahmini kısa bir süre saklar."""
        self._raw.append((now, raw))
        while self._raw and now - self._raw[0][0] > RAW_HISTORY_SECONDS:
            self._raw.popleft()

    def recent_raw(self, seconds: float) -> List[Point]:
        """Son `seconds` saniyedeki ham tahminler (hızlı düzelt ve seçimden öğrenme için)."""
        now = time.monotonic()
        return [p for t, p in self._raw if now - t <= seconds]

    def learn_from_selection(self, target: Point) -> bool:
        """Bakarak seçilen butonun ortasına bakıldığını varsayıp kaymayı biraz düzeltir."""
        return self.drift.learn(self.recent_raw(0.8), target)

    def set_mapper(self, mapper: GazeMapper) -> None:
        """Kalibrasyonda seçilen yeni eşlemeyi kullanmaya başlar; eski kayma düzeltmesi silinir."""
        self.mapper = mapper
        self.drift.reset()
        self.reset()

    def reset(self) -> None:
        """Bakış geçmişini temizler (yeniden kalibrasyon için)."""
        self.smoother.reset()
        self._raw.clear()
        self._point = None

    def _clamp(self, point: Point) -> Point:
        """Noktayı ekran sınırları içine çeker."""
        x = min(max(point[0], 0.0), self.screen_w - 1.0)
        y = min(max(point[1], 0.0), self.screen_h - 1.0)
        return x, y
