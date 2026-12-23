"""Göz molası: ekrana gerçekten bakılan süreyi ve göz kırpma sıklığını ölçer.

"20-20-20" önerisi: 20 dakikada bir, yaklaşık 6 metre uzağa en az 20 saniye bakmak. Sıradan mola
hatırlatıcıları yalnızca saate bakar. Burada kamera zaten açık olduğu için:
- Süre yalnızca kullanıcı ekrana bakarken ilerler (mutfağa gidip gelen kişi boşuna uyarılmaz).
- Kullanıcı kendiliğinden 20 saniye uzaklaştıysa mola yapılmış sayılır.

Göz kırpma sayısı tıbbi bir ölçüm değildir ve "normal" bir sınırla karşılaştırılmaz: araştırmalarda
sonuçlar çelişkili (ekranda azaldığını bulan da var, okunan metnin zorluğuna bağlayan da). Bu yüzden
yalnızca kişinin kendi oturumundaki değişimi gösterilir. Kamera saniyede ~15 kare okuduğu için çok
kısa kırpmalar kaçabilir; değer gerçekten biraz düşük çıkabilir.
"""

from collections import deque
from typing import Deque, Optional

BREAK_SECONDS = 20.0          # molanın süresi; bu kadar uzaklaşmak da mola sayılır
RATE_WINDOW_SECONDS = 120.0   # göz kırpma sıklığı son 2 dakikadan hesaplanır
MIN_RATE_SECONDS = 45.0       # bundan kısa ölçümde sıklık gösterilmez


class EyeHealth:
    """Ekrana bakma süresi, mola zamanı ve göz kırpma sıklığı."""

    def __init__(self, break_minutes: float = 20.0) -> None:
        """break_minutes: kaç dakika ekrana bakınca mola önerilsin."""
        self.break_after = break_minutes * 60.0
        self.screen_seconds = 0.0          # uygulama açıldığından beri ekrana bakılan süre
        self.since_break = 0.0             # son moladan beri ekrana bakılan süre
        self.breaks_taken = 0
        self.first_rate: Optional[float] = None  # oturumun ilk 2 dakikasındaki sıklık
        self._away_seconds = 0.0
        self._blinks: Deque[float] = deque()     # kırpma anları (ekrana bakma süresi cinsinden)

    def update(self, dt: float, looking: bool) -> None:
        """Bir kare ilerletir. looking: kullanıcı şu anda ekrana bakıyor mu."""
        if not looking:
            self._away_seconds += dt
            if self._away_seconds >= BREAK_SECONDS:
                self.since_break = 0.0
            return
        self._away_seconds = 0.0
        self.screen_seconds += dt
        self.since_break += dt
        while self._blinks and self._blinks[0] < self.screen_seconds - RATE_WINDOW_SECONDS:
            self._blinks.popleft()
        if self.first_rate is None and self.screen_seconds >= RATE_WINDOW_SECONDS:
            self.first_rate = self.blink_rate

    def add_blink(self) -> None:
        """Bir göz kırpma kaydeder."""
        self._blinks.append(self.screen_seconds)

    @property
    def blink_rate(self) -> Optional[float]:
        """Dakikadaki göz kırpma sayısı; yeterli ölçüm yoksa None."""
        window = min(self.screen_seconds, RATE_WINDOW_SECONDS)
        if window < MIN_RATE_SECONDS:
            return None
        return len(self._blinks) * 60.0 / window

    @property
    def break_due(self) -> bool:
        """Mola zamanı geldi mi?"""
        return self.since_break >= self.break_after

    def finish_break(self) -> None:
        """Mola tamamlandı: süreyi sıfırlar."""
        self.since_break = 0.0
        self.breaks_taken += 1

    def summary(self) -> str:
        """Göz kırpma sıklığını tek cümleyle anlatır (ölçüm yoksa boş)."""
        rate = self.blink_rate
        if rate is None:
            return ""
        text = f"Göz kırpma: dakikada {rate:.0f}"
        if self.first_rate is not None and self.screen_seconds >= 2 * RATE_WINDOW_SECONDS:
            text += f" (oturumun başında {self.first_rate:.0f})"
        return text
