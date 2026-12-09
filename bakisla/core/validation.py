"""Doğrulama turları: kalibrasyondan sonra farklı zamanlarda ve duruşlarda doğruluğu ölçer.

Kalibrasyon içindeki "tek tek dışarıda bırakma" ölçümü, eğitim ve test verisi aynı birkaç
saniyeden geldiği için zamanla oluşan kaymayı göremez. Doğrulama turlarında ekranda
kalibrasyon noktalarından farklı, rastgele hedefler gösterilir ve o anki modelin tahmini
kaydedilir. Turlar kalibrasyondan hemen sonra, 2. ve 5. dakikada ve bilerek değiştirilmiş
duruşlarda (öne/arkaya eğilme, yana kayma) tekrarlanır.

Bu modül Pygame kullanmaz: protokolün tanımı, hedef üretimi ve kayıt biçimi buradadır.
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np

Point = Tuple[float, float]

# Doğrulama kayıtlarındaki her örneğin sütunları (sırası önemli).
SAMPLE_COLUMNS = [
    "zaman_sn",                 # kalibrasyon bittikten sonra geçen süre
    "hedef_x", "hedef_y",       # bakılması istenen nokta
    "tahmin_x", "tahmin_y",     # modelin ham (yumuşatılmamış) tahmini
    "imlec_x", "imlec_y",       # ekrandaki yumuşatılmış imleç
    "iris_x", "iris_y",         # ham iris özellikleri
    "goz_acikligi", "ust_kapak",  # ham kapak özellikleri
    "yaw", "pitch", "roll",     # baş açıları (radyan)
    "tx", "ty", "tz",           # baş ötelemesi (cm)
    "goz_arasi_px",             # dış göz köşeleri arası piksel (kameraya uzaklık göstergesi)
    "parlaklik",                # yüz bölgesinin ortalama parlaklığı (0-255)
    "fps",                      # işleme hızı
]

# Kalibrasyon kaydına her örnek için eklenen ek sütunlar (model girdisine ek olarak).
CALIBRATION_EXTRA_COLUMNS = ["zaman_sn", "roll", "tz", "goz_arasi_px", "parlaklik", "fps"]


@dataclass
class Segment:
    """Bir turun, aynı duruşla bakılan hedeflerden oluşan bölümü."""

    instruction: str
    count: int


@dataclass
class Round:
    """Test protokolündeki bir doğrulama turu."""

    key: str
    title: str
    start_minute: float          # kalibrasyondan en erken kaç dakika sonra başlayabilir
    segments: List[Segment]

    @property
    def target_count(self) -> int:
        """Turdaki toplam hedef sayısı."""
        return sum(s.count for s in self.segments)


NORMAL = "Normal oturuşunuzla, başınızı sabit tutmaya çalışmadan noktalara bakın."

PROTOCOL: List[Round] = [
    Round("t0", "Hemen", 0.0, [Segment(NORMAL, 10)]),
    Round("t2", "2. dakika", 2.0, [Segment(NORMAL, 10)]),
    Round("t5", "5. dakika", 5.0, [Segment(NORMAL, 10)]),
    Round("egilme", "Öne / arkaya eğilerek", 5.0, [
        Segment("Hafifçe öne eğilin (yaklaşık 10 cm) ve bu bölüm boyunca öyle kalın.", 5),
        Segment("Şimdi hafifçe arkaya yaslanın (yaklaşık 10 cm) ve öyle kalın.", 5),
    ]),
    Round("kayma", "Sağa / sola kayarak", 5.0, [
        Segment("Sandalyede hafifçe sola kayın (yaklaşık 10 cm) ve öyle kalın.", 5),
        Segment("Şimdi hafifçe sağa kayın (yaklaşık 10 cm) ve öyle kalın.", 5),
    ]),
]


def random_targets(count: int, width: int, height: int, avoid: Sequence[Point],
                   rng: Optional[np.random.Generator] = None,
                   margin: float = 0.08, min_gap: float = 0.10) -> List[Point]:
    """Kalibrasyon noktalarından ve birbirinden uzak, rastgele hedefler üretir.

    margin: ekran kenarından içeride kalınacak oran; min_gap: hedeflerin kalibrasyon
    noktalarına ve birbirine en az uzaklığı (ekran genişliğinin oranı olarak).
    """
    rng = rng or np.random.default_rng()
    limit = min_gap * width
    targets: List[Point] = []
    for _ in range(5000):
        if len(targets) == count:
            break
        x = rng.uniform(margin, 1 - margin) * width
        y = rng.uniform(margin, 1 - margin) * height
        if all(np.hypot(x - ax, y - ay) >= limit for ax, ay in list(avoid) + targets):
            targets.append((float(x), float(y)))
    # Çok sıkışık bir ekranda yeterli yer bulunamazsa uzaklık şartı olmadan tamamla.
    while len(targets) < count:
        targets.append((float(rng.uniform(margin, 1 - margin) * width),
                        float(rng.uniform(margin, 1 - margin) * height)))
    return targets


def _value(x) -> Optional[float]:
    """Sayıyı JSON'a yazılabilir hale getirir (eksik/NaN ise None)."""
    if x is None:
        return None
    x = float(x)
    return None if np.isnan(x) else round(x, 5)


def sample_row(sample, seconds: float, target: Point, prediction: Optional[Point],
               cursor: Optional[Point]) -> List[Optional[float]]:
    """Bir göz örneğini SAMPLE_COLUMNS sırasıyla tek satıra çevirir."""
    pose = sample.pose if sample.pose is not None else [None] * 6
    lids = sample.lids if sample.lids is not None else [None, None]
    prediction = prediction or (None, None)
    cursor = cursor or (None, None)
    values = [seconds, target[0], target[1], prediction[0], prediction[1], cursor[0], cursor[1],
              sample.features[0], sample.features[1], lids[0], lids[1], *pose,
              sample.eye_distance_px, sample.face_brightness, sample.fps]
    return [_value(v) for v in values]


def calibration_extra_row(sample, seconds: float) -> List[Optional[float]]:
    """Kalibrasyon örneği için CALIBRATION_EXTRA_COLUMNS sırasıyla ek ölçümleri döndürür."""
    pose = sample.pose if sample.pose is not None else [None] * 6
    values = [seconds, pose[2], pose[5], sample.eye_distance_px, sample.face_brightness, sample.fps]
    return [_value(v) for v in values]


def save_log(folder: Optional[Path], prefix: str, data: dict) -> Optional[Path]:
    """Kaydı JSON olarak klasöre yazar; klasör yoksa oluşturur. Yazılan dosyayı döndürür."""
    if folder is None:
        return None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path
    except OSError as exc:
        print(f"[kayıt] Yazılamadı: {exc}")
        return None


def round_error(targets: Sequence[Point], predictions: Sequence[Optional[Point]]) -> Optional[dict]:
    """Bir turun özet hatasını hesaplar: ortalama, medyan, ortalama yatay ve dikey hata (px)."""
    pairs = [(t, p) for t, p in zip(targets, predictions) if p is not None]
    if not pairs:
        return None
    dx = np.array([p[0] - t[0] for t, p in pairs])
    dy = np.array([p[1] - t[1] for t, p in pairs])
    distance = np.hypot(dx, dy)
    return {"ortalama": float(distance.mean()), "medyan": float(np.median(distance)),
            "yatay": float(np.abs(dx).mean()), "dikey": float(np.abs(dy).mean())}
