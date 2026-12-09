"""Kayma düzeltme: kalibrasyon modelinin tahminine eklenen küçük, sınırlı bir ofset.

Kullanıcı başını çevirip geri döndüğünde ya da oturuşu biraz değiştiğinde, modelin tahmini
bütün ekranda aynı yöne kayar (sabit kayma). Bunu düzeltmenin iki yolu var:

1. Hızlı düzelt (anchor): Kullanıcı ekrandaki bir noktaya 1 saniye bakar. Modelin o sıradaki
   tahminleri ile noktanın gerçek yeri arasındaki fark, ofset olarak alınır.
2. Seçimlerden öğrenme (learn): Kullanıcı bir butonu bakarak seçtiğinde büyük olasılıkla
   butonun ortasına bakıyordu. Tahmin ile butonun ortası arasındaki fark, ofsete yavaşça
   (her seçimde %25) eklenir. Böylece kullanıcı hiçbir şey yapmadan küçük kaymalar düzelir.

Yanlış öğrenmeyi önlemek için:
    - Ofset ekran genişliğinin en fazla %12'si olabilir.
    - Bir seçimdeki fark, şu anki ofsetten çok uzaksa (kullanıcı butonun ortasına bakmıyordu
      ya da başka yere bakarken seçim oldu) o seçimden öğrenilmez.
    - Sadece küçük butonlardan öğrenilir; büyük bir kutunun herhangi bir yerine bakılmış olabilir.
"""

from typing import Optional, Sequence, Tuple

import numpy as np

Point = Tuple[float, float]

MAX_OFFSET_FRACTION = 0.12   # ofset en fazla ekran genişliğinin bu oranı kadar olabilir
LEARN_RATE = 0.25            # her seçimde farkın ne kadarı ofsete eklenir
OUTLIER_FRACTION = 0.10      # şu anki düzeltmeden bu kadar farklı bir seçim yok sayılır
MIN_OUTLIER_PX = 120.0


class DriftCorrector:
    """Bakış tahmininin sabit kaymasını düzelten ofseti tutar."""

    def __init__(self, screen_size: Tuple[int, int]) -> None:
        """Ofset sıfırdan başlar; sınırlar ekran boyutuna göre hesaplanır."""
        width, _ = screen_size
        self.max_offset = MAX_OFFSET_FRACTION * width
        self.outlier_px = max(MIN_OUTLIER_PX, OUTLIER_FRACTION * width)
        self.offset = np.zeros(2)
        self.learned_count = 0
        self.ignored_count = 0

    def apply(self, point: Point) -> Point:
        """Model tahminine ofseti ekler."""
        return float(point[0] + self.offset[0]), float(point[1] + self.offset[1])

    def _clamp(self, offset: np.ndarray) -> np.ndarray:
        """Ofseti izin verilen en büyük uzunluğa sınırlar."""
        length = float(np.hypot(*offset))
        return offset if length <= self.max_offset else offset * (self.max_offset / length)

    def anchor(self, raw_points: Sequence[Point], target: Point) -> Optional[float]:
        """Hızlı düzelt: hedefe bakarken alınan ham tahminlerle ofseti doğrudan ayarlar.

        Ham tahminlerin medyanı alınır (göz kırpma ve titremeden etkilenmesin).
        Uygulanan düzeltmenin büyüklüğünü (piksel) döndürür; veri yoksa None.
        """
        if len(raw_points) == 0:
            return None
        median = np.median(np.asarray(raw_points, dtype=float), axis=0)
        self.offset = self._clamp(np.asarray(target, dtype=float) - median)
        return float(np.hypot(*self.offset))

    def learn(self, raw_points: Sequence[Point], target: Point) -> bool:
        """Bir bakarak seçimden ofseti yavaşça günceller. Öğrenildiyse True döner."""
        if len(raw_points) < 5:
            return False
        median = np.median(np.asarray(raw_points, dtype=float), axis=0)
        wanted = np.asarray(target, dtype=float) - median
        if np.hypot(*(wanted - self.offset)) > self.outlier_px:
            self.ignored_count += 1
            return False
        self.offset = self._clamp(self.offset + LEARN_RATE * (wanted - self.offset))
        self.learned_count += 1
        return True

    def reset(self) -> None:
        """Ofseti sıfırlar (yeni kalibrasyonda)."""
        self.offset = np.zeros(2)
        self.learned_count = 0
        self.ignored_count = 0
