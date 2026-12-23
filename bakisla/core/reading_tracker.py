"""Okuma takibi: hangi paragrafa ne kadar bakıldığını ve kaç kez geri dönüldüğünü ölçer.

Webcam ile kelime düzeyinde takip mümkün olmadığı için paragraf düzeyinde çalışılır.

Tanımlar:
- Bakış süresi: bakışın paragrafın üzerinde kaldığı toplam süre.
- Geri dönüş: daha aşağıdaki bir paragraftan bu paragrafa geri gelinmesi.
  (Okurken anlaşılmayan yere dönmek, zorlanmanın tipik bir işaretidir.)
- Titreme yüzünden paragraf sınırında gidip gelmeyi saymamak için bakış
  yeni paragrafta en az SETTLE_SECONDS kalmadan paragraf değişmiş sayılmaz.
"""

from dataclasses import dataclass
from typing import List, Optional

SETTLE_SECONDS = 0.35   # Yeni paragrafa geçmiş saymak için gereken süre
SLOW_FACTOR = 2.0       # Beklenen sürenin kaç katı "çok uzun" sayılır
MIN_HELP_SECONDS = 8.0  # Çok kısa paragraflarda yardımın hemen çıkmaması için alt sınır
RETURN_LIMIT = 3        # Bu kadar geri dönüşte yardım önerilir


@dataclass
class ParagraphStats:
    """Bir paragrafın okuma istatistikleri."""

    word_count: int
    expected_seconds: float
    total_seconds: float = 0.0
    returns: int = 0
    visits: int = 0
    simplified: bool = False  # Basit anlatım gösterildi mi?

    @property
    def is_slow(self) -> bool:
        """Paragrafa beklenenden çok uzun bakıldıysa True."""
        return self.total_seconds > max(MIN_HELP_SECONDS, SLOW_FACTOR * self.expected_seconds)

    @property
    def needs_help(self) -> bool:
        """Çok uzun bakıldıysa veya 3+ kez geri dönüldüyse True."""
        return self.is_slow or self.returns >= RETURN_LIMIT


class ReadingTracker:
    """Her karede bakılan paragrafı alıp istatistikleri günceller."""

    def __init__(self, word_counts: List[int], words_per_minute: float) -> None:
        """Her paragraf için beklenen okuma süresini kelime sayısından hesaplar."""
        words_per_second = words_per_minute / 60.0
        self.stats = [ParagraphStats(w, w / words_per_second) for w in word_counts]
        self.current: Optional[int] = None   # Şu an okunduğu kabul edilen paragraf
        self._last: Optional[int] = None     # En son okunan paragraf (bakış dışarı çıksa da hatırlanır)
        self._candidate: Optional[int] = None
        self._candidate_time = 0.0

    def update(self, index: Optional[int], dt: float) -> None:
        """Bu karede bakılan paragrafı (yoksa None) bildirir."""
        if index != self._candidate:
            self._candidate = index
            self._candidate_time = 0.0
        self._candidate_time += dt

        if self._candidate == self.current:
            if self.current is not None:
                self.stats[self.current].total_seconds += dt
            return

        if self._candidate_time < SETTLE_SECONDS:
            return

        # Bakış yeni yerde yeterince kaldı: paragraf değişti.
        self.current = self._candidate
        if self.current is None:
            return
        stats = self.stats[self.current]
        if self._last is not None and self._last > self.current:
            stats.returns += 1
        stats.visits += 1
        stats.total_seconds += self._candidate_time  # bekleme süresini de say
        self._last = self.current

    @property
    def last_read(self) -> Optional[int]:
        """En son okunan paragraf; bakış metinden ayrılsa da hatırlanır."""
        return self._last

    @property
    def total_seconds(self) -> float:
        """Tüm paragraflara bakılan toplam süre."""
        return sum(s.total_seconds for s in self.stats)
