"""Mod 3: Okuma Asistanı.

Kullanıcı bir ders metnini ya da kendi belgesini (TXT, MD, PDF) okur. Metin paragraf paragraf,
aralarında boşluk bırakılarak gösterilir. Her paragraf için bakış süresi ve geri dönüş sayısı
ReadingTracker ile ölçülür. Bir paragrafta zorlanıldığı anlaşılırsa (çok uzun bakma veya 3+ geri
dönüş) yerel dil modeli o paragrafı hemen arka planda düşünmeye başlar ve paragrafın sağında
"Daha basit anlatayım mı?" butonu çıkar. Butona bakılınca açıklama görünümü açılır: paragrafta
modelin bulduğu zor kısımlar vurgulanır; açıklama denetimden geçince kaynağıyla gösterilir.

    ┌──────┐               Belge başlığı
    │ Menü │
    └──────┘     ┃ 1. paragraf .......................
                 ┃ ...................................     ┌──────────────────────────┐
                   2. paragraf .......................     │ Daha basit anlatayım mı? │
                   ...................................     │ hazır                    │
    ┌────────┐                                             └──────────────────────────┘
    │ Önceki │                                             ┌──────────────┐
    └────────┘                                             │ Okumayı bitir│
                                                           └──────────────┘
Kaldığın yer: kullanıcı ekrandan uzaklaşıp dönünce en son okuduğu paragraf birkaç saniye
"Burada kalmıştınız" diye işaretlenir (Kern, Marshall, Schmidt 2010, "Gazemarks"). Metin kapatılıp
sonra açılırsa aynı yerden devam edilir (core/bookmarks.py). Odak modunda okunmayan paragraflar soluktur.

Belge yükleme: dosyayı uygulama penceresine sürükleyip bırakmak veya data/belgeler
klasörüne koymak yeterlidir. Yerel model çalışmıyorsa, dersler.json'daki hazır "basit"
anlatımlar yedek olarak gösterilir.
"""

import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pygame

from core.bookmarks import Bookmarks
from core.documents import list_documents, load_document, unique_target
from core.lessons import Lesson, load_lessons
from core.explanation import build_request
from core.llm import ExplanationJob, LanguageModel
from core.reading_tracker import ReadingTracker
from core.usage_log import UsageLog
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center, grid_rects, wrap_text

HELP_LABEL = "Daha basit anlatayım mı?"
AGAIN_LABEL = "Açıklamayı tekrar göster"
MAX_SOURCES = 6          # seçim ekranında en fazla kaç ders/belge gösterilir
AWAY_SECONDS = 1.5       # bakış metinden/ekrandan bu kadar uzak kalırsa dönünce yer gösterilir
MARK_SECONDS = 5.0       # "Burada kalmıştınız" işaretinin süresi
FOCUS_FADE = 3.0         # odak modunda paragrafın belirginleşme hızı (1/sn)
SUMMARY_ROWS = 10        # özette en fazla kaç paragraf gösterilir


@dataclass
class Source:
    """Seçim ekranındaki bir kaynak: hazır ders ya da diskteki belge."""

    title: str
    subtitle: str
    lesson: Optional[Lesson] = None
    path: Optional[Path] = None


def phrase_spans(text: str, phrases: List[str]) -> List[Tuple[int, int]]:
    """Metinde geçen ifadelerin (büyük/küçük harf fark etmeksizin) başlangıç-bitiş konumları."""
    lower = text.lower()
    spans = []
    for phrase in phrases:
        needle = phrase.lower()
        start = lower.find(needle)
        while needle and start != -1:
            spans.append((start, start + len(needle)))
            start = lower.find(needle, start + 1)
    return spans


def layout_words(text: str, font: pygame.font.Font, width: int,
                 spans: List[Tuple[int, int]]) -> List[List[Tuple[str, bool]]]:
    """Metni satırlara böler; her kelimenin vurgulanacak bir ifadeye denk gelip gelmediğini işaretler."""
    lines: List[List[Tuple[str, bool]]] = [[]]
    line_width = 0
    space = font.size(" ")[0]
    position = 0
    for word in text.split():
        start = text.find(word, position)
        end = start + len(word)
        position = end
        marked = any(s < end and start < e for s, e in spans)
        word_width = font.size(word)[0]
        if lines[-1] and line_width + space + word_width > width:
            lines.append([])
            line_width = 0
        line_width += word_width + (space if lines[-1] else 0)
        lines[-1].append((word, marked))
    return lines


class ReadingScreen(ModeScreen):
    """Metni gösterip okuma davranışını izleyen, zorlanılan yeri yerel modelle açıklayan ekran."""

    mode_key = "reading"

    SELECT = "select"
    READ = "read"
    EXPLAIN = "explain"
    SUMMARY = "summary"

    def __init__(self, app) -> None:
        """Dersleri yükler, sabit butonları ve yerel model bağlantısını hazırlar."""
        super().__init__(app)
        settings = app.settings
        self.lessons, self.load_error = load_lessons(settings.data_dir / "dersler.json")
        self.llm = LanguageModel(settings.llm_url, settings.llm_model, settings.llm_think, settings.llm_enabled,
                                 provider=settings.llm_provider, api_key=settings.llm_api_key,
                                 allow_remote=settings.llm_allow_remote, daily_budget=settings.llm_daily_budget,
                                 log=UsageLog(settings.log_dir, settings.data_dir / "fiyatlar.json"))
        fonts = app.fonts
        width, height = app.screen_size
        margin = fonts.px(24)
        nav_w, nav_h = fonts.px(280), fonts.px(130)
        left_corner = pygame.Rect(margin, height - margin - nav_h, nav_w, nav_h)
        right_corner = pygame.Rect(width - margin - nav_w, height - margin - nav_h, nav_w, nav_h)

        self.prev_button = GazeButton(left_corner, "Önceki")
        self.next_button = GazeButton(right_corner, "Sonraki")
        self.restart_button = GazeButton(left_corner, "Tekrar oku")
        self.back_button = GazeButton(right_corner, "Metne dön")
        self.simpler_button = GazeButton(left_corner, "Daha da basit")
        self.add_buttons(self.prev_button, self.next_button, self.restart_button,
                         self.back_button, self.simpler_button)

        # Metin sütunu ve sağdaki yardım butonu sütunu
        self.column = pygame.Rect(int(width * 0.18), fonts.px(170), int(width * 0.50), 0)
        self.column.height = self.next_button.rect.top - fonts.px(30) - self.column.top
        self.help_left = int(width * 0.73)
        self.help_width = width - margin - self.help_left

        self.sources: List[Source] = []
        self.source_buttons: List[GazeButton] = []
        self.dropped: List[Path] = []
        self.lesson: Optional[Lesson] = None
        self.tracker: Optional[ReadingTracker] = None
        self.state = self.SELECT
        self.page = 0
        self.pages: List[List[int]] = []
        self.slots: Dict[int, pygame.Rect] = {}
        self.help_buttons: List[GazeButton] = []
        self.explain_index = 0
        self.explain_level = 0
        self.show_thinking = False
        self.notice = ""
        self.bookmarks = Bookmarks(settings.data_dir.parent / "okuma_yerleri.json")
        self._away_time = 0.0
        self._mark: Optional[int] = None      # "burada kalmıştınız" işaretli paragraf
        self._mark_time = 0.0
        self._focus: Dict[int, float] = {}    # paragrafın belirginliği (odak modu, 0-1)

    # ------------------------------------------------------------------ kaynaklar

    def _collect_sources(self) -> List[Source]:
        """Hazır dersler + belgeler klasöründeki son dosyalar (yeni bırakılanlar önce).

        Belgeler listelenirken okunur, böylece kutuda dosya adı değil belgenin kendi başlığı
        ve paragraf sayısı görünür. Okunamayan belge listeye alınmaz.
        """
        sources = [Source(lesson.title, f"{lesson.subtitle} · {len(lesson.paragraphs)} paragraf".strip(" ·"),
                          lesson=lesson) for lesson in self.lessons]
        seen = set()
        for path in self.dropped[::-1] + list_documents(self.app.settings.docs_dir):
            if len(sources) >= MAX_SOURCES or path.resolve() in seen:
                continue
            seen.add(path.resolve())
            lesson, error = load_document(path)
            if lesson is not None:
                sources.append(Source(lesson.title, f"{lesson.subtitle} · {len(lesson.paragraphs)} paragraf",
                                      lesson=lesson, path=path))
        return sources

    def _rebuild_source_buttons(self) -> None:
        """Seçim ekranındaki kutuları kaynak listesine göre yeniden oluşturur."""
        self.buttons = [b for b in self.buttons if b not in self.source_buttons]
        width, height = self.app.screen_size
        area = pygame.Rect(int(width * 0.08), int(height * 0.25), int(width * 0.84), int(height * 0.52))
        rects = grid_rects(len(self.sources), area, self.app.fonts.px(40), int(width * 0.36), int(height * 0.40))
        self.source_buttons = [GazeButton(rect, s.title[:40], s.subtitle) for rect, s in zip(rects, self.sources)]
        self.add_buttons(*self.source_buttons)

    def open_path(self, path: Path) -> str:
        """Bırakılan dosyayı açar ve belgeler klasörüne kopyalar. Hata varsa mesajını döndürür."""
        lesson, error = load_document(path)
        if error:
            return error
        folder = self.app.settings.docs_dir
        try:  # bir dahaki sefere listede görünsün diye belgeler klasörüne kopyala
            if path.resolve().parent != folder.resolve():
                folder.mkdir(parents=True, exist_ok=True)
                target = unique_target(folder, path.name)  # var olan dosyanın üzerine yazma
                shutil.copy2(path, target)
                path = target
        except OSError:
            pass
        self.dropped.append(path)
        self._open_lesson(lesson)
        return ""

    # ------------------------------------------------------------------ kurulum

    def on_enter(self, **kwargs) -> None:
        """Mod açılınca kaynakları listeler; tek kaynak varsa doğrudan açar."""
        super().on_enter(**kwargs)
        self.llm.check_in_background()
        if kwargs.get("keep") and self.lesson is not None:
            self._set_state(self.READ)
            return
        self.sources = self._collect_sources()
        self._rebuild_source_buttons()
        if len(self.sources) == 1 and self.sources[0].lesson is not None:
            self._open_lesson(self.sources[0].lesson)
        else:
            self._set_state(self.SELECT)

    def on_exit(self) -> None:
        """Ekrandan çıkılırken okunan yeri kaydeder."""
        self._save_place()

    def _save_place(self) -> None:
        """En son okunan paragrafı yer imi yapar; metin bittiyse yer imini siler."""
        if self.lesson is None or self.tracker is None:
            return
        place = None if self.state == self.SUMMARY else self.tracker.last_read
        if place is not None or self.state == self.SUMMARY:
            self.bookmarks.set(self.lesson.title, len(self.lesson.paragraphs), place)

    def handle_event(self, event: pygame.event.Event) -> None:
        """D: açıklama görünümünde modelin düşüncesini gösterir/gizler."""
        if event.type == pygame.KEYDOWN and event.key == pygame.K_d and self.state == self.EXPLAIN:
            self.show_thinking = not self.show_thinking

    def _set_state(self, state: str) -> None:
        """Durumu değiştirir ve tüm butonları, bakış çekilene kadar kilitler."""
        self.state = state
        self.title = self.lesson.title if (self.lesson and state != self.SELECT) else "Okuma Asistanı"
        for button in self.buttons:
            button.timer.disarm()
        self._refresh_visibility()

    def _open_lesson(self, lesson: Lesson) -> None:
        """Metni açar: sayfalara böler, takibi sıfırdan başlatır, varsa kalınan yere gider."""
        self._save_place()  # açık olan önceki metnin yeri kaybolmasın
        self.lesson = lesson
        self.tracker = ReadingTracker([p.word_count for p in lesson.paragraphs], self.app.settings.reading_wpm)
        self._layout()
        # Yardım butonları her metin için yeniden oluşturulur (paragraf başına bir tane).
        self.buttons = [b for b in self.buttons if b not in self.help_buttons]
        self.help_buttons = []
        fonts = self.app.fonts
        for index in range(len(lesson.paragraphs)):
            slot = self.slots[index]
            height = min(max(slot.height, fonts.px(100)), fonts.px(130))
            rect = pygame.Rect(self.help_left, slot.centery - height // 2, self.help_width, height)
            self.help_buttons.append(GazeButton(rect, HELP_LABEL))
        self.add_buttons(*self.help_buttons)
        self.page = 0
        self.notice = ""
        self._mark, self._away_time, self._focus = None, 0.0, {}
        place = self.bookmarks.get(lesson.title, len(lesson.paragraphs))
        if place is not None:
            self.page = next(i for i, page in enumerate(self.pages) if place in page)
            self._show_mark(place)
        self._set_state(self.READ)

    def _slot_height(self, index: int) -> int:
        """Paragrafın ekranda kapladığı yükseklik."""
        fonts = self.app.fonts
        pad = fonts.px(18)
        lines = wrap_text(self.lesson.paragraphs[index].text, fonts.body, self.column.width - 2 * pad)
        return len(lines) * fonts.body.get_linesize() + 2 * pad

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

    # ------------------------------------------------------------------ açıklama

    def _job_key(self, index: int, level: int) -> tuple:
        """Bir paragrafın açıklama işinin anahtarı (metin + paragraf + basitlik düzeyi)."""
        return (self.lesson.title, len(self.lesson.paragraphs), index, level)

    def _reading_note(self, index: int) -> str:
        """Okuma takibinden modele verilecek kısa bilgi."""
        stats = self.tracker.stats[index]
        ratio = stats.total_seconds / max(1.0, stats.expected_seconds)
        return f"öğrenci bu paragrafa beklenenden {ratio:.1f} kat uzun baktı ve {stats.returns} kez geri döndü"

    def _request(self, index: int, level: int, urgent: bool) -> Optional[ExplanationJob]:
        """Paragraf için açıklama işini (yoksa) başlatır."""
        if not self.llm.ready:
            return None
        paragraphs = self.lesson.paragraphs
        earlier = ""
        if level > 0:
            first = self.llm.jobs.get(self._job_key(index, 0))
            earlier = first.explanation if first else ""
        request = build_request(self.lesson.title, [p.text for p in paragraphs], index,
                                self._reading_note(index), level, earlier)
        return self.llm.request(self._job_key(index, level), request, urgent=urgent)

    def _current_job(self) -> Optional[ExplanationJob]:
        """Açıklama görünümünde gösterilen iş."""
        return self.llm.jobs.get(self._job_key(self.explain_index, self.explain_level))

    def _can_explain(self, index: int) -> bool:
        """Bu paragraf için açıklama verilebilir mi? (model hazır/hazırlanıyor ya da hazır metin var)"""
        if self.lesson.paragraphs[index].simple:
            return True
        return self.llm.enabled and self.llm.status not in ("kapalı", "model yok")

    def _open_explanation(self, index: int) -> None:
        """Açıklama görünümünü açar; iş yoksa öne alarak başlatır."""
        self.explain_index = index
        self.explain_level = 0
        self.show_thinking = False
        self.tracker.stats[index].simplified = True
        self._request(index, 0, urgent=True)
        self._set_state(self.EXPLAIN)

    # ------------------------------------------------------------------ görünürlük

    def _refresh_visibility(self) -> None:
        """Duruma ve sayfaya göre butonların görünürlüğünü ve yazılarını ayarlar."""
        reading = self.state == self.READ
        for button in self.source_buttons:
            button.visible = self.state == self.SELECT
        self.restart_button.visible = self.state == self.SUMMARY
        self.prev_button.visible = reading and self.page > 0
        self.next_button.visible = reading
        self.back_button.visible = self.state == self.EXPLAIN
        self.simpler_button.visible = self.state == self.EXPLAIN and self.explain_level == 0 and self.llm.ready
        if reading:
            last = self.page == len(self.pages) - 1
            self.next_button.label = "Okumayı bitir" if last else "Sonraki"
        self._refresh_help_buttons()

    def _refresh_help_buttons(self) -> None:
        """Zorlanılan paragrafların yanındaki yardım butonlarını ve hazırlık durumunu günceller."""
        visible_page = self.pages[self.page] if (self.state == self.READ and self.pages) else []
        for index, button in enumerate(self.help_buttons):
            stats = self.tracker.stats[index]
            button.visible = index in visible_page and (stats.needs_help or stats.simplified) \
                and self._can_explain(index)
            button.label = AGAIN_LABEL if stats.simplified else HELP_LABEL
            job = self.llm.jobs.get(self._job_key(index, 0))
            if job is None:
                button.caption = ""
            elif job.status in ("sırada", "düşünüyor", "yazıyor"):
                button.caption = f"model {job.status}..."
            else:
                button.caption = "açıklama hazır" if job.status == "hazır" else ""

    # ------------------------------------------------------------------ güncelleme

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Duruma göre kaynak seçimini, okuma takibini, açıklamayı veya özeti yönetir."""
        default = self.app.settings.dwell_seconds
        if self.state == self.SELECT:
            for button, source in zip(self.source_buttons, self.sources):
                if button.update(gaze, dt, default):
                    self._open_source(source)
                    return
        elif self.state == self.SUMMARY:
            if self.restart_button.update(gaze, dt, default):
                self._open_lesson(self.lesson)
        elif self.state == self.EXPLAIN:
            if self.back_button.update(gaze, dt, default):
                self._set_state(self.READ)
            elif self.simpler_button.update(gaze, dt, default):
                self.explain_level = 1
                self.show_thinking = False
                self._request(self.explain_index, 1, urgent=True)
                self._set_state(self.EXPLAIN)
        else:
            self._update_reading(dt, gaze, default)

    def _open_source(self, source: Source) -> None:
        """Seçilen kaynağı açar (belgeyse diskten okur)."""
        if source.lesson is not None:
            self._open_lesson(source.lesson)
            return
        lesson, error = load_document(source.path)
        if error:
            self.notice = error
            return
        self._open_lesson(lesson)

    def _show_mark(self, index: int) -> None:
        """Paragrafı "burada kalmıştınız" diye işaretler."""
        self._mark, self._mark_time = index, 0.0

    def _update_place_mark(self, gaze: Optional[Point], dt: float) -> None:
        """Kullanıcı ekrandan uzaklaşıp dönünce son okuduğu paragrafı birkaç saniye gösterir."""
        if gaze is None:
            self._away_time += dt
            return
        if self._away_time >= AWAY_SECONDS and self.tracker.last_read in self.pages[self.page]:
            self._show_mark(self.tracker.last_read)
        self._away_time = 0.0
        if self._mark is not None:
            self._mark_time += dt  # süre yalnızca ekrana bakılırken ilerler
            if self._mark_time >= MARK_SECONDS:
                self._mark = None

    def _update_focus(self, dt: float) -> None:
        """Odak modu: okunan paragrafı yavaşça belirginleştirir, diğerlerini soluklaştırır."""
        focused = self.tracker.current if self.tracker.current is not None else self.tracker.last_read
        for index in self.pages[self.page]:
            target = 1.0 if focused is None or focused not in self.pages[self.page] or index == focused else 0.0
            level = self._focus.get(index, 1.0)
            step = FOCUS_FADE * dt
            self._focus[index] = min(target, level + step) if target > level else max(target, level - step)

    def _update_reading(self, dt: float, gaze: Optional[Point], default: float) -> None:
        """Bakılan paragrafı takip eder; zorlanılan paragrafı modele önceden düşündürür."""
        self._update_place_mark(gaze, dt)
        self.tracker.update(self._paragraph_at(gaze), dt)
        self._update_focus(dt)
        for index in self.pages[self.page]:
            if self.tracker.stats[index].needs_help and self._job_key(index, 0) not in self.llm.jobs:
                self._request(index, 0, urgent=False)  # kullanıcı istemeden önce düşünmeye başla
        self._refresh_help_buttons()

        for index, button in enumerate(self.help_buttons):
            if button.update(gaze, dt, default):
                self._open_explanation(index)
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
        """Duruma göre kaynak listesini, metni, açıklamayı veya özeti çizer."""
        fonts = self.app.fonts
        if self.state == self.SELECT:
            self._draw_selection(surface)
        elif self.state == self.READ:
            self._draw_reading(surface)
        elif self.state == self.EXPLAIN:
            self._draw_explanation(surface)
        else:
            self._draw_summary(surface)

        for button in self.buttons:
            if button is not self.menu_button:
                button.draw(surface, fonts)

    def _draw_selection(self, surface: pygame.Surface) -> None:
        """Kaynak seçim başlığını ve belge yükleme ipucunu çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        draw_text_center(surface, "Ne okuyalım?", fonts.body_large, theme.INK, (width // 2, int(height * 0.17)))
        hint = "Kendi metninizi okumak için TXT, MD veya PDF dosyasını bu pencereye sürükleyip bırakın."
        draw_text_center(surface, hint, fonts.small, theme.INK_SOFT, (width // 2, int(height * 0.83)))
        status = self._model_status_text()
        draw_text_center(surface, status, fonts.small, theme.ACCENT if self.llm.ready else theme.INK_SOFT,
                         (width // 2, int(height * 0.83) + fonts.px(34)))
        if self.notice:
            draw_text_center(surface, self.notice, fonts.body, theme.WARNING, (width // 2, int(height * 0.22)))
        elif self.load_error and not self.sources:
            draw_text_center(surface, self.load_error, fonts.body, theme.WARNING, (width // 2, height // 2))

    def _model_status_text(self) -> str:
        """Yerel modelin durumunu tek satırla anlatır."""
        if self.llm.ready and not self.llm.local:  # kullanıcı metnin dışarı gittiğini bilmeli
            return f"Dikkat: zorlandığınız paragraflar internetteki modele gönderilir ({self.llm.model})"
        if self.llm.ready:
            return f"Yerel model hazır: {self.llm.model} · metin bu bilgisayardan çıkmaz"
        if self.llm.status == "kontrol ediliyor":
            return f"Yerel model hazırlanıyor: {self.llm.model}..."
        return f"Yerel model kullanılamıyor: {self.llm.problem} Varsa hazır açıklamalar gösterilir."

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
            if index == self._mark:
                self._draw_place_mark(surface, slot)
            color = theme.INK
            if self.app.prefs.reading_focus:
                color = theme.mix(theme.mix(theme.BACKGROUND, theme.INK, 0.45), theme.INK, self._focus.get(index, 1.0))
            y = slot.top + pad
            for line in wrap_text(self.lesson.paragraphs[index].text, fonts.body, slot.width - 2 * pad):
                surface.blit(fonts.body.render(line, True, color), (slot.left + pad, y))
                y += line_h
            if self.tracker.current == index:
                bar = pygame.Rect(slot.left - fonts.px(16), slot.top + pad, fonts.px(6), slot.height - 2 * pad)
                pygame.draw.rect(surface, theme.ACCENT, bar, border_radius=fonts.px(3))

    def _draw_place_mark(self, surface: pygame.Surface, slot: pygame.Rect) -> None:
        """Son okunan paragrafın arkasına, süresi dolarken solan bir zemin ve etiket çizer."""
        fonts = self.app.fonts
        strength = min(1.0, (MARK_SECONDS - self._mark_time) / 1.5)  # son 1.5 saniyede solar
        fill = theme.mix(theme.BACKGROUND, theme.ACCENT_SOFT, 0.55 * strength)
        pygame.draw.rect(surface, fill, slot, border_radius=fonts.px(14))
        color = theme.mix(theme.BACKGROUND, theme.ACCENT, strength)
        label = fonts.small.render("Burada kalmıştınız", True, color)
        surface.blit(label, label.get_rect(midbottom=(slot.centerx, slot.top - fonts.px(4))))

    def _draw_explanation(self, surface: pygame.Surface) -> None:
        """Paragrafı (zor kısımlar vurgulu) ve modelin açıklamasını ya da düşüncesini çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        paragraph = self.lesson.paragraphs[self.explain_index]
        job = self._current_job()
        level_text = "daha da basit anlatım" if self.explain_level else "daha basit anlatım"
        draw_text_center(surface, f"{self.explain_index + 1}. paragraf · {level_text}", fonts.body,
                         theme.ACCENT, (width // 2, fonts.px(130)))

        area = pygame.Rect(int(width * 0.14), fonts.px(175), int(width * 0.72), 0)
        area.height = self.back_button.rect.top - fonts.px(30) - area.top
        pad = fonts.px(20)

        # Üst kutu: paragraf (veya D ile modelin düşüncesi)
        top_box = pygame.Rect(area.left, area.top, area.width, int(area.height * 0.38))
        pygame.draw.rect(surface, theme.SURFACE, top_box, border_radius=fonts.px(14))
        if self.show_thinking and job is not None:
            self._draw_thinking(surface, top_box.inflate(-2 * pad, -2 * pad), job)
        else:
            hard = job.hard_parts if job else []
            self._draw_highlighted(surface, paragraph.text, hard, top_box.inflate(-2 * pad, -2 * pad))

        # Alt kutu: açıklama
        bottom_box = pygame.Rect(area.left, top_box.bottom + fonts.px(24), area.width,
                                 area.bottom - top_box.bottom - fonts.px(24))
        pygame.draw.rect(surface, theme.SURFACE_ACTIVE, bottom_box, border_radius=fonts.px(14))
        inner = bottom_box.inflate(-2 * pad, -2 * pad)
        status, text = self._explanation_text(job, paragraph.simple)
        surface.blit(fonts.small.render(status, True, theme.ACCENT), (inner.left, inner.top))
        text_area = pygame.Rect(inner.left, inner.top + fonts.px(40), inner.width, inner.height - fonts.px(80))
        note = "Yapay zekâ yazdı, yanılabilir; esas olan yukarıdaki metindir."
        if job is not None and job.request.removed:
            note = "Belgede yapay zekâya yazılmış bir talimat bulundu ve dikkate alınmadı. " + note
        if text and job is not None and job.status == "hazır":
            surface.blit(fonts.small.render(note, True, theme.INK_SOFT),
                         (inner.left, inner.bottom - fonts.small.get_linesize()))
        self._draw_fitting_text(surface, text, text_area)

    def _explanation_text(self, job: Optional[ExplanationJob], fallback: str) -> Tuple[str, str]:
        """(durum satırı, açıklama metni) üretir; model yoksa hazır açıklamaya düşer."""
        dots = "." * (1 + int(time.monotonic() * 2) % 3)
        if job is None or (job.status == "hata" and fallback):
            reason = job.error if job else self.llm.problem or "Yerel model hazır değil."
            if fallback:
                return f"Hazır açıklama gösteriliyor ({reason})", fallback
            return "Açıklama yapılamıyor", reason
        if job.status == "sırada":
            return f"Sırada bekliyor{dots}", ""
        if job.status == "düşünüyor":
            words = len(job.thinking.split())
            return f"Model düşünüyor{dots}  {job.elapsed():.0f} sn  ({words} kelime düşündü · D: düşünceyi göster)", ""
        if job.status == "yazıyor":  # cevap denetlenmeden gösterilmez
            return f"Açıklama yazılıyor ve denetleniyor{dots}  {job.elapsed():.0f} sn", ""
        if job.status == "hata":
            return "Açıklama yapılamadı", job.error
        places = ", ".join(f"{n}." for n in job.result.kaynaklar)
        return (f"Kaynak: {places} paragraf · {self.llm.model} · {job.input_tokens} + {job.output_tokens} token · "
                f"{job.elapsed():.0f} sn · ${job.usd:.4f}"), job.explanation

    def _draw_highlighted(self, surface: pygame.Surface, text: str, phrases: List[str], rect: pygame.Rect) -> None:
        """Paragrafı, modelin zor bulduğu ifadeleri vurgulayarak kutuya sığan en büyük yazıyla çizer."""
        fonts = self.app.fonts
        spans = phrase_spans(text, phrases)
        for font in (fonts.body, fonts.small):
            lines = layout_words(text, font, rect.width, spans)
            if len(lines) * font.get_linesize() <= rect.height:
                break
        space = font.size(" ")[0]
        y = rect.top
        for line in lines:
            x = rect.left
            for word, marked in line:
                image = font.render(word, True, theme.ACCENT if marked else theme.INK)
                if marked:
                    under = pygame.Rect(x, y + font.get_ascent() + fonts.px(3), image.get_width(), fonts.px(3))
                    pygame.draw.rect(surface, theme.ACCENT_SOFT, under)
                surface.blit(image, (x, y))
                x += image.get_width() + space
            y += font.get_linesize()
            if y > rect.bottom:
                break
        if phrases:
            label = "Zor bulunabilecek kısımlar altı çizili"
            surface.blit(fonts.small.render(label, True, theme.INK_SOFT), (rect.left, rect.bottom - fonts.small.get_linesize()))

    def _draw_thinking(self, surface: pygame.Surface, rect: pygame.Rect, job: ExplanationJob) -> None:
        """Modelin düşünme metninin son satırlarını gösterir (sunumda "düşünüyor" kısmını göstermek için)."""
        fonts = self.app.fonts
        surface.blit(fonts.small.render("Modelin düşüncesi (D: paragrafa dön)", True, theme.ACCENT), rect.topleft)
        lines = wrap_text(job.thinking or "Henüz düşünce yok.", fonts.small, rect.width)
        line_h = fonts.small.get_linesize()
        fit = max(1, (rect.height - line_h) // line_h)
        y = rect.top + line_h
        for line in lines[-fit:]:
            surface.blit(fonts.small.render(line, True, theme.INK_SOFT), (rect.left, y))
            y += line_h

    def _draw_fitting_text(self, surface: pygame.Surface, text: str, rect: pygame.Rect) -> None:
        """Metni alana sığan en büyük yazı boyutuyla çizer."""
        fonts = self.app.fonts
        if not text:
            return
        for font in (fonts.body_large, fonts.body, fonts.small):
            lines = wrap_text(text, font, rect.width)
            if len(lines) * font.get_linesize() <= rect.height:
                break
        y = rect.top
        for line in lines:
            if y + font.get_linesize() > rect.bottom:
                break  # en küçük yazıyla da sığmazsa taşan satırlar gösterilmez
            surface.blit(font.render(line, True, theme.INK), (rect.left, y))
            y += font.get_linesize()

    def _summary_indices(self) -> List[int]:
        """Özette gösterilecek paragraflar: hepsi, ya da çoksa en çok zaman harcanan SUMMARY_ROWS tanesi."""
        stats = self.tracker.stats
        if len(stats) <= SUMMARY_ROWS:
            return list(range(len(stats)))
        ranked = sorted(range(len(stats)), key=lambda i: (not stats[i].needs_help, -stats[i].total_seconds))
        return sorted(ranked[:SUMMARY_ROWS])

    def _draw_summary(self, surface: pygame.Surface) -> None:
        """Paragraflara bakış süresini yatay çubukla gösteren özet ekranını çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        stats_list = self.tracker.stats
        total = self.tracker.total_seconds
        hard = sum(1 for s in stats_list if s.needs_help)
        headline = f"Toplam okuma süresi {int(total // 60)} dk {int(total % 60)} sn"
        headline += f"  ·  Zorlanılan paragraf: {hard}" if hard else "  ·  Zorlanılan paragraf yok"
        draw_text_center(surface, "Okuma özeti", fonts.body_large, theme.INK, (width // 2, fonts.px(150)))
        draw_text_center(surface, headline, fonts.body, theme.INK_SOFT, (width // 2, fonts.px(205)))
        blinks = self.app.eye_health.summary()
        if blinks:
            draw_text_center(surface, blinks, fonts.small, theme.INK_SOFT, (width // 2, fonts.px(243)))

        indices = self._summary_indices()
        top, bottom = fonts.px(270), self.restart_button.rect.top - fonts.px(60)
        row_h = min(fonts.px(110), (bottom - top) // max(1, len(indices)))
        label_x, bar_x = int(width * 0.10), int(width * 0.34)
        bar_max_w = int(width * 0.36)
        shown = [stats_list[i] for i in indices]
        scale_max = max([s.total_seconds for s in shown] + [s.expected_seconds * 1.2 for s in shown]) or 1.0
        bar_h = max(fonts.px(14), row_h // 3)

        for row, i in enumerate(indices):
            stats = stats_list[i]
            center_y = top + row * row_h + row_h // 2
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
                details += " · açıklama istendi"
            surface.blit(fonts.small.render(details, True, theme.INK),
                         (track.right + fonts.px(24), center_y - fonts.small.get_linesize() // 2))

        legend = "Dikey çizgi: kelime sayısına göre beklenen okuma süresi.  Kırmızı: zorlanılan paragraf."
        if len(indices) < len(stats_list):
            legend = f"En çok zaman harcanan {len(indices)} paragraf gösteriliyor.  " + legend
        draw_text_center(surface, legend, fonts.small, theme.INK_SOFT, (width // 2, bottom + fonts.px(20)))
