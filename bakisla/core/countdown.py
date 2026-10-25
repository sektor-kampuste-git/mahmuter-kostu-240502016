"""Mutfak zamanlayıcısı (geri sayım).

Süre, kare sayısına göre değil gerçek saate (time.monotonic) göre hesaplanır.
Böylece program bir an yavaşlasa bile zamanlayıcı geri kalmaz.
"""

import time
from typing import Optional


def format_seconds(seconds: float) -> str:
    """Saniyeyi DD:SS biçiminde yazıya çevirir (ör. 125 -> '02:05')."""
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


class CountdownTimer:
    """Başlatılabilen, iptal edilebilen ve bitince haber veren geri sayım."""

    IDLE = "idle"
    RUNNING = "running"
    FINISHED = "finished"

    def __init__(self) -> None:
        """Boş (çalışmayan) bir zamanlayıcı oluşturur."""
        self.state = self.IDLE
        self.duration = 0.0
        self.label = ""
        self.owner: Optional[int] = None  # Zamanlayıcıyı başlatan adımın numarası
        self._end_time = 0.0

    def start(self, seconds: float, label: str = "", owner: Optional[int] = None,
              now: Optional[float] = None) -> None:
        """Verilen süre için geri sayımı başlatır."""
        now = time.monotonic() if now is None else now
        self.duration = float(seconds)
        self.label = label
        self.owner = owner
        self._end_time = now + self.duration
        self.state = self.RUNNING

    def remaining(self, now: Optional[float] = None) -> float:
        """Kalan süre (saniye). Çalışmıyorsa 0."""
        if self.state != self.RUNNING:
            return 0.0
        now = time.monotonic() if now is None else now
        return max(0.0, self._end_time - now)

    def update(self, now: Optional[float] = None) -> bool:
        """Süre bu çağrıda dolduysa True döner (sadece bir kez)."""
        if self.state == self.RUNNING and self.remaining(now) <= 0:
            self.state = self.FINISHED
            return True
        return False

    def reset(self) -> None:
        """Zamanlayıcıyı iptal eder veya bitmiş uyarıyı kapatır."""
        self.state = self.IDLE
        self.owner = None
        self.label = ""

    @property
    def is_active(self) -> bool:
        """Çalışıyor ya da bitip kapatılmayı bekliyorsa True."""
        return self.state != self.IDLE
