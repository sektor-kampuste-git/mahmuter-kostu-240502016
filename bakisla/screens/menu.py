"""Ana menü: dört büyük mod kutusu ve altta sık kullanılan araçlar; hepsi bakarak seçilir.

Kutuların büyük olmasının sebebi webcam'in hassasiyetinin düşük olması. Araç butonları
(Ayarlar, Göz molası, Hızlı düzelt, Yeniden kalibre et) daha küçük ve kutulardan ayrı bir sırada durur.
Arka planda çok yavaş kayan yumuşak daireler menüye canlılık verir; dikkat dağıtmasın diye
renkleri zemine çok yakındır.
"""

import math
import time
from typing import List, Optional, Tuple

import pygame

from screens.base import Point, Screen
from ui import theme
from ui.widgets import GazeButton, draw_text_center

# (ekran adı, başlık, açıklama, ikon)
MODES: List[Tuple[str, str, str, str]] = [
    ("recipe", "Tarif Asistanı", "Mutfakta eller doluyken tarifi adım adım takip edin.", "pot"),
    ("sheet", "Nota Çevirici", "Çalarken nota sayfasını bakarak çevirin.", "note"),
    ("reading", "Okuma Asistanı", "Zorlandığınız yeri fark edip yerel yapay zekâ ile açıklar.", "book"),
    ("speech", "Konuşma Panosu", "Baktığınız cümleyi sizin yerinize sesli söyler.", "speech"),
]
# (işlem, başlık, ikon)
TOOLS: List[Tuple[str, str, str]] = [
    ("settings", "Ayarlar", "gear"),
    ("eye_break", "Göz molası", "eye"),
    ("quick_fix", "Hızlı düzelt", "target"),
    ("calibrate", "Yeniden kalibre et", "crosshair"),
]


def draw_drifting_background(surface: pygame.Surface) -> None:
    """Zemin rengine çok yakın, yavaşça kayan büyük daireler çizer."""
    width, height = surface.get_size()
    t = time.monotonic()
    for i, (fx, fy, radius, speed) in enumerate(((0.15, 0.2, 0.35, 0.05), (0.85, 0.75, 0.30, 0.04),
                                                 (0.55, 0.05, 0.22, 0.06))):
        x = width * (fx + 0.04 * math.sin(t * speed * 2 * math.pi + i))
        y = height * (fy + 0.04 * math.cos(t * speed * 2 * math.pi + i * 2))
        pygame.draw.circle(surface, theme.BACKGROUND_SHADE, (int(x), int(y)), int(height * radius))


class MenuScreen(Screen):
    """Mod ve araç seçim ekranı."""

    allow_eye_gestures = True

    def __init__(self, app) -> None:
        """Mod kutularını ve araç butonlarını ekrana yerleştirir."""
        super().__init__(app)
        width, height = app.screen_size
        fonts = app.fonts
        gap = fonts.px(32)
        side = int(width * 0.04)
        box_w = (width - side * 2 - gap * (len(MODES) - 1)) // len(MODES)
        box_h = int(height * 0.42)
        top = int(height * 0.23)

        self._targets: List[Tuple[GazeButton, str]] = []
        for i, (screen_name, title, description, icon) in enumerate(MODES):
            rect = pygame.Rect(side + i * (box_w + gap), top, box_w, box_h)
            button = GazeButton(rect, title, description, icon=icon)
            self.add_buttons(button)
            self._targets.append((button, screen_name))

        tool_h = int(height * 0.12)
        tool_top = top + box_h + fonts.px(56)
        self._tools: List[Tuple[GazeButton, str]] = []
        tool_gap = fonts.px(32)
        tool_w = (width - side * 2 - tool_gap * (len(TOOLS) - 1)) // len(TOOLS)
        for i, (action, title, icon) in enumerate(TOOLS):
            rect = pygame.Rect(side + i * (tool_w + tool_gap), tool_top, tool_w, tool_h)
            button = GazeButton(rect, title, icon=icon)
            self.add_buttons(button)
            self._tools.append((button, action))

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Bakılan kutunun seçim süresini ilerletir; dolunca o moda geçer ya da aracı çalıştırır."""
        for button, screen_name in self._targets:
            if button.update(gaze, dt, self.app.settings.dwell_seconds):
                self.app.go_to(screen_name)
                return
        for button, action in self._tools:
            if button.update(gaze, dt, self.app.settings.dwell_seconds):
                self.app.run_tool(action)
                return

    def draw(self, surface: pygame.Surface) -> None:
        """Arka planı, başlığı, kutuları ve alt bilgi satırını çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        surface.fill(theme.BACKGROUND)
        draw_drifting_background(surface)

        draw_text_center(surface, "Bakışla", fonts.title, theme.INK, (width // 2, int(height * 0.09)))
        draw_text_center(surface, "Bir modu açmak için kutusuna bakın.", fonts.body,
                         theme.INK_SOFT, (width // 2, int(height * 0.09) + fonts.px(66)))

        for button, screen_name in self._targets:
            button.accent = theme.MODE[screen_name]
        for button, action in self._tools:
            button.accent = theme.MODE["tools"]
            if action == "eye_break":  # mola zamanı geldiyse buton uyarı renginde görünür
                button.warning = self.app.prefs.break_reminder and self.app.eye_health.break_due
        for button in self.buttons:
            button.draw(surface, fonts)

        dwell = self.app.settings.dwell_seconds
        footer = (f"Seçim süresi: {dwell:g} sn  (+ / -)      C: kalibrasyon      R: hızlı düzelt      "
                  "P: duraklat      B: göz molası      V: doğruluk testi      Q: çıkış")
        draw_text_center(surface, footer, fonts.small, theme.INK_SOFT, (width // 2, height - fonts.px(36)))
