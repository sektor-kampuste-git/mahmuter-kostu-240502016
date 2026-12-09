"""Duruş izleme: başın kalibrasyondaki konumdan ne kadar ve hangi yöne uzaklaştığını bulur.

Kalibrasyon belirli bir oturuşta yapılır. Kayıtlarda, kullanıcı başka bir oturuşa geçince
hatanın çok büyüdüğü görüldü (docs/kod-aciklamasi.md, 4. bölüm). Bu yüzden kullanıcı başını
çevirip geri döndüğünde, kalibrasyondaki konuma geri gelip gelmediği izlenir ve gerekirse
ekranda "biraz sola kayın", "biraz geri çekilin" gibi bir yön gösterilir.

Karşılaştırılan değerler ve "çok uzaklaştı" sınırları:
    başın sağa-sola dönüşü (yaw) ve eğilmesi (pitch): 8°
    başın yana ve yukarı-aşağı kayması (tx, ty): 2 cm (baş 1 cm kayınca bakış ekranda ~50 px kayar)
    kameraya uzaklık (iki göz arası piksel): %12
Her değer kendi sınırına bölünür; en büyüğü "sapma puanı" olur (1 = sınırda).

Yönler, ekranda ayna gibi gösterilecek şekilde hesaplanır: kullanıcı sola kayınca
göstergedeki nokta da sola gider.
"""

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

import numpy as np

ANGLE_LIMIT = np.radians(8.0)
SHIFT_LIMIT_CM = 2.0      # baş 1 cm kayınca bakış da ekranda ~1 cm (~50 px) kayar
DISTANCE_LIMIT = 0.12
SHOW_AFTER_SECONDS = 0.7   # uyarı, sapma bu kadar sürerse çıkar (anlık hareketlerde titremesin)
HIDE_BELOW = 0.8           # uyarı çıktıktan sonra puan bunun altına inince kaybolur


@dataclass
class PoseReference:
    """Kalibrasyon sırasındaki ortalama baş duruşu."""

    yaw: float
    pitch: float
    tx: float
    ty: float
    eye_px: float


@dataclass
class PoseState:
    """Bir karedeki duruş farkı."""

    score: float                 # 1'den büyükse kalibrasyon duruşundan fazla uzaklaşılmış
    hint: str                    # kullanıcıya gösterilecek yön cümlesi
    offset: Tuple[float, float]  # göstergedeki noktanın yeri (-1..1, ayna görüntüsü)
    warn: bool                   # uyarı gösterilsin mi (gecikme ve histerezis uygulanmış)


def reference_from_samples(model_rows: Sequence[Sequence[float]], eye_px: Sequence[float]) -> Optional[PoseReference]:
    """Kalibrasyon örneklerinden (model girdisi satırları + göz arası piksel) referans duruşu hesaplar."""
    rows = np.asarray(model_rows, dtype=float)
    if rows.ndim != 2 or len(rows) == 0 or rows.shape[1] < 6:
        return None
    eye = np.asarray([e for e in eye_px if e and e > 0], dtype=float)
    return PoseReference(yaw=float(np.median(rows[:, 2])), pitch=float(np.median(rows[:, 3])),
                         tx=float(np.median(rows[:, 4])), ty=float(np.median(rows[:, 5])),
                         eye_px=float(np.median(eye)) if len(eye) else 0.0)


class PoseMonitor:
    """Her karede duruş farkını hesaplar; uyarıyı titremeden açıp kapatır."""

    def __init__(self) -> None:
        """Referans olmadan başlar (kalibrasyondan sonra set_reference çağrılır)."""
        self.reference: Optional[PoseReference] = None
        self._over_since: Optional[float] = None
        self._warning = False

    def set_reference(self, reference: Optional[PoseReference]) -> None:
        """Yeni kalibrasyonun duruşunu referans yapar."""
        self.reference = reference
        self._over_since = None
        self._warning = False

    def update(self, head: Optional[Sequence[float]], eye_px: float, now: float) -> Optional[PoseState]:
        """head: [yaw, pitch, tx, ty]; eye_px: iki göz arası piksel. Referans yoksa None."""
        ref = self.reference
        if ref is None or head is None:
            return None
        yaw, pitch, tx, ty = (float(v) for v in head[:4])
        # Her farkı kendi sınırına bölerek "kaç sınır uzakta" olduğunu bul.
        parts = {
            "yaw": (yaw - ref.yaw) / ANGLE_LIMIT,
            "pitch": (pitch - ref.pitch) / ANGLE_LIMIT,
            "tx": (tx - ref.tx) / SHIFT_LIMIT_CM,
            "ty": (ty - ref.ty) / SHIFT_LIMIT_CM,
            "distance": ((eye_px / ref.eye_px) - 1.0) / DISTANCE_LIMIT if ref.eye_px and eye_px else 0.0,
        }
        score = max(abs(v) for v in parts.values())
        # Ayna gibi gösterim: kamera görüntüsünde sağ (+x) kullanıcının solu; ekranda sola çizilir.
        display_x = float(np.clip(-(parts["tx"] + parts["yaw"]) / 2.0, -1.0, 1.0))
        display_y = float(np.clip((parts["pitch"] - parts["ty"]) / 2.0, -1.0, 1.0))
        return PoseState(score=score, hint=_hint(parts), offset=(display_x, display_y),
                         warn=self._update_warning(score, now))

    def _update_warning(self, score: float, now: float) -> bool:
        """Uyarıyı sapma bir süre devam edince açar, puan belirgin düşünce kapatır."""
        if self._warning:
            if score < HIDE_BELOW:
                self._warning = False
                self._over_since = None
            return self._warning
        if score >= 1.0:
            self._over_since = self._over_since if self._over_since is not None else now
            self._warning = now - self._over_since >= SHOW_AFTER_SECONDS
        else:
            self._over_since = None
        return self._warning


def _hint(parts: dict) -> str:
    """En büyük sapmaya göre kullanıcıya ne yapacağını söyleyen kısa cümle üretir."""
    name = max(parts, key=lambda k: abs(parts[k]))
    value = parts[name]
    if abs(value) < 1.0:
        return "Duruşunuz kalibrasyondakiyle aynı."
    messages = {
        # Kamera koordinatında +x kullanıcının soludur; geri dönmek için ters yöne gitmeli.
        "tx": ("Biraz sağa kayın", "Biraz sola kayın"),
        "yaw": ("Başınızı biraz sağa çevirin", "Başınızı biraz sola çevirin"),
        "ty": ("Biraz aşağı inin", "Biraz yukarı kalkın"),
        "pitch": ("Başınızı biraz kaldırın", "Başınızı biraz eğin"),
        "distance": ("Ekrandan biraz uzaklaşın", "Ekrana biraz yaklaşın"),
    }
    positive, negative = messages[name]
    return (positive if value > 0 else negative) + " (kalibrasyondaki duruşa dönün)"
