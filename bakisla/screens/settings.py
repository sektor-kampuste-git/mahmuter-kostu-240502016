"""Ayarlar ekranı: tercihler bakarak değiştirilir ve bir sonraki açılışta hatırlanır.

Göz takibiyle küçük "+" ve "-" butonlarını tutturmak zor olduğu için her tercih büyük bir kart:
karta bakınca değer bir sonrakine geçer (ör. Tema: açık -> koyu -> açık). Aynı kartı tekrar
değiştirmek için gözü karttan ayırıp yeniden bakmak gerekir; böylece bakmaya devam ederken
değerler art arda değişmez.

Alt sırada sık kullanılan işlemler var: Hızlı düzelt, Yeniden kalibre et, Doğruluk testi.
"""

from typing import List, Optional, Tuple

import pygame

from core.preferences import Preferences
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center

# (tercih adı, kart başlığı)
OPTIONS: List[Tuple[str, str]] = [
    ("dwell_seconds", "Seçim süresi"),
    ("tracking", "İmleç hareketi"),
    ("show_cursor", "Bakış imleci"),
    ("cursor_size", "İmleç boyutu"),
    ("theme", "Tema"),
    ("sound", "Ses"),
    ("pose_warning", "Duruş uyarısı"),
    ("learn_from_selection", "Kendini düzelt"),
]
EXPLANATIONS = {
    "dwell_seconds": "Bir butona ne kadar bakınca seçilsin",
    "tracking": "Sakin: titremez ama geç gelir · Hızlı: anında ama titrek",
    "show_cursor": "Baktığınız yeri gösteren daire",
    "cursor_size": "İmleç dairesinin büyüklüğü",
    "theme": "Koyu tema akşam gözü daha az yorar",
    "sound": "Zamanlayıcı ve doğruluk testi sesleri",
    "pose_warning": "Kalibrasyondaki duruştan uzaklaşınca yön gösterir",
    "learn_from_selection": "Her seçimde küçük kaymaları kendiliğinden düzeltir",
}


def value_text(prefs: Preferences, name: str) -> str:
    """Bir tercihin değerini kartta gösterilecek yazıya çevirir."""
    value = getattr(prefs, name)
    if name == "dwell_seconds":
        return f"{value:g} saniye"
    if isinstance(value, bool):
        if name == "show_cursor":
            return "gösteriliyor" if value else "gizli"
        return "açık" if value else "kapalı"
    return str(value)


class SettingsScreen(ModeScreen):
    """Tercih kartları ve araç butonları."""

    title = "Ayarlar"
    mode_key = "tools"

    def __init__(self, app) -> None:
        """Kartları 2 sütun x 4 satır, araç butonlarını alt sıraya yerleştirir."""
        super().__init__(app)
        fonts = app.fonts
        width, height = app.screen_size
        gap = fonts.px(28)
        card_w = int(width * 0.36)
        card_h = int(height * 0.11)
        left = (width - 2 * card_w - gap) // 2
        top = int(height * 0.17)
        self.option_buttons: List[Tuple[GazeButton, str]] = []
        for i, (name, label) in enumerate(OPTIONS):
            row, col = divmod(i, 2)
            rect = pygame.Rect(left + col * (card_w + gap), top + row * (card_h + gap), card_w, card_h)
            button = GazeButton(rect, label)
            self.option_buttons.append((button, name))
            self.add_buttons(button)

        tool_top = top + 4 * (card_h + gap) + fonts.px(20)
        tool_w = (2 * card_w + gap - 2 * gap) // 3
        tools = [("quick_fix", "Hızlı düzelt", "target"), ("calibrate", "Yeniden kalibre et", "crosshair"),
                 ("validation", "Doğruluk testi", "gear")]
        self.tool_buttons: List[Tuple[GazeButton, str]] = []
        for i, (action, label, icon) in enumerate(tools):
            rect = pygame.Rect(left + i * (tool_w + gap), tool_top, tool_w, card_h)
            button = GazeButton(rect, label, icon=icon)
            self.tool_buttons.append((button, action))
            self.add_buttons(button)

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Bakılan kartın tercihini değiştirir ya da araç işlemini başlatır."""
        prefs = self.app.prefs
        for button, name in self.option_buttons:
            button.caption = f"{value_text(prefs, name)}  ·  {EXPLANATIONS[name]}"
            if button.update(gaze, dt, self.app.settings.dwell_seconds):
                prefs.cycle(name)
                self.app.apply_preferences(save=True)
                self.app.show_toast(f"{dict(OPTIONS)[name]}: {value_text(prefs, name)}")
                return
        for button, action in self.tool_buttons:
            if button.update(gaze, dt, self.app.settings.dwell_seconds):
                self.app.run_tool(action)
                return

    def draw_mode(self, surface: pygame.Surface) -> None:
        """Kartları ve alt bilgiyi çizer."""
        fonts = self.app.fonts
        for button in self.buttons:
            if button is not self.menu_button:
                button.draw(surface, fonts)
        width, height = surface.get_size()
        hint = "Değiştirmek için karta bakın; tekrar değiştirmek için gözünüzü ayırıp yeniden bakın."
        draw_text_center(surface, hint, fonts.small, theme.INK_SOFT, (width // 2, height - fonts.px(40)))
