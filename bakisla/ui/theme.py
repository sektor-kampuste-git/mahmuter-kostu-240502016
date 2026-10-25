"""Renkler ve yazı tipleri. Tüm ekranlar görünümü buradan alır."""

import pygame

# Renk paleti: kağıt tonunda zemin, koyu mürekkep rengi yazı, tek bir vurgu rengi.
BACKGROUND = (243, 239, 230)
SURFACE = (251, 249, 244)
SURFACE_ACTIVE = (232, 241, 237)
BORDER = (214, 207, 194)
INK = (34, 38, 43)
INK_SOFT = (107, 111, 118)
ACCENT = (47, 111, 98)
ACCENT_SOFT = (164, 199, 189)
WARNING = (184, 76, 52)
WARNING_SOFT = (246, 226, 218)
CURSOR = (47, 111, 98)

FONT_NAMES = "segoeui,calibri,arial,dejavusans"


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
