"""Göz molası: 20 saniye boyunca ekrana BAKMAMAYI bekleyen ekran.

Mola hatırlatıcıları genelde bir geri sayım gösterir; kullanıcı da geri sayıma, yani yine ekrana
bakar. Burada süre yalnızca kullanıcı ekrana bakmıyorken ilerler: başını çevirip uzağa bakınca,
kalkınca ya da gözlerini kapatınca. Ekrana dönünce süre durur. Bitince ses çalar, çünkü kullanıcı
o sırada ekranı görmüyor olmalı. Mola sonunda oturuş değişmiş olacağı için hızlı düzelt açılır.
"""

from typing import Optional

import pygame

from core.eye_health import BREAK_SECONDS
from screens.base import Point, Screen
from ui import theme
from ui.widgets import GazeButton, draw_ring, draw_text_center

BACK_STABLE_SECONDS = 1.0   # mola bitince kullanıcı bu kadar süre ekrana bakınca devam edilir


class EyeBreakScreen(Screen):
    """Ekrana bakılmadığı sürece ilerleyen 20 saniyelik mola."""

    show_cursor = False
    show_pose_warning = False
    show_face_warning = False

    def __init__(self, app) -> None:
        """Vazgeç butonunu sol alt köşeye yerleştirir."""
        super().__init__(app)
        fonts = app.fonts
        _, height = app.screen_size
        rect = pygame.Rect(fonts.px(24), height - fonts.px(24 + 130), fonts.px(300), fonts.px(130))
        self.cancel_button = GazeButton(rect, "Şimdi değil")
        self.add_buttons(self.cancel_button)
        self.return_to = "menu"
        self.rested = 0.0
        self._back_time = 0.0

    def on_enter(self, **kwargs) -> None:
        """Molayı baştan başlatır; bitince dönülecek ekranı saklar."""
        super().on_enter(**kwargs)
        self.return_to = kwargs.get("return_to", "menu")
        self.rested = 0.0
        self._back_time = 0.0

    @property
    def finished(self) -> bool:
        """20 saniye doldu mu?"""
        return self.rested >= BREAK_SECONDS

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Ekrana bakılmıyorsa süreyi ilerletir; bitince kullanıcının dönmesini bekler."""
        # Fare modunda bakış ölçülmez; süre kendiliğinden ilerler.
        looking = self.app.gaze_tracker.looking and not self.app.mouse_mode
        if self.finished:
            self._back_time = self._back_time + dt if looking or self.app.mouse_mode else 0.0
            if self._back_time >= BACK_STABLE_SECONDS:
                self.app.finish_break(self.return_to)
            return
        if self.cancel_button.update(gaze, dt, self.app.settings.dwell_seconds):
            self.app.skip_break(self.return_to)
            return
        if not looking:
            self.rested += dt
            if self.finished:
                self.app.sound.play()

    def draw(self, surface: pygame.Surface) -> None:
        """Kalan süreyi halkayla ve ne yapılacağını büyük yazıyla gösterir."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        surface.fill(theme.BACKGROUND)
        center = (width // 2, int(height * 0.60))
        looking = self.app.gaze_tracker.looking and not self.app.mouse_mode
        if self.finished:
            title, note = "Mola bitti", "Devam etmek için ekrana dönün."
        else:
            title = "Gözlerinizi dinlendirin"
            note = "Başınızı çevirip uzağa bakın ya da gözlerinizi kapatın. Bitince ses çalar."
        draw_text_center(surface, title, fonts.title, theme.INK, (width // 2, int(height * 0.18)))
        draw_text_center(surface, note, fonts.body, theme.INK_SOFT, (width // 2, int(height * 0.18) + fonts.px(75)))

        progress = min(1.0, self.rested / BREAK_SECONDS)
        color = theme.WARNING if looking and not self.finished else theme.ACCENT
        draw_ring(surface, center, fonts.px(150), fonts.px(14), progress, color, theme.BORDER)
        remaining = max(0, int(BREAK_SECONDS - self.rested + 0.99))
        draw_text_center(surface, str(remaining), fonts.title, color, center)
        if looking and not self.finished:
            draw_text_center(surface, "Ekrana bakarken süre ilerlemez", fonts.body, theme.WARNING,
                             (center[0], center[1] + fonts.px(200)))
        summary = self.app.eye_health.summary()
        if summary:
            draw_text_center(surface, summary, fonts.small, theme.INK_SOFT, (width // 2, height - fonts.px(40)))
        if not self.finished:
            self.cancel_button.draw(surface, fonts)
