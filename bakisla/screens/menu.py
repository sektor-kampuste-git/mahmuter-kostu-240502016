"""Ana menü: üç büyük kutu, bakarak mod seçilir."""

from typing import List, Optional, Tuple

import pygame

from screens.base import Point, Screen
from ui import theme
from ui.widgets import GazeButton, draw_text_center

# (ekran adı, başlık, açıklama)
MODES: List[Tuple[str, str, str]] = [
    ("recipe", "Tarif Asistanı", "Mutfakta eller doluyken tarifi adım adım takip edin."),
    ("sheet", "Nota Çevirici", "Çalarken nota sayfasını bakarak çevirin."),
    ("reading", "Okuma Asistanı", "Zorlandığınız paragrafı fark edip daha basit anlatır."),
]


class MenuScreen(Screen):
    """Mod seçim ekranı."""

    def __init__(self, app) -> None:
        """Üç mod kutusunu ekrana eşit aralıklarla yerleştirir."""
        super().__init__(app)
        width, height = app.screen_size
        fonts = app.fonts
        gap = fonts.px(48)
        side = int(width * 0.06)
        box_w = (width - side * 2 - gap * 2) // 3
        box_h = int(height * 0.48)
        top = int(height * 0.27)

        self._targets: List[Tuple[GazeButton, str]] = []
        for i, (screen_name, title, description) in enumerate(MODES):
            rect = pygame.Rect(side + i * (box_w + gap), top, box_w, box_h)
            button = GazeButton(rect, title, description)
            self.buttons.append(button)
            self._targets.append((button, screen_name))

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Bakılan kutunun seçim süresini ilerletir; dolunca o moda geçer."""
        for button, screen_name in self._targets:
            if button.update(gaze, dt, self.app.settings.dwell_seconds):
                self.app.go_to(screen_name)
                return

    def draw(self, surface: pygame.Surface) -> None:
        """Başlığı, mod kutularını ve alt bilgi satırını çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        surface.fill(theme.BACKGROUND)

        draw_text_center(surface, "Bakışla", fonts.title, theme.INK, (width // 2, int(height * 0.11)))
        draw_text_center(surface, "Bir modu açmak için kutusuna bakın.", fonts.body,
                         theme.INK_SOFT, (width // 2, int(height * 0.11) + fonts.px(70)))

        for button in self.buttons:
            button.draw(surface, fonts)

        dwell = self.app.settings.dwell_seconds
        footer = (f"Seçim süresi: {dwell:.2f} sn  (+ / - ile değiştir)      "
                  "C: yeniden kalibre et      M: menü      Q: çıkış")
        draw_text_center(surface, footer, fonts.small, theme.INK_SOFT, (width // 2, int(height * 0.88)))
