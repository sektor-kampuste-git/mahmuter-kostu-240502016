"""Henüz yazılmamış modlar için geçici ekran.

Sonraki aşamalarda her mod kendi dosyasıyla (recipe.py, sheet_music.py,
reading.py) bu ekranın yerini alacak.
"""

import pygame

from screens.base import ModeScreen
from ui import theme
from ui.widgets import draw_text_center


class PlaceholderScreen(ModeScreen):
    """Sadece başlık ve 'yakında' yazısı gösteren mod ekranı."""

    def __init__(self, app, title: str) -> None:
        """Mod başlığını saklar."""
        super().__init__(app)
        self.title = title

    def draw_mode(self, surface: pygame.Surface) -> None:
        """Ortaya bilgilendirme yazısını çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        draw_text_center(surface, "Bu mod bir sonraki aşamada eklenecek.", fonts.body_large,
                         theme.INK, (width // 2, height // 2))
        seconds = self.app.settings.menu_dwell_seconds
        draw_text_center(surface, f"Menüye dönmek için sol üstteki butona {seconds:g} saniye bakın.",
                         fonts.body, theme.INK_SOFT, (width // 2, height // 2 + fonts.px(70)))
