"""Akan sayfa: nota sayfasını bakışa göre yarım yarım yenileyen mantık.

Köşeye bakarak çevirmek, müzisyenin gözünü notadan ayırmasını gerektirir. Bunun yerine sayfa ikiye
bölünür ve her zaman BAKILMAYAN yarı yenilenir:

    1. sayfa okunuyor     alt yarı okunurken      üst yarıya geçince
    ┌─────────┐           ┌─────────┐             ┌─────────┐
    │ 1 üst   │           │ 2 üst   │ yenilendi   │ 2 üst   │ okunuyor
    ├─────────┤    ──>    ├─────────┤      ──>    ├─────────┤
    │ 1 alt   │           │ 1 alt   │ okunuyor    │ 2 alt   │ yenilendi
    └─────────┘           └─────────┘             └─────────┘

Okunan yarı hiç değişmediği için çalmak bölünmez. Fikir forScore'daki yarım sayfa çevirmeden ve
Tabone, Bonnici, Cristina (2020), "Automated Page Turner for Musicians" çalışmasından geliyor.
Webcam için uygun: yarım sayfa ~500 piksel, bakış hatası ise ~150 pikseldir.

Bakış sayfanın dışındayken (enstrümana, seyirciye) sayaçlar durur, hiçbir şey değişmez.
"""

from typing import Optional, Sequence

import numpy as np

UPPER_LIMIT = 0.42            # sayfanın üstünden bu orana kadar "üst yarı"
LOWER_LIMIT = 0.60            # bu orandan aşağısı "alt yarı"; arası kararsız bölge
READ_LOWER_SECONDS = 1.5      # alt yarıda bu kadar okununca üst yarı yenilenir
READ_UPPER_SECONDS = 1.0      # üst yarıda bu kadar okununca alt yarı yenilenir
SPLIT_RANGE = (0.42, 0.58)    # bölme çizgisi sayfanın bu bölgesinde aranır


class HalfPageFlow:
    """Üst ve alt yarıda hangi sayfaların görüneceğini tutar."""

    def __init__(self, page_count: int) -> None:
        """İlk sayfadan başlar."""
        self.page_count = page_count
        self.upper = 0
        self.lower = 0
        self._upper_time = 0.0
        self._lower_time = 0.0

    @property
    def is_split(self) -> bool:
        """İki yarı farklı sayfaları mı gösteriyor?"""
        return self.upper != self.lower

    def go_to(self, page: int) -> None:
        """İki yarıyı da verilen sayfaya getirir (butonla çevirme)."""
        self.upper = self.lower = max(0, min(page, self.page_count - 1))
        self._upper_time = self._lower_time = 0.0

    def update(self, position: Optional[float], dt: float) -> bool:
        """position: bakışın sayfadaki dikey yeri (0 üst, 1 alt), sayfada değilse None.

        Bir yarı yenilendiyse True döner.
        """
        if position is None:
            return False
        if position <= UPPER_LIMIT:
            self._upper_time += dt
            self._lower_time = 0.0
        elif position >= LOWER_LIMIT:
            self._lower_time += dt
        if self.is_split:
            if self._upper_time >= READ_UPPER_SECONDS:
                self.lower = self.upper
                self._lower_time = 0.0
                return True
            return False
        # Alt yarıya, üst yarı okunduktan sonra geçilmiş olmalı: sayfa yeni açılmışken yanlışlıkla
        # aşağı bakmak sayfayı değiştirmesin.
        read_upper = self._upper_time >= READ_UPPER_SECONDS
        if read_upper and self._lower_time >= READ_LOWER_SECONDS and self.upper + 1 < self.page_count:
            self.upper += 1
            self._upper_time = 0.0
            return True
        return False


def ink_profile(gray: np.ndarray) -> np.ndarray:
    """Her piksel satırındaki mürekkep miktarı (0 = tamamen beyaz)."""
    return (255.0 - np.asarray(gray, dtype=np.float64)).mean(axis=1)


def quiet_row(profiles: Sequence[np.ndarray]) -> int:
    """Sayfanın ortasına yakın, bütün sayfalarda en boş olan satırı bulur.

    Sayfa tam ortadan bölünürse çizgi bir dizeğin üstüne gelebilir. Bunun yerine iki dizek
    arasındaki boşluk aranır; birkaç yer eşit derecede boşsa ortaya en yakını seçilir.
    """
    height = min(len(p) for p in profiles)
    total = np.sum([p[:height] for p in profiles], axis=0)
    window = max(3, int(height * 0.03))
    smooth = np.convolve(total, np.ones(window) / window, mode="same")
    low, high = int(height * SPLIT_RANGE[0]), int(height * SPLIT_RANGE[1])
    rows = np.arange(low, max(low + 1, high))
    distance = np.abs(rows - height / 2) / height
    return int(rows[np.argmin(smooth[rows] + distance)])
