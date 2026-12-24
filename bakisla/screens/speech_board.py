"""Mod 4: Konuşma Panosu.

Konuşamayan ya da o an sesini kullanamayan biri, bakarak hazır cümleleri sesli söyletir.
Önce konu, sonra cümle seçilir:

    ┌──────┐          Konuşma Panosu           ┌────────────┐
    │ Menü │                                   │ Dikkat çek │
    └──────┘    "Su içebilir miyim?"           └────────────┘
    ┌────────────┐    ┌────────────┐    ┌────────────┐
    │    Su      │    │   Yemek    │    │  Tuvalet   │
    └────────────┘    └────────────┘    └────────────┘
    ┌────────────┐    ┌────────────┐    ┌────────────┐
    │  Üşüdüm    │    │ Sıcakladım │    │ Dinlenmek  │
    └────────────┘    └────────────┘    └────────────┘
    ┌────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────┐
    │  Evet  │ │ Tekrar söyle │ │   Konular    │ │ Hayır  │
    └────────┘ └──────────────┘ └──────────────┘ └────────┘

- "Evet" ve "Hayır" en sık gereken ve karışması en kötü iki cevap: her sayfada açıktır ve birbirinden
  en uzak iki köşededir (köşeler bakışla en kolay tutturulan yerlerdir).
- Söylenen cümle üstte büyük yazıyla da kalır; ses kapalıysa ya da karşıdaki duymuyorsa okuyabilir.
- "Dikkat çek" önce zil çalar, sonra seslenir; karşıdaki kişi başka tarafa bakıyor olabilir.
"""

import time
from typing import List, Optional

import pygame

from core.phrases import Topic, load_topics
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center, grid_rects

CALL_TEXT = "Bakar mısınız?"
CALL_DELAY_SECONDS = 1.0   # zil bitince seslenir (zil ~0,9 sn sürer)
HIGHLIGHT_SECONDS = 1.5    # yeni söylenen cümle bu süre boyunca vurgulu görünür


class SpeechBoardScreen(ModeScreen):
    """Bakarak seçilen cümleleri Türkçe Windows sesiyle söyleyen pano."""

    mode_key = "speech"
    title = "Konuşma Panosu"

    def __init__(self, app) -> None:
        """Cümleleri yükler; konu/cümle kutularını ve sabit butonları yerleştirir."""
        super().__init__(app)
        self.topics, self.load_error = load_topics(app.settings.data_dir)
        self.topic: Optional[Topic] = None  # None: konu listesi açık
        self.spoken = ""
        self._spoken_at = -HIGHLIGHT_SECONDS
        self._call_at: Optional[float] = None

        fonts = app.fonts
        width, height = app.screen_size
        margin, gap = fonts.px(24), fonts.px(32)
        call_w = fonts.px(300)
        self.call_button = GazeButton(pygame.Rect(width - margin - call_w, margin, call_w, fonts.px(110)),
                                      "Dikkat çek", dwell_seconds=app.settings.menu_dwell_seconds)
        bar_h = fonts.px(130)
        bar_top = height - margin - bar_h
        answer_w = fonts.px(380)
        middle_w = (width - 2 * margin - 2 * answer_w - 3 * gap) // 2
        middle_left = margin + answer_w + gap
        self.yes_button = GazeButton(pygame.Rect(margin, bar_top, answer_w, bar_h), "Evet")
        self.no_button = GazeButton(pygame.Rect(width - margin - answer_w, bar_top, answer_w, bar_h), "Hayır")
        self.repeat_button = GazeButton(pygame.Rect(middle_left, bar_top, middle_w, bar_h), "Tekrar söyle")
        self.topics_button = GazeButton(
            pygame.Rect(middle_left + middle_w + gap, bar_top, middle_w, bar_h), "Konular")

        top = fonts.px(262)
        self._area = pygame.Rect(int(width * 0.04), top, int(width * 0.92), bar_top - fonts.px(44) - top)
        self.boxes: List[GazeButton] = []
        self.add_buttons(self.call_button, self.yes_button, self.no_button, self.repeat_button, self.topics_button)
        self._show(None)

    # ------------------------------------------------------------------ sayfalar

    def on_enter(self, **kwargs) -> None:
        """Konu listesiyle açılır; hızlı düzeltten ya da moladan dönülüyorsa açık konu kalır."""
        self.app.speaker.prepare()  # ilk cümlede bekletmesin
        self._call_at = None
        if not kwargs.get("keep"):
            self.spoken = ""
            self._show(None)
        super().on_enter(**kwargs)

    # on_exit bilerek yazılmadı: menüye dönülse de başlanmış cümle yarıda kesilmez.

    def _show(self, topic: Optional[Topic]) -> None:
        """Konu listesini (None) ya da bir konunun cümlelerini kutulara yerleştirir."""
        self.topic = topic
        if topic is None:
            texts = [(t.name, t.preview) for t in self.topics]
        else:
            texts = [(p.label, p.text) for p in topic.phrases]
        for box in self.boxes:
            self.buttons.remove(box)
        gap = self.app.fonts.px(40)
        rects = grid_rects(len(texts), self._area, gap, (self._area.width - 2 * gap) // 3,
                           (self._area.height - gap) // 2)
        self.boxes = [GazeButton(rect, label, sublabel) for rect, (label, sublabel) in zip(rects, texts)]
        for box in self.boxes:
            box.timer.disarm()  # bakış zaten oradaysa yeni kutu kendiliğinden seçilmesin
        self.buttons.extend(self.boxes)
        self.topics_button.visible = topic is not None
        self.repeat_button.visible = bool(self.spoken)

    # ------------------------------------------------------------------ konuşma

    def say(self, text: str) -> None:
        """Cümleyi söyler ve üstte büyük yazıyla gösterir."""
        self._call_at = None
        self._show_spoken(text)
        self.app.speaker.say(text)

    def call(self) -> None:
        """Zil çalar, zil bitince seslenir."""
        self.app.speaker.stop()
        self.app.sound.play()
        self._show_spoken(CALL_TEXT)
        self._call_at = time.monotonic() + CALL_DELAY_SECONDS

    def _show_spoken(self, text: str) -> None:
        """Üstteki yazıyı değiştirir ve kısa süre vurgular."""
        self.spoken = text
        self._spoken_at = time.monotonic()
        self.repeat_button.visible = True

    def tick_background(self, now: float) -> None:
        """Zilden sonraki seslenmeyi zamanı gelince yapar (o sırada başka ekrana geçilse de)."""
        if self._call_at is not None and now >= self._call_at:
            self._call_at = None
            self.app.speaker.say(CALL_TEXT)

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Bakılan butona göre cümleyi söyler ya da sayfa değiştirir."""
        dwell = self.app.settings.dwell_seconds
        if self.call_button.update(gaze, dt, dwell):
            self.call()
        elif self.yes_button.update(gaze, dt, dwell):
            self.say("Evet.")
        elif self.no_button.update(gaze, dt, dwell):
            self.say("Hayır.")
        elif self.repeat_button.update(gaze, dt, dwell):
            self.say(self.spoken)
        elif self.topics_button.update(gaze, dt, dwell):
            self._show(None)
        else:
            self._update_boxes(gaze, dt, dwell)

    def _update_boxes(self, gaze: Optional[Point], dt: float, dwell: float) -> None:
        """Konu kutusuysa konuyu açar, cümle kutusuysa cümleyi söyler."""
        for i, box in enumerate(self.boxes):
            if box.update(gaze, dt, dwell):
                if self.topic is None:
                    self._show(self.topics[i])
                else:
                    self.say(self.topic.phrases[i].text)
                return

    # ------------------------------------------------------------------ çizim

    def _sound_problem(self) -> str:
        """Cümle duyulmayacaksa nedeni (sorun yoksa boş)."""
        if not self.app.prefs.sound:
            return "Ses kapalı (Ayarlar > Ses): cümle yalnızca yazıyla gösteriliyor."
        if self.app.speaker.status == "yok":
            return "Türkçe Windows sesi bulunamadı: cümle yalnızca yazıyla gösteriliyor."
        return ""

    def draw_mode(self, surface: pygame.Surface) -> None:
        """Söylenen cümleyi ve bütün kutuları çizer."""
        fonts = self.app.fonts
        self._draw_spoken(surface)
        for button in self.buttons:
            if button is not self.menu_button:
                button.draw(surface, fonts)
        if not self.topics:
            draw_text_center(surface, self.load_error, fonts.body, theme.WARNING, self._area.center)

    def _draw_spoken(self, surface: pygame.Surface) -> None:
        """Başlığın altındaki satır: söylenen cümle ya da ne yapılacağı."""
        fonts = self.app.fonts
        center_x, y = surface.get_width() // 2, fonts.px(190)
        if self.spoken:
            fresh = max(0.0, 1.0 - (time.monotonic() - self._spoken_at) / HIGHLIGHT_SECONDS)
            color = theme.mix(theme.INK, theme.MODE[self.mode_key], fresh)
            text = f"“{self.spoken}”"
            fits = fonts.body_large.size(text)[0] <= surface.get_width() * 0.92
            draw_text_center(surface, text, fonts.body_large if fits else fonts.body, color, (center_x, y))
        else:
            hint = self.load_error or ("Bir konu seçin." if self.topic is None else "Baktığınız cümle sesli söylenir.")
            draw_text_center(surface, hint, fonts.body, theme.INK_SOFT, (center_x, y))
        problem = self._sound_problem()
        if problem:
            draw_text_center(surface, problem, fonts.small, theme.WARNING, (center_x, y + fonts.px(44)))
