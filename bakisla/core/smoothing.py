"""Bakış noktasındaki titremeyi azaltan yumuşatma filtresi.

İki adım uygulanır:
1. Son birkaç noktanın medyanı alınır: tek karelik ani sıçramalar silinir.
2. Üstel hareketli ortalama (EMA): nokta yeni konuma yavaşça kayar.
"""

from collections import deque
from typing import Deque, Optional, Tuple

import numpy as np

Point = Tuple[float, float]


class GazeSmoother:
    """Ham bakış noktalarını yumuşatır."""

    def __init__(self, alpha: float = 0.25, window: int = 5) -> None:
        """alpha: 0-1 arası; küçük değer daha yumuşak ama daha yavaş takip demek."""
        self.alpha = alpha
        self._recent: Deque[Point] = deque(maxlen=window)
        self._value: Optional[np.ndarray] = None

    def update(self, point: Point) -> Point:
        """Yeni ham noktayı ekler ve yumuşatılmış noktayı döndürür."""
        self._recent.append(point)
        median = np.median(np.array(self._recent), axis=0)
        if self._value is None:
            self._value = median
        else:
            self._value = self._value + self.alpha * (median - self._value)
        return float(self._value[0]), float(self._value[1])

    def reset(self) -> None:
        """Geçmişi temizler (yüz kaybolunca veya kalibrasyondan sonra)."""
        self._recent.clear()
        self._value = None
