"""Mod 2: Nota Sayfası Çevirici.

Nota sayfası ekranın ortasında, ekran yüksekliğine sığacak şekilde gösterilir.
Sayfa çevirme bölgeleri ekranın alt köşelerindedir ve sayfanın dışında kalır:

    ┌──────┐          ┌─────────────┐        Sayfa 2 / 5
    │ Menü │          │             │
    └──────┘          │  nota       │
                      │  sayfası    │
    ┌────────┐        │             │        ┌─────────┐
    │ Önceki │        │             │        │ Sonraki │
    └────────┘        └─────────────┘        └─────────┘

Müzisyen sayfanın alt satırlarını okurken bakışı sayfanın alt ortasındadır,
köşelere gitmez. Yine de yanlış çevirmeyi önlemek için:
- köşe bölgeleri küçük tutulur,
- bu modda bekleme süresi daha uzundur (varsayılan 2 sn).
Ekran kenarına doğru bakış, ekran sınırına "yapıştığı" için köşeler
küçük olsa da kolay hedeflenir.

Akan sayfa (soldaki buton): açıkken köşeye bakmaya gerek kalmaz; sayfanın o anda okunmayan yarısı
kendiliğinden yenilenir (mantığı: core/half_page.py). Köşe butonları yine çalışır; tekrar (röpriz)
için geri dönmek gerektiğinde "Önceki" kullanılır.
"""

from typing import Dict, Optional

import numpy as np
import pygame

from core.half_page import HalfPageFlow, ink_profile, quiet_row
from core.sheet_pages import open_sheet_folder
from screens.base import ModeScreen, Point
from ui import theme
from ui.widgets import GazeButton, draw_text_center

TURN_ANIMATION_SECONDS = 0.35
BADGE_HIGHLIGHT_SECONDS = 1.0
CACHE_RADIUS = 2  # Bellekte tutulacak komşu sayfa sayısı


class SheetMusicScreen(ModeScreen):
    """Nota sayfalarını gösteren ve bakarak çeviren ekran."""

    mode_key = "sheet"
    allow_eye_gestures = False  # enstrümana, aşağıya bakan göz kameraya kapalı görünebilir

    def __init__(self, app) -> None:
        """Köşe bölgelerini ve sayfa alanını hesaplar; notalar ilk açılışta yüklenir."""
        super().__init__(app)
        self.title = ""  # Başlık sayfanın üstüne binmesin diye sağ üstte ayrıca yazılıyor
        fonts = app.fonts
        width, height = app.screen_size
        margin = fonts.px(24)
        zone_w, zone_h = fonts.px(260), fonts.px(190)
        dwell = app.settings.sheet_dwell_seconds

        self.prev_zone = GazeButton(pygame.Rect(margin, height - margin - zone_h, zone_w, zone_h),
                                    "Önceki", dwell_seconds=dwell)
        self.next_zone = GazeButton(pygame.Rect(width - margin - zone_w, height - margin - zone_h,
                                                zone_w, zone_h), "Sonraki", dwell_seconds=dwell)
        flow_rect = pygame.Rect(margin, 0, zone_w, fonts.px(120))
        flow_rect.centery = (self.menu_button.rect.bottom + self.prev_zone.rect.top) // 2
        self.flow_button = GazeButton(flow_rect, "Akan sayfa", dwell_seconds=dwell)
        self.add_buttons(self.prev_zone, self.next_zone, self.flow_button)

        # Sayfa alanı: köşe bölgelerine ve menü butonuna çakışmayacak orta şerit.
        side = margin + zone_w + fonts.px(24)
        self.page_area = pygame.Rect(side, fonts.px(12), width - 2 * side, height - fonts.px(24))

        self.source = None
        self.load_error = ""
        self.flow = HalfPageFlow(0)
        self._cache: Dict[int, Optional[pygame.Surface]] = {}
        self._ink: Dict[int, np.ndarray] = {}   # sayfaların satır satır mürekkep miktarı
        self._anim_old: Optional[pygame.Surface] = None
        self._anim_direction = 0
        self._anim_time = 0.0
        self._badge_time = BADGE_HIGHLIGHT_SECONDS

    # ------------------------------------------------------------------ yükleme

    def on_enter(self, **kwargs) -> None:
        """Notalar yüklenmemişse (veya önceki denemede hata olduysa) klasörü okur."""
        super().on_enter(**kwargs)
        if self.source is None:
            self.source, self.load_error = open_sheet_folder(self.app.settings.sheet_dir)
            self.flow = HalfPageFlow(self.page_count)
            self._cache.clear()
        self._refresh_zones()

    @property
    def page_count(self) -> int:
        """Toplam sayfa sayısı (nota yoksa 0)."""
        return self.source.page_count() if self.source else 0

    @property
    def page(self) -> int:
        """Açık sayfa. Sayfa bölünmüşse üst yarıdaki (yeni) sayfa."""
        return self.flow.upper

    def _page_surface(self, index: int) -> Optional[pygame.Surface]:
        """Sayfayı önbellekten verir; yoksa oluşturup önbelleğe koyar."""
        if index not in self._cache:
            try:
                image = self.source.render(index, self.page_area.width, self.page_area.height)
                surface = pygame.image.frombuffer(image.rgb, (image.width, image.height), "RGB").convert()
                pixels = np.frombuffer(image.rgb, dtype=np.uint8).reshape(image.height, image.width, 3)
                self._ink[index] = ink_profile(pixels[:, :, 1])  # yeşil kanal, gri tona yeterince yakın
            except Exception as exc:  # Bozuk dosya programı durdurmasın
                print(f"[nota] Sayfa {index + 1} açılamadı: {exc}")
                surface = None
            self._cache[index] = surface
        return self._cache[index]

    def _trim_cache(self) -> None:
        """Açık sayfadan uzak sayfaları bellekten siler."""
        for index in list(self._cache):
            if abs(index - self.page) > CACHE_RADIUS:
                del self._cache[index]
                self._ink.pop(index, None)

    # ------------------------------------------------------------------ güncelleme

    def handle_event(self, event: pygame.event.Event) -> None:
        """Ok tuşları ve PageUp/PageDown ile de sayfa çevrilebilir (pedallar bu tuşları gönderir)."""
        if event.type != pygame.KEYDOWN:
            return
        if event.key in (pygame.K_RIGHT, pygame.K_PAGEDOWN, pygame.K_SPACE):
            self._turn(+1)
        elif event.key in (pygame.K_LEFT, pygame.K_PAGEUP):
            self._turn(-1)

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Köşe bölgelerini kontrol eder, animasyonu ilerletir, komşu sayfayı önceden hazırlar."""
        self._anim_time = min(TURN_ANIMATION_SECONDS, self._anim_time + dt)
        self._badge_time = min(BADGE_HIGHLIGHT_SECONDS, self._badge_time + dt)
        if not self.source:
            return

        default = self.app.settings.dwell_seconds
        if self.next_zone.update(gaze, dt, default):
            self._turn(+1)
        elif self.prev_zone.update(gaze, dt, default):
            self._turn(-1)
        if self.flow_button.update(gaze, dt, default):
            self._toggle_flow()
        elif self.app.prefs.sheet_flow and self.flow.update(self._reading_position(gaze), dt):
            self._badge_time = 0.0
            self._trim_cache()
            self._refresh_zones()

        # Bir sonraki sayfayı şimdiden hazırla ki çevirince beklenmesin (kare başına en fazla bir sayfa).
        for neighbor in (self.page + 1, self.page - 1):
            if 0 <= neighbor < self.page_count and neighbor not in self._cache:
                self._page_surface(neighbor)
                break

    def _reading_position(self, gaze: Optional[Point]) -> Optional[float]:
        """Bakışın sayfadaki dikey yeri (0 üst, 1 alt); sayfaya bakılmıyorsa None."""
        if gaze is None or not self.page_area.collidepoint(gaze):
            return None
        return (gaze[1] - self.page_area.top) / self.page_area.height

    def _toggle_flow(self) -> None:
        """Akan sayfayı açar/kapatır ve tercihi kaydeder."""
        prefs = self.app.prefs
        prefs.sheet_flow = not prefs.sheet_flow
        self.app.apply_preferences(save=True)
        self.flow.go_to(self.flow.lower)
        self._refresh_zones()
        if prefs.sheet_flow:
            self.app.show_toast("Akan sayfa açık: okumadığınız yarı kendiliğinden yenilenir.", 4.0)

    def _turn(self, direction: int) -> None:
        """Sayfayı ileri (+1) veya geri (-1) çevirir ve geri bildirim animasyonunu başlatır."""
        if not self.source:
            return
        if self.flow.is_split:
            # Yarım çevrilmişken: ileri = yeni sayfanın tamamı, geri = eski sayfanın tamamı.
            self.flow.go_to(self.flow.upper if direction > 0 else self.flow.lower)
            self._badge_time = 0.0
            self._refresh_zones()
            return
        new_page = self.page + direction
        if not 0 <= new_page < self.page_count:
            return
        self._anim_old = self._page_surface(self.page)
        self._anim_direction = direction
        self._anim_time = 0.0
        self._badge_time = 0.0
        self.flow.go_to(new_page)
        self._trim_cache()
        self._refresh_zones()

    def _refresh_zones(self) -> None:
        """İlk sayfada 'Önceki', son sayfada 'Sonraki' bölgesini gizler."""
        loaded = self.source is not None
        self.prev_zone.visible = loaded and (self.page > 0 or self.flow.is_split)
        self.next_zone.visible = loaded and (self.page < self.page_count - 1 or self.flow.is_split)
        self.flow_button.visible = loaded and self.page_count > 1
        self.flow_button.caption = "açık" if self.app.prefs.sheet_flow else "kapalı"

    # ------------------------------------------------------------------ çizim

    def draw_mode(self, surface: pygame.Surface) -> None:
        """Sayfayı (çevirme animasyonuyla), sayfa numarasını ve köşe bölgelerini çizer."""
        fonts = self.app.fonts
        if not self.source:
            width, height = surface.get_size()
            draw_text_center(surface, self.load_error, fonts.body_large, theme.WARNING, (width // 2, height // 2))
            draw_text_center(surface, "Notaları data/notalar klasörüne koyun.", fonts.body,
                             theme.INK_SOFT, (width // 2, height // 2 + fonts.px(70)))
            return

        self._draw_pages(surface)
        self._draw_badge(surface)
        for zone, text in ((self.prev_zone, "İlk sayfa"), (self.next_zone, "Son sayfa")):
            if zone.visible:
                zone.draw(surface, fonts)
            else:
                draw_text_center(surface, text, fonts.small, theme.INK_SOFT, zone.rect.center)
        self.flow_button.draw(surface, fonts)

    def _draw_pages(self, surface: pygame.Surface) -> None:
        """Animasyon sürüyorsa eski sayfayı kaydırıp yenisini getirir, yoksa sayfayı ortada çizer."""
        if self.flow.is_split:
            self._draw_split(surface)
            return
        area = self.page_area
        current = self._page_surface(self.page)
        progress = self._anim_time / TURN_ANIMATION_SECONDS
        eased = 1 - (1 - progress) ** 3
        shift = int(area.width * 0.25 * (1 - eased)) * self._anim_direction

        previous_clip = surface.get_clip()
        surface.set_clip(area)
        if progress < 1 and self._anim_old is not None:
            old_rect = self._anim_old.get_rect(center=area.center)
            old_rect.x -= int(area.width * 0.25 * eased) * self._anim_direction
            faded = self._anim_old.copy()
            faded.set_alpha(int(255 * (1 - eased)))
            surface.blit(faded, old_rect)
        if current is None:
            draw_text_center(surface, f"Sayfa {self.page + 1} açılamadı.", self.app.fonts.body,
                             theme.WARNING, area.center)
        else:
            rect = current.get_rect(center=area.center)
            rect.x += shift
            if progress < 1:
                current.set_alpha(int(255 * eased))
            else:
                current.set_alpha(None)
            pygame.draw.rect(surface, theme.BORDER, rect.inflate(4, 4), width=2)
            surface.blit(current, rect)
        surface.set_clip(previous_clip)

    def _draw_split(self, surface: pygame.Surface) -> None:
        """Üstte yeni sayfanın üst yarısını, altta okunan sayfanın alt yarısını çizer."""
        fonts = self.app.fonts
        upper, lower = self._page_surface(self.flow.upper), self._page_surface(self.flow.lower)
        if upper is None or lower is None:
            draw_text_center(surface, "Sayfa açılamadı.", fonts.body, theme.WARNING, self.page_area.center)
            return
        upper_rect = upper.get_rect(center=self.page_area.center)
        lower_rect = lower.get_rect(center=self.page_area.center)
        split = quiet_row([self._ink[self.flow.upper], self._ink[self.flow.lower]])
        line_y = lower_rect.top + split
        surface.blit(lower, (lower_rect.left, line_y), pygame.Rect(0, split, lower_rect.width, lower_rect.height))
        upper_part = pygame.Rect(0, 0, upper_rect.width, line_y - upper_rect.top)
        surface.blit(upper, upper_rect.topleft, upper_part)
        frame = upper_rect.union(lower_rect).inflate(4, 4)
        pygame.draw.rect(surface, theme.BORDER, frame, width=2)
        color = theme.MODE["sheet"]
        pygame.draw.line(surface, color, (frame.left, line_y), (frame.right, line_y), fonts.px(4))
        # Hangi yarının hangi sayfa olduğu: notaların üstüne binmesin diye sayfanın dışında.
        left, gap = frame.right + fonts.px(14), fonts.px(6)
        above = fonts.small.render(f"↑ {self.flow.upper + 1}. sayfa", True, color)
        below = fonts.small.render(f"↓ {self.flow.lower + 1}. sayfa", True, color)
        surface.blit(above, above.get_rect(bottomleft=(left, line_y - gap)))
        surface.blit(below, below.get_rect(topleft=(left, line_y + gap)))

    def _draw_badge(self, surface: pygame.Surface) -> None:
        """Sağ üste sayfa numarasını yazar; sayfa yeni çevrildiyse vurgulu gösterir."""
        fonts = self.app.fonts
        width = surface.get_width()
        margin = fonts.px(24)
        rect = pygame.Rect(0, margin, self.next_zone.rect.width, fonts.px(90))
        rect.right = width - margin

        highlight = self._badge_time < BADGE_HIGHLIGHT_SECONDS
        fill = theme.ACCENT if highlight else theme.SURFACE
        text_color = theme.SURFACE if highlight else theme.INK
        pygame.draw.rect(surface, fill, rect, border_radius=fonts.px(18))
        pygame.draw.rect(surface, theme.ACCENT if highlight else theme.BORDER, rect, width=2,
                         border_radius=fonts.px(18))
        pages = f"{self.flow.lower + 1}-{self.flow.upper + 1}" if self.flow.is_split else f"{self.page + 1}"
        draw_text_center(surface, f"Sayfa {pages} / {self.page_count}", fonts.button,
                         text_color, rect.center)
        draw_text_center(surface, self.source.name, fonts.small, theme.INK_SOFT,
                         (rect.centerx, rect.bottom + fonts.px(24)))
