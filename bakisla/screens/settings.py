"""Ayarlar ekranı: tercihler bakarak değiştirilir ve bir sonraki açılışta hatırlanır.

Göz takibiyle küçük "+" ve "-" butonlarını tutturmak zor olduğu için her tercih büyük bir kart:
karta bakınca değer bir sonrakine geçer (ör. Tema: açık -> koyu -> açık). Aynı kartı tekrar
değiştirmek için gözü karttan ayırıp yeniden bakmak gerekir; böylece bakmaya devam ederken
değerler art arda değişmez.

Tercihler iki sayfadır: "Bakış" (seçim ve imleç) ve "Modlar ve görünüm". Sağ üstteki buton
sayfalar arasında geçer.

Alt sırada sık kullanılan işlemler var: Hızlı düzelt, Yeniden kalibre et, Doğruluk testi.
"""

from typing import Dict, List, Optional, Tuple

import pygame

from core.preferences import Preferences
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center

# Sayfa adı -> [(tercih adı, kart başlığı)]
PAGES: Dict[str, List[Tuple[str, str]]] = {
    "Bakış": [
        ("dwell_seconds", "Seçim süresi"),
        ("eye_gestures", "Göz kapatma"),
        ("tracking", "İmleç hareketi"),
        ("show_cursor", "Bakış imleci"),
        ("cursor_size", "İmleç boyutu"),
        ("pose_warning", "Duruş uyarısı"),
        ("learn_from_selection", "Kendini düzelt"),
        ("auto_fix", "Dönünce düzelt"),
    ],
    "Modlar ve görünüm": [
        ("theme", "Tema"),
        ("sound", "Ses"),
        ("speech", "Sesli okuma"),
        ("break_reminder", "Göz molası hatırlatması"),
        ("sheet_flow", "Akan sayfa"),
        ("reading_focus", "Okuma odağı"),
    ],
}
EXPLANATIONS = {
    "dwell_seconds": "Bir butona ne kadar bakınca seçilsin",
    "tracking": "Sakin: titremez ama geç gelir · Hızlı: anında ama titrek",
    "show_cursor": "Baktığınız yeri gösteren daire",
    "cursor_size": "İmleç dairesinin büyüklüğü",
    "theme": "Koyu tema akşam gözü daha az yorar",
    "sound": "Zamanlayıcı, mola ve test sesleri; kapalıysa sesli okuma da susar",
    "pose_warning": "Kalibrasyondaki duruştan uzaklaşınca yön gösterir",
    "learn_from_selection": "Her seçimde küçük kaymaları kendiliğinden düzeltir",
    "eye_gestures": "2 sn kapatınca durur; seç açıksa kısa kapatınca seçer",
    "speech": "Tarif Asistanı adımları Türkçe okur",
    "break_reminder": "Uzun süre ekrana bakınca haber verir",
    "sheet_flow": "Notada okumadığınız yarı kendiliğinden yenilenir",
    "reading_focus": "Okumadığınız paragraflar soluklaşır",
    "auto_fix": "Başınızı çevirip dönünce 2 sn'lik noktayla imleci yeniden ayarlar",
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
        """Kartları 2 sütunlu ızgaraya, araç butonlarını alt sıraya yerleştirir."""
        super().__init__(app)
        fonts = app.fonts
        width, height = app.screen_size
        gap = fonts.px(28)
        card_w = int(width * 0.36)
        rows = max((len(options) + 1) // 2 for options in PAGES.values())
        card_h = int(height * 0.11)
        left = (width - 2 * card_w - gap) // 2
        top = int(height * 0.17)
        self.page = next(iter(PAGES))
        self.option_buttons: Dict[str, List[Tuple[GazeButton, str]]] = {}
        for page, options in PAGES.items():
            self.option_buttons[page] = []
            for i, (name, label) in enumerate(options):
                row, col = divmod(i, 2)
                rect = pygame.Rect(left + col * (card_w + gap), top + row * (card_h + gap), card_w, card_h)
                button = GazeButton(rect, label)
                self.option_buttons[page].append((button, name))
                self.add_buttons(button)

        page_w = fonts.px(400)
        self.page_button = GazeButton(
            pygame.Rect(width - fonts.px(24) - page_w, self.menu_button.rect.top, page_w, self.menu_button.rect.height), "")
        self.add_buttons(self.page_button)
        tool_top = top + rows * (card_h + gap) + fonts.px(20)
        tool_w = (2 * card_w + gap - 2 * gap) // 3
        tools = [("quick_fix", "Hızlı düzelt", "target"), ("calibrate", "Yeniden kalibre et", "crosshair"),
                 ("validation", "Doğruluk testi", "gear")]
        self.tool_buttons: List[Tuple[GazeButton, str]] = []
        for i, (action, label, icon) in enumerate(tools):
            rect = pygame.Rect(left + i * (tool_w + gap), tool_top, tool_w, card_h)
            button = GazeButton(rect, label, icon=icon)
            self.tool_buttons.append((button, action))
            self.add_buttons(button)

        self._show_page(self.page)

    def _show_page(self, page: str) -> None:
        """Verilen sayfanın kartlarını gösterir, diğerlerini gizler."""
        self.page = page
        self.title = f"Ayarlar · {page}"
        for name, buttons in self.option_buttons.items():
            for button, _ in buttons:
                button.visible = name == page
                button.timer.disarm()
        self.page_button.label = self._other_page()
        self.page_button.caption = "diğer ayarlar için bakın"

    def _other_page(self) -> str:
        """Sıradaki sayfanın adı."""
        names = list(PAGES)
        return names[(names.index(self.page) + 1) % len(names)]

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Bakılan kartın tercihini değiştirir ya da araç işlemini başlatır."""
        prefs = self.app.prefs
        if self.page_button.update(gaze, dt, self.app.settings.dwell_seconds):
            self._show_page(self._other_page())
            return
        for button, name in self.option_buttons[self.page]:
            button.caption = f"{value_text(prefs, name)}  ·  {EXPLANATIONS[name]}"
            if button.update(gaze, dt, self.app.settings.dwell_seconds):
                prefs.cycle(name)
                self.app.apply_preferences(save=True)
                self.app.show_toast(f"{button.label}: {value_text(prefs, name)}")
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
