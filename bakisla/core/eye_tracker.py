"""Göz takibi: kameradan yüz noktalarını bulur, iris konumunu ve baş duruşunu hesaplar.

MediaPipe'ın güncel "Tasks" API'si (FaceLandmarker) kullanılır. Model 478 yüz
noktası verir; 468-477 arası noktalar iki gözün irisidir. Model ayrıca başın
3B dönüşünü ve konumunu veren bir dönüşüm matrisi de üretir.
Kamera okuma ve model çalıştırma ayrı bir iş parçacığında (thread) yapılır,
böylece arayüz donmaz.
"""

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

from core.camera import Camera

# Göz başına nokta numaraları: (görüntüde sol köşe, sağ köşe, üst kapak, alt kapak, iris noktaları)
RIGHT_EYE = (33, 133, 159, 145, (468, 469, 470, 471, 472))
LEFT_EYE = (362, 263, 386, 374, (473, 474, 475, 476, 477))

# Göz açıklık oranı bunun altındaysa göz kırpılıyor sayılır.
BLINK_THRESHOLD = 0.10
PREVIEW_WIDTH = 320


@dataclass
class EyeSample:
    """Tek bir kamera karesinden çıkan göz bilgisi."""

    frame_id: int
    timestamp: float
    face_found: bool = False
    eyes_open: bool = False
    both_closed: bool = False              # iki göz birden kapalı (göz kapatma hareketleri için)
    features: Optional[np.ndarray] = None  # [x, y]: irisin göz içindeki göreli konumu
    head: Optional[np.ndarray] = None      # [sağa-sola dönüş, yukarı-aşağı eğilme, x konumu, y konumu]
    lids: Optional[np.ndarray] = None      # [göz açıklığı, üst kapağın konumu]: dikey bakış ipucu
    # Ölçüm/analiz için ek bilgiler (modele girmez):
    pose: Optional[np.ndarray] = None      # [yaw, pitch, roll (radyan), tx, ty, tz (cm)]
    eye_distance_px: float = 0.0           # iki gözün dış köşeleri arası piksel: kameraya uzaklık göstergesi
    face_brightness: float = 0.0           # yüz bölgesinin ortalama gri tonu (0-255)
    fps: float = 0.0                       # kamera + model işleme hızı (kare/sn)
    preview_points: List[Tuple[float, float]] = field(default_factory=list)

    @property
    def model_input(self) -> Optional[np.ndarray]:
        """Kalibrasyon modelinin girdisi: 2 iris + 4 baş + 2 göz kapağı + baş z konumu (9 sayı).

        Baş z konumu (cm) kameraya uzaklığın eksi işaretlisidir; bilinmiyorsa 0 yazılır.
        """
        if self.features is None:
            return None
        head = self.head if self.head is not None else np.zeros(4)
        lids = self.lids if self.lids is not None else np.zeros(2)
        depth = self.pose[5] if self.pose is not None else 0.0
        return np.concatenate([self.features, head, lids, [depth]])


def head_pose(matrix) -> Optional[np.ndarray]:
    """MediaPipe'ın 4x4 dönüşüm matrisinden baş açılarını (radyan) ve konumunu (cm) çıkarır."""
    if matrix is None:
        return None
    m = np.asarray(matrix, dtype=np.float64)
    if m.shape != (4, 4):
        return None
    rotation = m[:3, :3]
    yaw = float(np.arctan2(rotation[0, 2], rotation[2, 2]))      # sağa-sola dönüş
    pitch = float(np.arcsin(np.clip(-rotation[1, 2], -1.0, 1.0)))  # yukarı-aşağı eğilme
    return np.array([yaw, pitch, m[0, 3], m[1, 3]])


def full_pose(matrix) -> Optional[np.ndarray]:
    """Analiz için başın 3 açısını (yaw, pitch, roll) ve 3 yönde ötelemesini (tx, ty, tz) çıkarır."""
    pose = head_pose(matrix)
    if pose is None:
        return None
    m = np.asarray(matrix, dtype=np.float64)
    roll = float(np.arctan2(m[1, 0], m[1, 1]))  # başın omuza doğru yatması
    return np.array([pose[0], pose[1], roll, m[0, 3], m[1, 3], m[2, 3]])


def _eye_features(points: np.ndarray, eye: tuple) -> Optional[Tuple[float, float, float, float]]:
    """Bir göz için irisin göreli (x, y) konumunu, göz açıklığını ve üst kapağın yerini hesaplar.

    İrisin dikey hareketi küçüktür ve göz kapakları irisi kısmen örter. Ama göz aşağı
    bakınca üst kapak da iner, yukarı bakınca kalkar. Bu yüzden kapakların konumu
    dikey bakış için ek bir ipucu verir.
    """
    left_corner, right_corner, top, bottom, iris_ids = eye
    p1 = points[left_corner]
    p2 = points[right_corner]
    axis = p2 - p1
    width = float(np.linalg.norm(axis))
    if width < 1e-6:
        return None
    # Göz köşelerini birleştiren çizgiye göre yatay ve dikey birim vektörler.
    # Böylece kafa hafif yana yatsa da ölçüm bozulmaz.
    unit_x = axis / width
    unit_y = np.array([-unit_x[1], unit_x[0]])
    iris = points[list(iris_ids)].mean(axis=0)
    relative = iris - (p1 + p2) / 2.0
    feature_x = float(relative @ unit_x) / width
    feature_y = float(relative @ unit_y) / width
    openness = float(np.linalg.norm(points[bottom] - points[top])) / width
    upper_lid = float((points[top] - (p1 + p2) / 2.0) @ unit_y) / width
    return feature_x, feature_y, openness, upper_lid


def extract_sample(landmarks, frame_w: int, frame_h: int, frame_id: int, matrix=None) -> EyeSample:
    """MediaPipe yüz noktalarından (ve varsa baş dönüşüm matrisinden) EyeSample oluşturur."""
    sample = EyeSample(frame_id=frame_id, timestamp=time.monotonic(), face_found=True)
    sample.head = head_pose(matrix)
    sample.pose = full_pose(matrix)
    points = np.array([(lm.x * frame_w, lm.y * frame_h) for lm in landmarks], dtype=np.float64)
    if len(points) < 478:
        # Model iris noktalarını vermediyse kullanılamaz.
        sample.face_found = False
        return sample
    sample.eye_distance_px = float(np.linalg.norm(points[263] - points[33]))

    right = _eye_features(points, RIGHT_EYE)
    left = _eye_features(points, LEFT_EYE)
    if right is None or left is None:
        return sample

    sample.features = np.array([(right[0] + left[0]) / 2.0, (right[1] + left[1]) / 2.0])
    sample.lids = np.array([(right[2] + left[2]) / 2.0, (right[3] + left[3]) / 2.0])
    sample.eyes_open = min(right[2], left[2]) > BLINK_THRESHOLD
    sample.both_closed = max(right[2], left[2]) <= BLINK_THRESHOLD
    sample.preview_points = [tuple(points[i]) for i in (33, 133, 362, 263, 468, 473)]
    return sample


class FaceLandmarkDetector:
    """MediaPipe FaceLandmarker modelini yükleyen ve çalıştıran sınıf."""

    def __init__(self, model_path: Path) -> None:
        """Model dosyasını okuyup FaceLandmarker'ı video modunda hazırlar."""
        # MediaPipe'ı burada import ediyoruz; kurulu değilse hata mesajı daha anlaşılır olur.
        import mediapipe as mp
        from mediapipe.tasks import python as mp_tasks
        from mediapipe.tasks.python import vision

        self._mp = mp
        # Dosyayı byte olarak veriyoruz: Türkçe karakterli klasör yollarında sorun çıkmasın.
        model_bytes = Path(model_path).read_bytes()
        options = vision.FaceLandmarkerOptions(
            base_options=mp_tasks.BaseOptions(model_asset_buffer=model_bytes),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_facial_transformation_matrixes=True,  # baş duruşu için
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)
        self._last_timestamp = -1

    def detect(self, rgb_frame: np.ndarray):
        """RGB karede yüz arar. (yüz noktaları, baş matrisi) döner; yüz yoksa (None, None)."""
        # Video modunda zaman damgası her karede artmak zorunda.
        timestamp = max(int(time.monotonic() * 1000), self._last_timestamp + 1)
        self._last_timestamp = timestamp
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb_frame)
        result = self._landmarker.detect_for_video(image, timestamp)
        if not result.face_landmarks:
            return None, None
        matrices = result.facial_transformation_matrixes
        return result.face_landmarks[0], (matrices[0] if matrices else None)

    def close(self) -> None:
        """Modeli kapatıp belleği serbest bırakır."""
        self._landmarker.close()


class EyeTracker:
    """Arka planda kamerayı okuyup en son göz örneğini hazır tutan sınıf."""

    STARTING = "starting"
    RUNNING = "running"
    CAMERA_ERROR = "camera_error"
    MODEL_ERROR = "model_error"
    STOPPED = "stopped"

    def __init__(self, camera: Camera, model_path: Path) -> None:
        """Kamera ve model yolunu saklar; çalıştırmak için start() çağrılmalı."""
        self._camera = camera
        self._model_path = model_path
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._sample: Optional[EyeSample] = None
        self._preview: Optional[np.ndarray] = None
        self.status = self.STARTING
        self.error_message = ""
        self._fps = 0.0
        self._last_frame_time: Optional[float] = None

    def start(self) -> None:
        """Takip iş parçacığını başlatır."""
        self._running = True
        self._thread = threading.Thread(target=self._run, name="eye-tracker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Takibi durdurur ve kamerayı kapatır."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._camera.release()

    def latest_sample(self) -> Optional[EyeSample]:
        """En son işlenen göz örneğini döndürür."""
        with self._lock:
            return self._sample

    def latest_preview(self) -> Optional[np.ndarray]:
        """Ekranda göstermek için küçültülmüş, aynalanmış RGB kamera görüntüsü döndürür."""
        with self._lock:
            return None if self._preview is None else self._preview.copy()

    def _run(self) -> None:
        """İş parçacığının ana döngüsü: kare oku, yüz bul, örneği kaydet."""
        if not self._model_path.is_file():
            self.status = self.MODEL_ERROR
            self.error_message = f"Model dosyası bulunamadı: {self._model_path}"
            return
        try:
            detector = FaceLandmarkDetector(self._model_path)
        except Exception as exc:  # MediaPipe kurulum/yükleme hatası
            self.status = self.MODEL_ERROR
            self.error_message = f"Model yüklenemedi: {exc}"
            return

        if not self._camera.open():
            self.status = self.CAMERA_ERROR
            self.error_message = "Kamera açılamadı. Başka bir uygulama kullanıyor olabilir."
            detector.close()
            return

        self.status = self.RUNNING
        frame_id = 0
        failed_reads = 0
        try:
            while self._running:
                frame = self._camera.read()
                if frame is None:
                    failed_reads += 1
                    if failed_reads > 60:
                        self.status = self.CAMERA_ERROR
                        self.error_message = "Kameradan görüntü alınamıyor."
                    time.sleep(0.03)
                    continue
                failed_reads = 0
                self.status = self.RUNNING
                frame_id += 1
                self._process_frame(detector, frame, frame_id)
        finally:
            detector.close()
            self._camera.release()
            self.status = self.STOPPED

    def _process_frame(self, detector: FaceLandmarkDetector, frame: np.ndarray, frame_id: int) -> None:
        """Tek bir kareyi işleyip sonucu ve önizlemeyi günceller."""
        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        try:
            landmarks, matrix = detector.detect(rgb)
        except Exception:
            landmarks, matrix = None, None  # Tek bir karede hata olursa programı durdurma.

        if landmarks is None:
            sample = EyeSample(frame_id=frame_id, timestamp=time.monotonic())
        else:
            sample = extract_sample(landmarks, width, height, frame_id, matrix)
            sample.face_brightness = self._face_brightness(frame, landmarks, width, height)
        sample.fps = self._update_fps(sample.timestamp)

        preview = self._make_preview(rgb, sample)
        with self._lock:
            self._sample = sample
            self._preview = preview

    def _update_fps(self, now: float) -> float:
        """İki kare arasındaki süreden işleme hızını (kare/sn) yumuşatarak hesaplar."""
        if self._last_frame_time is not None and now > self._last_frame_time:
            instant = 1.0 / (now - self._last_frame_time)
            self._fps = instant if self._fps == 0 else self._fps + 0.1 * (instant - self._fps)
        self._last_frame_time = now
        return self._fps

    @staticmethod
    def _face_brightness(frame: np.ndarray, landmarks, width: int, height: int) -> float:
        """Yüz noktalarının kapladığı dikdörtgendeki ortalama parlaklığı (0-255) hesaplar."""
        xs = [lm.x for lm in landmarks]
        ys = [lm.y for lm in landmarks]
        x0, x1 = max(0, int(min(xs) * width)), min(width, int(max(xs) * width))
        y0, y1 = max(0, int(min(ys) * height)), min(height, int(max(ys) * height))
        if x1 <= x0 or y1 <= y0:
            return 0.0
        face = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        return float(face.mean())

    @staticmethod
    def _make_preview(rgb: np.ndarray, sample: EyeSample) -> np.ndarray:
        """Göz noktaları çizilmiş küçük, aynalanmış önizleme görüntüsü üretir."""
        height, width = rgb.shape[:2]
        scale = PREVIEW_WIDTH / width
        small = cv2.resize(rgb, (PREVIEW_WIDTH, int(height * scale)))
        color = (47, 160, 120) if sample.eyes_open else (220, 120, 60)
        for x, y in sample.preview_points:
            cv2.circle(small, (int(x * scale), int(y * scale)), 2, color, -1)
        return cv2.flip(small, 1)
