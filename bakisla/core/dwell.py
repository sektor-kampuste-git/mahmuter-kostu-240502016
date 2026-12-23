"""Bakarak seçim (dwell) mantığı.

Kullanıcı bir hedefe bakarken ilerleme 0'dan 1'e dolar; 1 olunca seçim yapılır.
Bakış hedeften kısa süre kayarsa ilerleme hemen sıfırlanmaz, yavaşça azalır.
Bu sayede webcam titremesi seçimi bozmaz.
Seçimden sonra kullanıcı hedeften bakışını çekmeden tekrar seçim yapılmaz;
böylece aynı butona bakmaya devam edince art arda seçim olmaz.
"""


class DwellTimer:
    """Bir hedefe ne kadar süre bakıldığını takip eder."""

    def __init__(self, decay_speed: float = 1.5) -> None:
        """decay_speed: bakış kayınca ilerlemenin dolma hızına göre kaç kat hızlı azalacağı."""
        self.decay_speed = decay_speed
        self.progress = 0.0
        self._armed = True

    def update(self, is_looking: bool, dt: float, duration: float) -> bool:
        """Bir kare ilerletir. Seçim tamamlandıysa True döner."""
        if not is_looking:
            self._armed = True
            self.progress = max(0.0, self.progress - dt / duration * self.decay_speed)
            return False

        if not self._armed:
            return False

        self.progress = min(1.0, self.progress + dt / duration)
        if self.progress >= 1.0:
            self.progress = 0.0
            self._armed = False
            return True
        return False

    def complete(self) -> None:
        """Hedefe bir sonraki bakışta hemen seçilmesini sağlar (göz kapatarak seçim)."""
        self.progress = 1.0
        self._armed = True

    def reset(self) -> None:
        """İlerlemeyi sıfırlar."""
        self.progress = 0.0
        self._armed = True

    def disarm(self) -> None:
        """Kullanıcı bakışını çekene kadar seçimi kilitler (ekran değişince kullanılır)."""
        self.progress = 0.0
        self._armed = False
