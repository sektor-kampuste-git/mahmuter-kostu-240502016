"""Mod 1: Tarif Asistanı.

İki bölümden oluşur:
1. Tarif seçimi: tarifler büyük kutular halinde gösterilir, bakarak seçilir.
2. Adımlar: önce malzemeler, sonra her adım tek tek büyük yazıyla gösterilir.

Yerleşim kuralı: okunan metin ekranın ortasında, butonlar köşelerde.
Böylece metni okurken bakış butonlara denk gelip yanlışlıkla seçim yapmaz.

    ┌─────────┐                                  ┌──────────────┐
    │  Menü   │          Tarif adı / Adım 3      │ Zamanlayıcı  │
    └─────────┘                                  └──────────────┘
                     Adım metni (büyük, ortada)      diğer zamanlayıcılar
    ┌─────────┐               ● ● ○ ○            ┌──────────────┐
    │ Önceki  │                                  │   Sonraki    │
    └─────────┘                                  └──────────────┘

Malzeme sayfasında alt ortada porsiyon butonu vardır (x1, x1½, x2, x½); miktarlar core/portions.py
ile hesaplanır. Aynı anda en fazla 3 zamanlayıcı çalışabilir. Adımlar Türkçe Windows sesiyle
okunur (Ayarlar > Sesli okuma): mutfakta göz çoğu zaman ekranda değil tezgâhtadır.
"""

import math
import time
from typing import List, Optional

import pygame

from core.countdown import CountdownTimer, TimerBoard, format_seconds
from core.portions import SCALES, format_amount, scale_amount
from core.recipes import Recipe, load_recipes
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center, grid_rects, wrap_text

TIMER_CANCEL_SECONDS = 3.0   # Çalışan zamanlayıcıyı iptal etmek için daha uzun bakmak gerekir
ALARM_REPEAT_SECONDS = 3.0   # Süre dolunca uyarı sesi bu aralıkla tekrarlanır
ALARM_MAX_SECONDS = 60.0     # Kimse kapatmazsa uyarı en fazla bu kadar çalar


class RecipeScreen(ModeScreen):
    """Tarif seçme ve adım adım takip ekranı."""

    mode_key = "recipe"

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
        portion_rect = pygame.Rect(0, 0, fonts.px(560), fonts.px(110))
        portion_rect.midbottom = (width // 2, height - margin)
        self.portion_button = GazeButton(portion_rect, "Porsiyon")
        self.add_buttons(self.prev_button, self.next_button, self.timer_button, self.portion_button,
                         *self.recipe_buttons)

        self.timers = TimerBoard()
        self._alarm_until = 0.0
        self._next_beep = 0.0
        self.scale = 1.0         # porsiyon katı
        self.state = self.SELECT
        self.recipe: Optional[Recipe] = None
        self.page = 0  # 0 = malzemeler, 1..n = adımlar

    # ------------------------------------------------------------------ kurulum

    def _build_recipe_buttons(self) -> List[GazeButton]:
        """Her tarif için bir kutu oluşturur (satır başına en fazla 3)."""
        width, height = self.app.screen_size
        area = pygame.Rect(int(width * 0.08), int(height * 0.27), int(width * 0.84), int(height * 0.53))
        rects = grid_rects(len(self.recipes), area, self.app.fonts.px(48),
                           int(width * 0.36), int(height * 0.42))
        buttons = []
        for rect, recipe in zip(rects, self.recipes):
            details = [recipe.servings, f"{len(recipe.steps)} adım"]
            if recipe.total_minutes:
                details.append(f"yaklaşık {recipe.total_minutes} dk")
            buttons.append(GazeButton(rect, recipe.name, " · ".join(d for d in details if d)))
        return buttons

    def on_enter(self, **kwargs) -> None:
        """Mod açıldığında tarif seçimine döner (hızlı düzeltten dönülüyorsa kaldığı yerde kalır)."""
        super().on_enter(**kwargs)
        if self.app.prefs.speech:
            self.app.speaker.prepare()  # ilk adımda bekletmesin
        if kwargs.get("keep") and self.state == self.STEPS:
            return
        self._show_selection()

    def on_exit(self) -> None:
        """Moddan çıkılırken okunan cümleyi susturur (zamanlayıcılar çalışmaya devam eder)."""
        self.app.speaker.stop()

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
        self.scale = 1.0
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

    def _servings_text(self) -> str:
        """Seçili kata göre porsiyon yazısı (ör. "8 kişilik")."""
        return scale_amount(self.recipe.servings, self.scale)

    def _owner(self) -> tuple:
        """Açık adımın zamanlayıcı anahtarı: tarif adı + adım numarası."""
        return self.recipe.name, self.page

    def _step_timer(self) -> Optional[CountdownTimer]:
        """Açık adımın zamanlayıcısı (yoksa None)."""
        return self.timers.find(self._owner()) if self.recipe else None

    def _button_timer(self) -> Optional[CountdownTimer]:
        """Sağ üstteki butonun gösterdiği zamanlayıcı.

        Önce süresi dolan, sonra açık adımınki; adımın kendi süresi yoksa önce bitecek olan.
        """
        timer = self.timers.finished() or self._step_timer()
        if timer is None and self._current_step_seconds() is None and self.timers.running():
            timer = self.timers.running()[0]
        return timer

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
        self.portion_button.visible = in_steps and self.page == 0
        if in_steps:
            factor = "" if self.scale == 1.0 else f"{format_amount(self.scale)} kat · "
            self.portion_button.label = self._servings_text() or f"{format_amount(self.scale)} kat"
            self.portion_button.caption = f"{factor}porsiyonu değiştirmek için bakın"
        self._refresh_timer_button()

    def _refresh_timer_button(self) -> None:
        """Zamanlayıcı butonunu duruma göre (başlat / iptal / süre doldu) günceller."""
        button = self.timer_button
        button.warning = False
        timer = self._button_timer()
        if timer is not None and timer.state == CountdownTimer.RUNNING:
            button.visible = True
            button.label = format_seconds(timer.remaining())
            button.caption = f"{self._timer_name(timer)} · iptal için {TIMER_CANCEL_SECONDS:g} sn bak"
            button.dwell_seconds = TIMER_CANCEL_SECONDS
        elif timer is not None:
            button.visible = True
            button.label = "Süre doldu"
            button.caption = f"{self._timer_name(timer)} · kapatmak için bak"
            button.warning = True
            button.dwell_seconds = None
        else:
            seconds = self._current_step_seconds()
            button.visible = seconds is not None
            button.label = "Zamanlayıcı"
            button.caption = f"{format_seconds(seconds)} · başlatmak için bak" if seconds else ""
            button.dwell_seconds = None

    def _timer_name(self, timer: CountdownTimer) -> str:
        """Zamanlayıcının kısa adı; başka bir tarife aitse tarifin adı da yazılır."""
        recipe_name, _ = timer.owner
        if self.recipe is not None and recipe_name == self.recipe.name:
            return timer.label
        return f"{recipe_name}, {timer.label.lower()}"

    def _say(self, text: str) -> None:
        """Metni sesli okur (Ayarlar > Sesli okuma kapalıysa sessiz kalır)."""
        if self.app.prefs.speech:
            self.app.speaker.say(text)

    def _speak_page(self) -> None:
        """Açılan adımı sesli okur; malzeme sayfasında okunan cümleyi susturur."""
        if self.page > 0:
            self._say(f"{self.page}. adım. {self.recipe.steps[self.page - 1].text}")
        else:
            self.app.speaker.stop()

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
        elif self.portion_button.update(gaze, dt, default):
            self.scale = SCALES[(SCALES.index(self.scale) + 1) % len(SCALES)]
            self._refresh_visibility()

    def _go_previous(self) -> None:
        """Önceki adıma geçer; malzeme sayfasındaysa tarif listesine döner."""
        if self.page == 0:
            self._show_selection()
        else:
            self.page -= 1
            self._refresh_visibility()
            self._speak_page()

    def _go_next(self) -> None:
        """Sonraki adıma geçer; son adımdaysa tarifi bitirir."""
        if self.page >= self.page_count - 1:
            self.app.show_toast("Afiyet olsun!")
            self._show_selection()
        else:
            self.page += 1
            self._refresh_visibility()
            self._speak_page()

    def _on_timer_selected(self) -> None:
        """Zamanlayıcı butonuna bakılınca başlatır, iptal eder veya uyarıyı kapatır."""
        timer = self._button_timer()
        seconds = self._current_step_seconds()
        if timer is not None:
            # Çalışıyorsa iptal, bittiyse uyarıyı kapat.
            self.timers.remove(timer)
        elif seconds and not self.timers.start(seconds, f"Adım {self.page}", self._owner()):
            self.app.show_toast(f"Aynı anda en fazla {self.timers.limit} zamanlayıcı çalışabilir.")
        self._refresh_timer_button()

    def tick_background(self, now: float) -> None:
        """Başka ekrandayken de zamanlayıcıları kontrol eder, süre dolunca ses çalar."""
        for timer in self.timers.update(now):
            self._alarm_until = now + ALARM_MAX_SECONDS
            self._next_beep = now + 0.1
            recipe_name, step = timer.owner
            self.app.show_toast(f"{recipe_name}: {timer.label} için süre doldu.", 4.0)
            self._say(f"{recipe_name}. {step}. adımın süresi doldu.")

        if self.timers.finished() is not None and now < self._alarm_until and now >= self._next_beep:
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

        self._draw_other_timers(surface)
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
        if self.portion_button.visible:
            y = self.portion_button.rect.top - fonts.px(28)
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
        self._draw_subtitle(surface, f"Malzemeler · {self._servings_text()}".rstrip(" ·"))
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
            text = wrap_text(scale_amount(item, self.scale), fonts.body_large, col_w - fonts.px(50))[0]
            surface.blit(fonts.body_large.render(text, True, theme.INK), (x + fonts.px(32), y))

    def _draw_step(self, surface: pygame.Surface) -> None:
        """Açık adımın metnini sığan en büyük yazı boyutuyla ortada çizer."""
        fonts = self.app.fonts
        subtitle = f"Adım {self.page} / {len(self.recipe.steps)}"
        area = self._text_area(surface)
        text = self.recipe.steps[self.page - 1].text
        if self.scale != 1.0:
            subtitle += f" · {self._servings_text()}"
            if any(ch.isdigit() for ch in text):  # adım metnindeki ölçüler çarpılmaz: süre de olabilir
                note = f"Bu adımdaki ölçüler özgün tarife göre ({self.recipe.servings}); " \
                       f"{format_amount(self.scale)} katını kullanın."
                draw_text_center(surface, note, fonts.small, theme.WARNING, (area.centerx, area.bottom))
        self._draw_subtitle(surface, subtitle)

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

    def _draw_other_timers(self, surface: pygame.Surface) -> None:
        """Butonda görünmeyen çalışan zamanlayıcıları butonun altında küçük satırlarla gösterir."""
        fonts = self.app.fonts
        shown = self._button_timer()
        y = self.timer_button.rect.bottom + fonts.px(12)
        for timer in self.timers.running():
            if timer is shown:
                continue
            row = pygame.Rect(self.timer_button.rect.left, y, self.timer_button.rect.width, fonts.px(40))
            done = 1.0 - timer.remaining() / max(1.0, timer.duration)
            pygame.draw.rect(surface, theme.SURFACE, row, border_radius=fonts.px(10))
            pygame.draw.rect(surface, theme.mix(theme.SURFACE, theme.MODE["recipe"], 0.35),
                             (row.left, row.top, int(row.width * done), row.height), border_radius=fonts.px(10))
            text = f"{self._timer_name(timer)} · {format_seconds(timer.remaining())}"
            draw_text_center(surface, text, fonts.small, theme.INK, row.center)
            y = row.bottom + fonts.px(8)
