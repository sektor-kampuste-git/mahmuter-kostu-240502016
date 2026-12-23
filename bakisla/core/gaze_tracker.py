"""Bakış takibi: göz örneklerini ekran üzerindeki bakış noktasına çevirir.

Burada birleşen parçalar:
    EyeTracker      kamera + iris + baş duruşu
    GazeMapper      kalibrasyonla öğrenilen eşleme (ham tahmin)
    DriftCorrector  sabit kaymayı düzelten küçük ofset (hızlı düzelt, seçimlerden öğrenme)
    GazeSmoother    titreme azaltma
    PoseMonitor     başın kalibrasyondaki konumdan uzaklaşıp uzaklaşmadığı
    LidMonitor      kapağı inmiş (yarı kapalı) kareleri ayıklama
    EyeClosureDetector  göz kırpma ve göz kapatma hareketleri

Kullanıcı başını çevirip geri döndüğünde:
    1. Yüz kaybolunca bakış noktası "yok" olur, hiçbir seçim yapılmaz.
    2. Yüz geri gelince ilk 0.35 saniye yok sayılır: MediaPipe yüzü yeniden bulurken ilk
       kareler sıçrayabilir ve imleç bir an yanlış bir butona düşebilir.
    3. Duruş kalibrasyondakinden farklıysa ekranda yön gösterilir (PoseMonitor).
    4. Yüz en az 1.5 saniye kaybolduysa "geri dönüş" işaretlenir; uygulama, yüz 0.8 saniye
       kararlı görününce otomatik hızlı düzelt açabilir (consume_return). Kayıtlarda farklı
       bir oturuşta hata ~310 px'e çıkıyor, tek noktalık düzeltme bunu ~200 px'e indiriyordu.
"""

import math
import time
from collections import deque
from dataclasses import dataclass
from statistics import median
from typing import Deque, List, Optional, Tuple

from core.drift import DriftCorrector
from core.eye_tracker import EyeTracker
from core.eye_gestures import EyeClosureDetector, LidMonitor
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


@dataclass
class EyeGesture:
    """Tamamlanan bir göz kapatma hareketi."""

    kind: str               # core/eye_gestures.py: BLINK, SELECT, PAUSE
    point: Optional[Point]  # gözler kapanmadan hemen önce bakılan yer


class GazeTracker:
    """Son göz örneğini alıp düzeltilmiş ve yumuşatılmış ekran bakış noktasını hesaplar."""

    # Yüz bu süreden uzun görünmezse "yüz yok" sayılır (kısa kayıpları tolere eder).
    FACE_LOST_SECONDS = 0.5
    # Yüz geri geldikten sonra bu kadar süre bakış noktası verilmez (ilk karelerdeki sıçrama).
    REACQUIRE_SECONDS = 0.35
    # Yüz bu süreden uzun kaybolduysa kullanıcı başını çevirmiş/kalkmış sayılır.
    AWAY_SECONDS = 1.5
    # Geri dönünce yüz bu kadar süre kesintisiz görünürse otomatik düzeltme başlayabilir.
    RETURN_STABLE_SECONDS = 0.8
    # Gözler bundan uzun kapalıysa bakış noktası verilmez: dinlenirken buton seçilmesin.
    CLOSED_HOLD_SECONDS = 0.4
    # Göz kapatarak seçimde bakılan yer: kapanmadan önceki bu aralığın medyanı. Son 0.2 saniye
    # alınmaz (kapak inerken iris ölçümü kayar); yumuşatılmış nokta da kullanılmaz (gecikmelidir).
    CLOSURE_WINDOW_SECONDS = (0.6, 0.2)
    # Baş kalibrasyondan bu kadar eğikse kapalı görünen göz aşağı bakıyor olabilir.
    GESTURE_MAX_PITCH = math.radians(10)
    # Baş bu kadar dönükse kullanıcı ekrana bakmıyor sayılır (göz molası için).
    LOOKING_MAX_YAW = math.radians(22)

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
        self._visible_since = 0.0     # yüzün son kayıptan beri görünmeye başladığı an
        self._return_pending = False  # uzun bir yokluktan sonra geri dönüldü mü
        self._point: Optional[Point] = None
        self._lids = LidMonitor()
        self._closure = EyeClosureDetector()
        self._closure_point: Optional[Point] = None
        self._gestures: Deque[EyeGesture] = deque()
        self.looking = False  # yüz görünüyor, gözler açık ve baş ekrana dönük mü

    def update(self) -> GazeState:
        """Yeni kare geldiyse bakış noktasını günceller ve durumu döndürür."""
        now = time.monotonic()
        sample = self.eye_tracker.latest_sample()

        if sample is not None and sample.frame_id != self._last_frame_id:
            self._last_frame_id = sample.frame_id
            if sample.face_found:
                gap = now - self._last_face_time
                if gap >= self.FACE_LOST_SECONDS:
                    self._grace_until = now + self.REACQUIRE_SECONDS  # yüz yeni geri geldi
                    self._visible_since = now
                    if gap >= self.AWAY_SECONDS and self._last_face_time > 0 and self.mapper.is_ready:
                        self._return_pending = True
                self._last_face_time = now
                self.pose_state = self.pose.update(sample.head, sample.eye_distance_px, now)
            openness = float(sample.lids[0]) if sample.lids is not None else 1.0
            lowered = sample.face_found and self._lids.is_lowered(openness, sample.both_closed, now)
            # Göz kırpılırken (yarı kapalıyken de) iris ölçümü bozulur; o karede son noktayı koru.
            if sample.face_found and sample.eyes_open and not lowered and sample.model_input is not None and now >= self._grace_until:
                raw = self.mapper.predict(sample.model_input)
                if raw is not None:
                    self._remember_raw(now, raw)
                    self._point = self.smoother.update(self._clamp(self.drift.apply(raw)))
            if sample.face_found:
                self._update_closure(sample, lowered, now)

        face_visible = (now - self._last_face_time) < self.FACE_LOST_SECONDS
        if not face_visible:
            self.smoother.reset()
            self._point = None
            self.pose_state = None
            self._closure.cancel()
            self.looking = False
        resting = self._closure.closed_seconds(now) > self.CLOSED_HOLD_SECONDS
        point = self._point if now >= self._grace_until and not resting else None
        return GazeState(point=point, face_visible=face_visible)

    # ------------------------------------------------------------------ göz kapatma hareketleri

    def _update_closure(self, sample, lowered: bool, now: float) -> None:
        """Gözlerin kapanıp açılmasını izler; tamamlanan hareketi kuyruğa ekler."""
        reference = self.pose.reference
        steady, facing = True, True
        if reference is not None and sample.head is not None:
            steady = abs(float(sample.head[1]) - reference.pitch) <= self.GESTURE_MAX_PITCH
            facing = abs(float(sample.head[0]) - reference.yaw) <= self.LOOKING_MAX_YAW
        if lowered and not self._closure.is_closed:
            self._closure_point = self._point_before_closure(now)
        kind = self._closure.update(lowered, now, steady, full=sample.both_closed)
        if kind is not None:
            self._gestures.append(EyeGesture(kind, self._closure_point))
        self.looking = facing and self._closure.closed_seconds(now) <= self.CLOSED_HOLD_SECONDS

    def consume_gesture(self) -> Optional[EyeGesture]:
        """Sıradaki göz hareketini verir (yoksa None)."""
        return self._gestures.popleft() if self._gestures else None

    def _point_before_closure(self, now: float) -> Optional[Point]:
        """Gözler kapanmadan hemen önce bakılan yer (kayma düzeltmesi uygulanmış medyan)."""
        oldest, newest = self.CLOSURE_WINDOW_SECONDS
        points = [p for t, p in self._raw if newest <= now - t <= oldest]
        if not points:
            return self._point
        xs, ys = zip(*points)
        return self._clamp(self.drift.apply((median(xs), median(ys))))

    # ------------------------------------------------------------------ kayma ve geri dönüş

    def consume_return(self) -> bool:
        """Uzun bir yokluktan sonra yüz kararlı biçimde geri geldiyse bir kez True döner."""
        now = time.monotonic()
        visible = (now - self._last_face_time) < self.FACE_LOST_SECONDS
        if self._return_pending and visible and now - self._visible_since >= self.RETURN_STABLE_SECONDS:
            self._return_pending = False
            return True
        return False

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
        self._return_pending = False
        self.reset()

    def reset(self) -> None:
        """Bakış geçmişini temizler (yeniden kalibrasyon için)."""
        self.smoother.reset()
        self._raw.clear()
        self._gestures.clear()
        self._point = None

    def _clamp(self, point: Point) -> Point:
        """Noktayı ekran sınırları içine çeker."""
        x = min(max(point[0], 0.0), self.screen_w - 1.0)
        y = min(max(point[1], 0.0), self.screen_h - 1.0)
        return x, y
