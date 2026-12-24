"""Renkler ve yazı tipleri. Tüm ekranlar görünümü buradan alır.

İki palet var: açık (kağıt tonunda zemin) ve koyu (gece kullanımı, göz yormasın diye).
Ekranlar renkleri her çizimde `theme.ACCENT` gibi okuduğu için `apply_theme` ile palet
değişince bütün ekranlar bir sonraki karede yeni renklerle çizilir.

Her modun kendi vurgu rengi var (tarif: kiremit, nota: mavi, okuma: yeşil, konuşma: gül kurusu). Menüde kutular,
modların içinde de başlık çizgisi bu renkle çizilir; böylece kullanıcı hangi modda olduğunu
renginden de tanır.
"""

import pygame

PALETTES = {
    "açık": {
        "BACKGROUND": (243, 239, 230), "BACKGROUND_SHADE": (235, 229, 217),
        "SURFACE": (251, 249, 244), "SURFACE_ACTIVE": (232, 241, 237), "SHADOW": (222, 214, 200),
        "BORDER": (214, 207, 194), "INK": (34, 38, 43), "INK_SOFT": (107, 111, 118),
        "ACCENT": (47, 111, 98), "ACCENT_SOFT": (164, 199, 189),
        "WARNING": (184, 76, 52), "WARNING_SOFT": (246, 226, 218), "CURSOR": (47, 111, 98),
    },
    "koyu": {
        "BACKGROUND": (24, 27, 31), "BACKGROUND_SHADE": (31, 35, 40),
        "SURFACE": (36, 40, 46), "SURFACE_ACTIVE": (35, 58, 53), "SHADOW": (14, 16, 19),
        "BORDER": (62, 68, 76), "INK": (232, 234, 236), "INK_SOFT": (152, 158, 166),
        "ACCENT": (110, 196, 170), "ACCENT_SOFT": (52, 96, 86),
        "WARNING": (240, 140, 110), "WARNING_SOFT": (70, 40, 34), "CURSOR": (110, 196, 170),
    },
}
MODE_COLORS = {
    "açık": {"recipe": (196, 98, 60), "sheet": (64, 98, 168), "reading": (47, 111, 98),
             "speech": (166, 62, 108), "tools": (120, 104, 160)},
    "koyu": {"recipe": (236, 146, 108), "sheet": (130, 164, 232), "reading": (110, 196, 170),
             "speech": (232, 140, 178), "tools": (178, 160, 226)},
}

# Başlangıç değerleri (açık tema); apply_theme bunları günceller.
BACKGROUND = BACKGROUND_SHADE = SURFACE = SURFACE_ACTIVE = SHADOW = BORDER = (0, 0, 0)
INK = INK_SOFT = ACCENT = ACCENT_SOFT = WARNING = WARNING_SOFT = CURSOR = (0, 0, 0)
MODE = dict(MODE_COLORS["açık"])
CURRENT = "açık"

FONT_NAMES = "segoeui,calibri,arial,dejavusans"


def apply_theme(name: str) -> None:
    """Paleti değiştirir: modüldeki renk sabitleri yeni paletin değerlerini alır."""
    global CURRENT, MODE
    name = name if name in PALETTES else "açık"
    globals().update(PALETTES[name])
    MODE = dict(MODE_COLORS[name])
    CURRENT = name


def mix(a: tuple, b: tuple, t: float) -> tuple:
    """İki rengi t oranında karıştırır (0 = a, 1 = b); geçiş animasyonları için."""
    t = max(0.0, min(1.0, t))
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


apply_theme("açık")


class Fonts:
    """Ekran yüksekliğine göre ölçeklenmiş yazı tiplerini tutar."""

    def __init__(self, screen_height: int) -> None:
        """Yazı boyutlarını 1080p ekrana göre oranlayarak oluşturur."""
        scale = screen_height / 1080.0
        self.scale = scale
        self.title = pygame.font.SysFont(FONT_NAMES, int(64 * scale), bold=True)
        self.heading = pygame.font.SysFont(FONT_NAMES, int(42 * scale), bold=True)
        self.step = pygame.font.SysFont(FONT_NAMES, int(58 * scale))
        self.body_large = pygame.font.SysFont(FONT_NAMES, int(46 * scale))
        self.body = pygame.font.SysFont(FONT_NAMES, int(30 * scale))
        self.small = pygame.font.SysFont(FONT_NAMES, int(22 * scale))
        self.button = pygame.font.SysFont(FONT_NAMES, int(30 * scale), bold=True)

    def px(self, value: float) -> int:
        """1080p için verilen piksel değerini mevcut ekrana göre ölçekler."""
        return max(1, int(value * self.scale))
