"""Mod 1: Tarif Asistanı.

İki bölümden oluşur:
1. Tarif seçimi: tarifler büyük kutular halinde gösterilir, bakarak seçilir.
2. Adımlar: önce malzemeler, sonra her adım tek tek büyük yazıyla gösterilir.

Yerleşim kuralı: okunan metin ekranın ortasında, butonlar köşelerde.
Böylece metni okurken bakış butonlara denk gelip yanlışlıkla seçim yapmaz.

    ┌─────────┐                                  ┌──────────────┐
    │  Menü   │          Tarif adı / Adım 3      │ Zamanlayıcı  │
    └─────────┘                                  └──────────────┘
                     Adım metni (büyük, ortada)
    ┌─────────┐               ● ● ○ ○            ┌──────────────┐
    │ Önceki  │                                  │   Sonraki    │
    └─────────┘                                  └──────────────┘
"""

import math
import time
from typing import List, Optional

import pygame

from core.countdown import CountdownTimer, format_seconds
from core.recipes import Recipe, load_recipes
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center, wrap_text

TIMER_CANCEL_SECONDS = 3.0   # Çalışan zamanlayıcıyı iptal etmek için daha uzun bakmak gerekir
ALARM_REPEAT_SECONDS = 3.0   # Süre dolunca uyarı sesi bu aralıkla tekrarlanır
ALARM_MAX_SECONDS = 60.0     # Kimse kapatmazsa uyarı en fazla bu kadar çalar


class RecipeScreen(ModeScreen):
    """Tarif seçme ve adım adım takip ekranı."""

    SELECT = "select"
    STEPS = "steps"

    def __init__(self, app) -> None:
        """Tarifleri yükler ve butonları ekranın köşelerine yerleştirir."""
        super().__init__(app)
        self.recipes, self.load_error = load_recipes(app.settings.data_dir / "tarifler.json")
        fonts = app.fonts
        width, height = app.screen_size
        margin = fonts.px(24)
        nav_w, nav_h = fonts.px(300), fonts.px(150)

        self.prev_button = GazeButton(pygame.Rect(margin, height - margin - nav_h, nav_w, nav_h), "Önceki")
        self.next_button = GazeButton(
            pygame.Rect(width - margin - nav_w, height - margin - nav_h, nav_w, nav_h), "Sonraki")
        timer_w = fonts.px(400)
        self.timer_button = GazeButton(
            pygame.Rect(width - margin - timer_w, margin, timer_w, fonts.px(110)), "Zamanlayıcı")
        self.recipe_buttons = self._build_recipe_buttons()
        self.buttons.extend([self.prev_button, self.next_button, self.timer_button, *self.recipe_buttons])

        self.timer = CountdownTimer()
        self._alarm_until = 0.0
        self._next_beep = 0.0
        self._timer_recipe = ""  # Zamanlayıcının ait olduğu tarifin adı
        self.state = self.SELECT
        self.recipe: Optional[Recipe] = None
        self.page = 0  # 0 = malzemeler, 1..n = adımlar

    # ------------------------------------------------------------------ kurulum

    def _build_recipe_buttons(self) -> List[GazeButton]:
        """Her tarif için bir kutu oluşturur (satır başına en fazla 3)."""
        if not self.recipes:
            return []
        width, height = self.app.screen_size
        fonts = self.app.fonts
        count = len(self.recipes)
        cols = min(count, 3)
        rows = math.ceil(count / cols)
        gap = fonts.px(48)
        box_w = min(int(width * 0.36), (int(width * 0.84) - gap * (cols - 1)) // cols)
        area_top, area_bottom = int(height * 0.27), int(height * 0.80)
        box_h = min(int(height * 0.42), (area_bottom - area_top - gap * (rows - 1)) // rows)
        total_w = cols * box_w + (cols - 1) * gap
        total_h = rows * box_h + (rows - 1) * gap
        left = (width - total_w) // 2
        top = area_top + (area_bottom - area_top - total_h) // 2

        buttons = []
        for i, recipe in enumerate(self.recipes):
            row, col = divmod(i, cols)
            rect = pygame.Rect(left + col * (box_w + gap), top + row * (box_h + gap), box_w, box_h)
            details = [recipe.servings, f"{len(recipe.steps)} adım"]
            if recipe.total_minutes:
                details.append(f"yaklaşık {recipe.total_minutes} dk")
            buttons.append(GazeButton(rect, recipe.name, " · ".join(d for d in details if d)))
        return buttons

    def on_enter(self, **kwargs) -> None:
        """Mod açıldığında tarif seçimine döner."""
        super().on_enter(**kwargs)
        self._show_selection()

    def _show_selection(self) -> None:
        """Tarif seçim ekranına geçer."""
        self.state = self.SELECT
        self.recipe = None
        self.title = "Tarif Asistanı"
        self._refresh_visibility()

    def _open_recipe(self, recipe: Recipe) -> None:
        """Seçilen tarifin malzeme sayfasını açar."""
        self.recipe = recipe
        self.state = self.STEPS
        self.page = 0
        self.title = recipe.name
        self._refresh_visibility()

    @property
    def page_count(self) -> int:
        """Malzeme sayfası dahil toplam sayfa sayısı."""
        return len(self.recipe.steps) + 1 if self.recipe else 0

    def _current_step_seconds(self) -> Optional[int]:
        """Açık adımın zamanlayıcı süresi (yoksa None)."""
        if self.state != self.STEPS or self.page == 0:
            return None
        return self.recipe.steps[self.page - 1].seconds

    def _refresh_visibility(self) -> None:
        """Duruma göre hangi butonların görüneceğini ve yazılarını ayarlar."""
        in_steps = self.state == self.STEPS
        for button in self.recipe_buttons:
            button.visible = not in_steps
        self.prev_button.visible = in_steps
        self.next_button.visible = in_steps
        if in_steps:
            self.prev_button.label = "Tarifler" if self.page == 0 else "Önceki"
            self.next_button.label = "Bitir" if self.page == self.page_count - 1 else "Sonraki"
        self._refresh_timer_button()

    def _refresh_timer_button(self) -> None:
        """Zamanlayıcı butonunu duruma göre (başlat / iptal / süre doldu) günceller."""
        button = self.timer_button
        button.warning = False
        if self.timer.state == CountdownTimer.RUNNING:
            button.visible = True
            button.label = format_seconds(self.timer.remaining())
            button.caption = f"{self.timer.label} · iptal için {TIMER_CANCEL_SECONDS:g} sn bak"
            button.dwell_seconds = TIMER_CANCEL_SECONDS
        elif self.timer.state == CountdownTimer.FINISHED:
            button.visible = True
            button.label = "Süre doldu"
            button.caption = f"{self.timer.label} · kapatmak için bak"
            button.warning = True
            button.dwell_seconds = None
        else:
            seconds = self._current_step_seconds()
            button.visible = seconds is not None
            button.label = "Zamanlayıcı"
            button.caption = f"{format_seconds(seconds)} · başlatmak için bak" if seconds else ""
            button.dwell_seconds = None

    # ------------------------------------------------------------------ güncelleme

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Bakılan butona göre sayfa değiştirir, tarif açar veya zamanlayıcıyı yönetir."""
        default = self.app.settings.dwell_seconds
        self._refresh_timer_button()
        if self.timer_button.update(gaze, dt, default):
            self._on_timer_selected()
            return

        if self.state == self.SELECT:
            for button, recipe in zip(self.recipe_buttons, self.recipes):
                if button.update(gaze, dt, default):
                    self._open_recipe(recipe)
                    return
            return

        if self.prev_button.update(gaze, dt, default):
            self._go_previous()
        elif self.next_button.update(gaze, dt, default):
            self._go_next()

    def _go_previous(self) -> None:
        """Önceki adıma geçer; malzeme sayfasındaysa tarif listesine döner."""
        if self.page == 0:
            self._show_selection()
        else:
            self.page -= 1
            self._refresh_visibility()

    def _go_next(self) -> None:
        """Sonraki adıma geçer; son adımdaysa tarifi bitirir."""
        if self.page >= self.page_count - 1:
            self.app.show_toast("Afiyet olsun!")
            self._show_selection()
        else:
            self.page += 1
            self._refresh_visibility()

    def _on_timer_selected(self) -> None:
        """Zamanlayıcı butonuna bakılınca başlatır, iptal eder veya uyarıyı kapatır."""
        if self.timer.state == CountdownTimer.IDLE:
            seconds = self._current_step_seconds()
            if seconds:
                self.timer.start(seconds, label=f"Adım {self.page}", owner=self.page)
                self._timer_recipe = self.recipe.name
        else:
            # Çalışıyorsa iptal, bittiyse uyarıyı kapat.
            self.timer.reset()
            self._alarm_until = 0.0
        self._refresh_timer_button()

    def tick_background(self, now: float) -> None:
        """Başka ekrandayken de zamanlayıcıyı kontrol eder, süre dolunca ses çalar."""
        if self.timer.update(now):
            self._alarm_until = now + ALARM_MAX_SECONDS
            self._next_beep = now
            self.app.show_toast(f"{self._timer_recipe}: {self.timer.label} için süre doldu.")

        if self.timer.state == CountdownTimer.FINISHED and now < self._alarm_until and now >= self._next_beep:
            self.app.sound.play()
            self._next_beep = now + ALARM_REPEAT_SECONDS

    # ------------------------------------------------------------------ çizim

    def draw_mode(self, surface: pygame.Surface) -> None:
        """Duruma göre tarif listesini veya açık sayfayı çizer."""
        if self.load_error:
            self._draw_message(surface, self.load_error, "data/tarifler.json dosyasını kontrol edin.")
        elif self.state == self.SELECT:
            self._draw_selection(surface)
        elif self.page == 0:
            self._draw_ingredients(surface)
        else:
            self._draw_step(surface)

        for button in self.buttons:
            if button is not self.menu_button:
                button.draw(surface, self.app.fonts)

    def _draw_message(self, surface: pygame.Surface, text: str, hint: str) -> None:
        """Ortaya hata/bilgi mesajı çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        draw_text_center(surface, text, fonts.body_large, theme.WARNING, (width // 2, height // 2))
        draw_text_center(surface, hint, fonts.body, theme.INK_SOFT, (width // 2, height // 2 + fonts.px(70)))

    def _draw_selection(self, surface: pygame.Surface) -> None:
        """Tarif seçim başlığını çizer (kutular draw_mode'da çizilir)."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        draw_text_center(surface, "Hangi tarifi yapalım?", fonts.body_large, theme.INK,
                         (width // 2, int(height * 0.19)))

    def _draw_subtitle(self, surface: pygame.Surface, text: str) -> None:
        """Başlığın altına sayfa bilgisini ve alttaki ilerleme noktalarını çizer."""
        fonts = self.app.fonts
        width, _ = surface.get_size()
        draw_text_center(surface, text, fonts.body, theme.ACCENT, (width // 2, fonts.px(130)))

        radius, spacing = fonts.px(7), fonts.px(26)
        total_w = (self.page_count - 1) * spacing
        y = self.next_button.rect.centery
        for i in range(self.page_count):
            x = width // 2 - total_w // 2 + i * spacing
            if i == self.page:
                pygame.draw.circle(surface, theme.ACCENT, (x, y), radius)
            else:
                pygame.draw.circle(surface, theme.BORDER, (x, y), radius)

    def _text_area(self, surface: pygame.Surface) -> pygame.Rect:
        """Metnin yazılacağı orta alan: butonlardan uzak tutulur."""
        width, height = surface.get_size()
        top = int(height * 0.20)
        bottom = self.next_button.rect.top - self.app.fonts.px(40)
        return pygame.Rect(int(width * 0.12), top, int(width * 0.76), bottom - top)

    def _draw_ingredients(self, surface: pygame.Surface) -> None:
        """Malzeme listesini (çoksa iki sütun halinde) çizer."""
        fonts = self.app.fonts
        self._draw_subtitle(surface, f"Malzemeler · {self.recipe.servings}".rstrip(" ·"))
        area = self._text_area(surface)
        items = self.recipe.ingredients or ["Malzeme bilgisi yok."]
        columns = 2 if len(items) > 6 else 1
        per_column = math.ceil(len(items) / columns)
        col_w = area.width // columns
        line_h = fonts.body_large.get_linesize()
        block_h = per_column * line_h
        top = area.top + max(0, (area.height - block_h) // 2)

        for i, item in enumerate(items):
            col, row = divmod(i, per_column)
            x = area.left + col * col_w + (0 if columns == 2 else area.width // 6)
            y = top + row * line_h
            pygame.draw.circle(surface, theme.ACCENT, (x + fonts.px(8), y + line_h // 2), fonts.px(6))
            text = wrap_text(item, fonts.body_large, col_w - fonts.px(50))[0]
            surface.blit(fonts.body_large.render(text, True, theme.INK), (x + fonts.px(32), y))

    def _draw_step(self, surface: pygame.Surface) -> None:
        """Açık adımın metnini sığan en büyük yazı boyutuyla ortada çizer."""
        fonts = self.app.fonts
        self._draw_subtitle(surface, f"Adım {self.page} / {len(self.recipe.steps)}")
        area = self._text_area(surface)
        text = self.recipe.steps[self.page - 1].text

        lines, font = [], fonts.body
        for candidate in (fonts.step, fonts.body_large, fonts.body):
            lines = wrap_text(text, candidate, area.width)
            font = candidate
            if len(lines) * candidate.get_linesize() <= area.height:
                break

        line_h = font.get_linesize()
        y = area.centery - len(lines) * line_h // 2 + line_h // 2
        for line in lines:
            draw_text_center(surface, line, font, theme.INK, (area.centerx, y))
            y += line_h

        other_step = self.timer.owner != self.page or self._timer_recipe != self.recipe.name
        if self.timer.state == CountdownTimer.RUNNING and other_step:
            note = f"{self.timer.label} için zamanlayıcı çalışıyor"
            draw_text_center(surface, note, fonts.small, theme.INK_SOFT,
                             (area.centerx, area.bottom + fonts.px(10)))
