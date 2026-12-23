"""Mutfak zamanlayıcısı (geri sayım) ve aynı anda çalışan zamanlayıcılar.

Süre, kare sayısına göre değil gerçek saate (time.monotonic) göre hesaplanır.
Böylece program bir an yavaşlasa bile zamanlayıcı geri kalmaz.
"""

import time
from typing import Hashable, List, Optional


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
        self.owner: Hashable = None  # Zamanlayıcıyı başlatan adım
        self._end_time = 0.0

    def start(self, seconds: float, label: str = "", owner: Hashable = None,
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


class TimerBoard:
    """Aynı anda çalışan birkaç zamanlayıcı (ör. çorba kaynarken pilavın demlenmesi)."""

    def __init__(self, limit: int = 3) -> None:
        """limit: aynı anda en fazla kaç zamanlayıcı çalışabilir."""
        self.limit = limit
        self.timers: List[CountdownTimer] = []

    def start(self, seconds: float, label: str, owner: Hashable, now: Optional[float] = None) -> bool:
        """Yeni zamanlayıcı başlatır; yer yoksa veya bu adımın zamanlayıcısı varsa False döner."""
        if len(self.timers) >= self.limit or self.find(owner) is not None:
            return False
        timer = CountdownTimer()
        timer.start(seconds, label=label, owner=owner, now=now)
        self.timers.append(timer)
        return True

    def find(self, owner: Hashable) -> Optional[CountdownTimer]:
        """Verilen adımın zamanlayıcısı (yoksa None)."""
        return next((t for t in self.timers if t.owner == owner), None)

    def finished(self) -> Optional[CountdownTimer]:
        """Süresi dolmuş ve henüz kapatılmamış ilk zamanlayıcı."""
        return next((t for t in self.timers if t.state == CountdownTimer.FINISHED), None)

    def running(self) -> List[CountdownTimer]:
        """Çalışan zamanlayıcılar, önce bitecek olan başta."""
        active = [t for t in self.timers if t.state == CountdownTimer.RUNNING]
        return sorted(active, key=lambda t: t.remaining())

    def update(self, now: Optional[float] = None) -> List[CountdownTimer]:
        """Süresi bu çağrıda dolan zamanlayıcıları döndürür."""
        return [t for t in self.timers if t.update(now)]

    def remove(self, timer: CountdownTimer) -> None:
        """Zamanlayıcıyı iptal eder veya bitmiş uyarısını kapatır."""
        if timer in self.timers:
            self.timers.remove(timer)
