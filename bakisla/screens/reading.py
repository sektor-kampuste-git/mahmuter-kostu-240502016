"""Mod 3: Okuma Asistanı.

Ders metni paragraf paragraf, aralarında boşluk bırakılarak gösterilir.
Her paragraf için bakış süresi ve geri dönüş sayısı ReadingTracker ile ölçülür.
Bir paragrafta zorlanıldığı anlaşılırsa (çok uzun bakma veya 3+ geri dönüş)
paragrafın sağında "Daha basit anlatayım mı?" butonu çıkar.

    ┌──────┐               Ders başlığı
    │ Menü │
    └──────┘     ┃ 1. paragraf .......................
                 ┃ ...................................     ┌──────────────────────────┐
                   2. paragraf .......................     │ Daha basit anlatayım mı? │
                   ...................................     └──────────────────────────┘
    ┌────────┐                                             ┌──────────────┐
    │ Önceki │                                             │ Okumayı bitir│
    └────────┘                                             └──────────────┘

Yardım butonları metin sütununun sağında, aralarında boşluk bırakılarak durur;
satır sonuna gelen göz kısa süre kaldığı için seçim tamamlanmaz.
"""

from typing import Dict, List, Optional

import pygame

from core.lessons import Lesson, load_lessons
from core.reading_tracker import ReadingTracker
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center, grid_rects, wrap_text

HELP_LABEL = "Daha basit anlatayım mı?"
ORIGINAL_LABEL = "Asıl metne dön"
SIMPLE_TITLE = "Daha basit anlatım"


class ReadingScreen(ModeScreen):
    """Ders metnini gösterip okuma davranışını izleyen ekran."""

    SELECT = "select"
    READ = "read"
    SUMMARY = "summary"

    def __init__(self, app) -> None:
        """Dersleri yükler, sabit butonları oluşturur."""
        super().__init__(app)
        self.lessons, self.load_error = load_lessons(app.settings.data_dir / "dersler.json")
        fonts = app.fonts
        width, height = app.screen_size
        margin = fonts.px(24)
        nav_w, nav_h = fonts.px(280), fonts.px(130)

        self.prev_button = GazeButton(pygame.Rect(margin, height - margin - nav_h, nav_w, nav_h), "Önceki")
        self.next_button = GazeButton(
            pygame.Rect(width - margin - nav_w, height - margin - nav_h, nav_w, nav_h), "Sonraki")
        self.restart_button = GazeButton(
            pygame.Rect(margin, height - margin - nav_h, nav_w, nav_h), "Tekrar oku")

        area = pygame.Rect(int(width * 0.08), int(height * 0.27), int(width * 0.84), int(height * 0.53))
        rects = grid_rects(len(self.lessons), area, fonts.px(48), int(width * 0.36), int(height * 0.42))
        self.lesson_buttons = [
            GazeButton(rect, lesson.title, f"{lesson.subtitle} · {len(lesson.paragraphs)} paragraf".strip(" ·"))
            for rect, lesson in zip(rects, self.lessons)
        ]
        self.buttons.extend([self.prev_button, self.next_button, self.restart_button, *self.lesson_buttons])

        # Metin sütunu ve sağdaki yardım butonu sütunu
        self.column = pygame.Rect(int(width * 0.18), fonts.px(170), int(width * 0.50), 0)
        self.column.height = self.next_button.rect.top - fonts.px(30) - self.column.top
        self.help_left = int(width * 0.73)
        self.help_width = width - margin - self.help_left

        self.lesson: Optional[Lesson] = None
        self.tracker: Optional[ReadingTracker] = None
        self.state = self.SELECT
        self.page = 0
        self.pages: List[List[int]] = []
        self.slots: Dict[int, pygame.Rect] = {}
        self.help_buttons: List[GazeButton] = []

    # ------------------------------------------------------------------ kurulum

    def on_enter(self, **kwargs) -> None:
        """Mod açılınca tek ders varsa doğrudan onu, birden fazlaysa seçim ekranını açar."""
        super().on_enter(**kwargs)
        if len(self.lessons) == 1:
            self._open_lesson(self.lessons[0])
        else:
            self._set_state(self.SELECT)

    def _set_state(self, state: str) -> None:
        """Durumu değiştirir ve tüm butonları, bakış çekilene kadar kilitler."""
        self.state = state
        self.title = self.lesson.title if (self.lesson and state != self.SELECT) else "Okuma Asistanı"
        for button in self.buttons:
            button.timer.disarm()
        self._refresh_visibility()

    def _open_lesson(self, lesson: Lesson) -> None:
        """Dersi açar: sayfalara böler ve okuma takibini sıfırdan başlatır."""
        self.lesson = lesson
        self.tracker = ReadingTracker([p.word_count for p in lesson.paragraphs],
                                      self.app.settings.reading_wpm)
        self._layout()
        # Yardım butonları her yeni ders için yeniden oluşturulur (paragraf başına bir tane).
        self.buttons = [b for b in self.buttons if b not in self.help_buttons]
        self.help_buttons = []
        fonts = self.app.fonts
        for index in range(len(lesson.paragraphs)):
            slot = self.slots[index]
            height = min(slot.height, fonts.px(120))
            rect = pygame.Rect(self.help_left, slot.centery - height // 2, self.help_width, height)
            self.help_buttons.append(GazeButton(rect, HELP_LABEL))
        self.buttons.extend(self.help_buttons)
        self.page = 0
        self._set_state(self.READ)

    def _slot_height(self, index: int) -> int:
        """Paragrafın kapladığı yükseklik: asıl metin ve basit anlatımdan uzun olanı kadar.

        Böylece basit anlatım açıldığında paragraflar yer değiştirmez; bu önemli,
        çünkü bakış takibi paragrafların ekrandaki yerine göre yapılıyor.
        """
        fonts = self.app.fonts
        paragraph = self.lesson.paragraphs[index]
        pad = fonts.px(18)
        line_h = fonts.body.get_linesize()
        text_w = self.column.width - 2 * pad
        normal_h = len(wrap_text(paragraph.text, fonts.body, text_w)) * line_h
        simple_h = 0
        if paragraph.simple:
            simple_h = fonts.small.get_linesize() + fonts.px(6) + \
                len(wrap_text(paragraph.simple, fonts.body, text_w)) * line_h
        return max(normal_h, simple_h) + 2 * pad

    def _layout(self) -> None:
        """Paragrafları sütuna sığacak şekilde sayfalara böler ve her birinin yerini hesaplar."""
        gap = self.app.fonts.px(50)
        self.pages, self.slots = [], {}
        current: List[int] = []
        y = self.column.top
        for index in range(len(self.lesson.paragraphs)):
            height = self._slot_height(index)
            if current and y + height > self.column.bottom:
                self.pages.append(current)
                current, y = [], self.column.top
            self.slots[index] = pygame.Rect(self.column.left, y, self.column.width, height)
            current.append(index)
            y += height + gap
        self.pages.append(current)

        # Sayfadaki paragrafları dikeyde ortala (az paragraflı son sayfa yukarıda yığılmasın).
        for page in self.pages:
            used = self.slots[page[-1]].bottom - self.slots[page[0]].top
            offset = (self.column.height - used) // 2
            for index in page:
                self.slots[index].y += max(0, offset)

    def _refresh_visibility(self) -> None:
        """Duruma ve sayfaya göre butonların görünürlüğünü ve yazılarını ayarlar."""
        reading = self.state == self.READ
        for button in self.lesson_buttons:
            button.visible = self.state == self.SELECT
        self.restart_button.visible = self.state == self.SUMMARY
        self.prev_button.visible = reading and self.page > 0
        self.next_button.visible = reading
        if reading:
            last = self.page == len(self.pages) - 1
            self.next_button.label = "Okumayı bitir" if last else "Sonraki"
        self._refresh_help_buttons()

    def _refresh_help_buttons(self) -> None:
        """Zorlanılan paragrafların yanındaki yardım butonlarını gösterir/gizler."""
        visible_page = self.pages[self.page] if (self.state == self.READ and self.pages) else []
        for index, button in enumerate(self.help_buttons):
            stats = self.tracker.stats[index]
            has_simple = bool(self.lesson.paragraphs[index].simple)
            button.visible = index in visible_page and has_simple and (stats.needs_help or stats.simplified)
            button.label = ORIGINAL_LABEL if stats.simplified else HELP_LABEL

    # ------------------------------------------------------------------ güncelleme

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Duruma göre ders seçimini, okuma takibini veya özet ekranını yönetir."""
        default = self.app.settings.dwell_seconds
        if self.state == self.SELECT:
            for button, lesson in zip(self.lesson_buttons, self.lessons):
                if button.update(gaze, dt, default):
                    self._open_lesson(lesson)
                    return
        elif self.state == self.SUMMARY:
            if self.restart_button.update(gaze, dt, default):
                self._open_lesson(self.lesson)
        else:
            self._update_reading(dt, gaze, default)

    def _update_reading(self, dt: float, gaze: Optional[Point], default: float) -> None:
        """Bakılan paragrafı takip eder, yardım ve sayfa butonlarını kontrol eder."""
        self.tracker.update(self._paragraph_at(gaze), dt)
        self._refresh_help_buttons()

        for index, button in enumerate(self.help_buttons):
            if button.update(gaze, dt, default):
                stats = self.tracker.stats[index]
                stats.simplified = not stats.simplified
                self._refresh_help_buttons()
                return

        if self.prev_button.update(gaze, dt, default):
            self.page -= 1
            self._set_state(self.READ)
        elif self.next_button.update(gaze, dt, default):
            if self.page < len(self.pages) - 1:
                self.page += 1
                self._set_state(self.READ)
            else:
                self._set_state(self.SUMMARY)

    def _paragraph_at(self, gaze: Optional[Point]) -> Optional[int]:
        """Bakış noktasının üzerinde olduğu paragrafın numarası (yoksa None).

        Paragraf alanı yukarı-aşağı aradaki boşluğun yarısı kadar, yanlara da biraz
        genişletilir; böylece webcam titremesi bakışı boşluğa düşürüp takibi bozmaz.
        """
        if gaze is None:
            return None
        fonts = self.app.fonts
        half_gap = fonts.px(25)
        for index in self.pages[self.page]:
            slot = self.slots[index]
            area = pygame.Rect(slot.left - fonts.px(60), slot.top - half_gap,
                               slot.width + fonts.px(120), slot.height + 2 * half_gap)
            if area.collidepoint(gaze):
                return index
        return None

    # ------------------------------------------------------------------ çizim

    def draw_mode(self, surface: pygame.Surface) -> None:
        """Duruma göre ders listesini, metni veya özeti çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        if self.load_error:
            draw_text_center(surface, self.load_error, fonts.body_large, theme.WARNING, (width // 2, height // 2))
            draw_text_center(surface, "data/dersler.json dosyasını kontrol edin.", fonts.body,
                             theme.INK_SOFT, (width // 2, height // 2 + fonts.px(70)))
            return
        if self.state == self.SELECT:
            draw_text_center(surface, "Hangi dersi okuyalım?", fonts.body_large, theme.INK,
                             (width // 2, int(height * 0.19)))
        elif self.state == self.READ:
            self._draw_reading(surface)
        else:
            self._draw_summary(surface)

        for button in self.buttons:
            if button is not self.menu_button:
                button.draw(surface, fonts)

    def _draw_reading(self, surface: pygame.Surface) -> None:
        """Bu sayfadaki paragrafları çizer; takip edilen paragrafın soluna çizgi koyar."""
        fonts = self.app.fonts
        subtitle = self.lesson.subtitle
        if len(self.pages) > 1:
            subtitle = f"{subtitle} · Sayfa {self.page + 1} / {len(self.pages)}".strip(" ·")
        draw_text_center(surface, subtitle, fonts.body, theme.ACCENT, (surface.get_width() // 2, fonts.px(130)))

        pad = fonts.px(18)
        line_h = fonts.body.get_linesize()
        for index in self.pages[self.page]:
            slot = self.slots[index]
            paragraph = self.lesson.paragraphs[index]
            stats = self.tracker.stats[index]
            y = slot.top + pad

            if stats.simplified:
                pygame.draw.rect(surface, theme.SURFACE_ACTIVE, slot, border_radius=fonts.px(14))
                surface.blit(fonts.small.render(SIMPLE_TITLE, True, theme.ACCENT), (slot.left + pad, y))
                y += fonts.small.get_linesize() + fonts.px(6)
                text = paragraph.simple
            else:
                text = paragraph.text

            for line in wrap_text(text, fonts.body, slot.width - 2 * pad):
                surface.blit(fonts.body.render(line, True, theme.INK), (slot.left + pad, y))
                y += line_h

            if self.tracker.current == index:
                bar = pygame.Rect(slot.left - fonts.px(16), slot.top + pad, fonts.px(6), slot.height - 2 * pad)
                pygame.draw.rect(surface, theme.ACCENT, bar, border_radius=fonts.px(3))

    def _draw_summary(self, surface: pygame.Surface) -> None:
        """Her paragraf için bakış süresini yatay çubukla gösteren özet ekranını çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        stats_list = self.tracker.stats
        total = self.tracker.total_seconds
        hard = sum(1 for s in stats_list if s.needs_help)
        headline = f"Toplam okuma süresi {int(total // 60)} dk {int(total % 60)} sn"
        headline += f"  ·  Zorlanılan paragraf: {hard}" if hard else "  ·  Zorlanılan paragraf yok"
        draw_text_center(surface, "Okuma özeti", fonts.body_large, theme.INK, (width // 2, fonts.px(150)))
        draw_text_center(surface, headline, fonts.body, theme.INK_SOFT, (width // 2, fonts.px(205)))

        top, bottom = fonts.px(270), self.restart_button.rect.top - fonts.px(60)
        row_h = min(fonts.px(110), (bottom - top) // max(1, len(stats_list)))
        label_x, bar_x = int(width * 0.10), int(width * 0.34)
        bar_max_w = int(width * 0.36)
        scale_max = max([s.total_seconds for s in stats_list] + [s.expected_seconds * 1.2 for s in stats_list]) or 1.0
        bar_h = max(fonts.px(14), row_h // 3)

        for i, stats in enumerate(stats_list):
            y = top + i * row_h
            center_y = y + row_h // 2
            first_words = " ".join(self.lesson.paragraphs[i].text.split()[:5]) + "..."
            surface.blit(fonts.button.render(f"{i + 1}. paragraf", True, theme.INK),
                         (label_x, center_y - fonts.button.get_linesize()))
            surface.blit(fonts.small.render(first_words, True, theme.INK_SOFT), (label_x, center_y + fonts.px(2)))

            track = pygame.Rect(bar_x, center_y - bar_h // 2, bar_max_w, bar_h)
            pygame.draw.rect(surface, theme.SURFACE, track, border_radius=bar_h // 2)
            bar_w = int(bar_max_w * min(1.0, stats.total_seconds / scale_max))
            if bar_w > 0:
                color = theme.WARNING if stats.needs_help else theme.ACCENT
                pygame.draw.rect(surface, color, (bar_x, track.top, bar_w, bar_h), border_radius=bar_h // 2)
            # Beklenen okuma süresi: çubuğun üzerinde ince dikey çizgi
            expected_x = bar_x + int(bar_max_w * min(1.0, stats.expected_seconds / scale_max))
            pygame.draw.line(surface, theme.INK, (expected_x, track.top - fonts.px(8)),
                             (expected_x, track.bottom + fonts.px(8)), 2)

            details = f"{stats.total_seconds:.1f} sn · {stats.returns} geri dönüş"
            if stats.simplified:
                details += " · basit anlatım açıldı"
            surface.blit(fonts.small.render(details, True, theme.INK),
                         (track.right + fonts.px(24), center_y - fonts.small.get_linesize() // 2))

        legend = "Dikey çizgi: kelime sayısına göre beklenen okuma süresi.  Kırmızı: zorlanılan paragraf."
        draw_text_center(surface, legend, fonts.small, theme.INK_SOFT, (width // 2, bottom + fonts.px(20)))
