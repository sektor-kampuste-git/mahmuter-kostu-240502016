"""Sesli uyarı. Ses dosyası kullanmak yerine bip sesi NumPy ile üretilir."""

import numpy as np
import pygame

TONE_HZ = 880
BEEP_SECONDS = 0.18
GAP_SECONDS = 0.12
BEEP_COUNT = 3
VOLUME = 0.5


def _make_wave(sample_rate: int, channels: int) -> np.ndarray:
    """Art arda üç kısa bipten oluşan ses dalgasını üretir."""
    t = np.arange(int(sample_rate * BEEP_SECONDS)) / sample_rate
    tone = np.sin(2 * np.pi * TONE_HZ * t)
    # Başta ve sonda 10 ms yumuşak geçiş: "çıt" sesini önler.
    fade = np.clip(np.minimum(t, BEEP_SECONDS - t) / 0.01, 0.0, 1.0)
    beep = tone * fade
    silence = np.zeros(int(sample_rate * GAP_SECONDS))
    wave = np.concatenate([beep, silence] * BEEP_COUNT)
    data = (wave * VOLUME * 32767).astype(np.int16)
    if channels > 1:
        data = np.repeat(data[:, None], channels, axis=1)
    return np.ascontiguousarray(data)


class Beeper:
    """Uyarı sesini çalar. Ses kartı yoksa sessizce çalışmaya devam eder."""

    def __init__(self) -> None:
        """Ses sistemini hazırlayıp uyarı sesini oluşturur."""
        self.enabled = True  # Ayarlar ekranından kapatılabilir
        self._sound = None
        try:
            if pygame.mixer.get_init() is None:
                pygame.mixer.init()
            sample_rate, _size, channels = pygame.mixer.get_init()
            self._sound = pygame.sndarray.make_sound(_make_wave(sample_rate, channels))
        except Exception as exc:  # Ses aygıtı yoksa veya biçim desteklenmiyorsa
            print(f"[ses] Uyarı sesi hazırlanamadı, sessiz devam ediliyor: {exc}")
            self._sound = None

    @property
    def available(self) -> bool:
        """Ses çalınabiliyorsa True."""
        return self._sound is not None

    def play(self) -> None:
        """Uyarı sesini bir kez çalar."""
        if self._sound is not None and self.enabled:
            self._sound.play()
