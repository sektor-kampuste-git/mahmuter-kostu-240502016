"""Arayüz parçaları: bakarak seçilen buton, ilerleme halkası, bakış imleci, uyarı."""

import math
from typing import List, Optional, Tuple

import pygame

from core.dwell import DwellTimer
from ui import theme
from ui.theme import Fonts

Point = Tuple[float, float]


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> List[str]:
    """Metni verilen genişliğe sığacak şekilde satırlara böler."""
    lines: List[str] = []
    for paragraph in text.split("\n"):
        current = ""
        for word in paragraph.split():
            candidate = word if not current else current + " " + word
            if font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        lines.append(current)
    return lines


def grid_rects(count: int, area: pygame.Rect, gap: int, max_w: int, max_h: int) -> List[pygame.Rect]:
    """Verilen alana, satır başına en fazla 3 olacak şekilde ortalanmış kutu konumları üretir."""
    if count <= 0:
        return []
    cols = min(count, 3)
    rows = math.ceil(count / cols)
    box_w = min(max_w, (area.width - gap * (cols - 1)) // cols)
    box_h = min(max_h, (area.height - gap * (rows - 1)) // rows)
    left = area.centerx - (cols * box_w + (cols - 1) * gap) // 2
    top = area.centery - (rows * box_h + (rows - 1) * gap) // 2
    rects = []
    for i in range(count):
        row, col = divmod(i, cols)
        rects.append(pygame.Rect(left + col * (box_w + gap), top + row * (box_h + gap), box_w, box_h))
    return rects


def draw_text_center(surface: pygame.Surface, text: str, font: pygame.font.Font,
                     color: Tuple[int, int, int], center: Point) -> pygame.Rect:
    """Metni verilen noktaya ortalayarak çizer."""
    image = font.render(text, True, color)
    rect = image.get_rect(center=(int(center[0]), int(center[1])))
    surface.blit(image, rect)
    return rect


def draw_ring(surface: pygame.Surface, center: Point, radius: int, thickness: int,
              progress: float, color: Tuple[int, int, int],
              track_color: Optional[Tuple[int, int, int]] = None) -> None:
    """Saat yönünde dolan ilerleme halkası çizer (progress: 0-1)."""
    cx, cy = center
    if track_color is not None:
        pygame.draw.circle(surface, track_color, (int(cx), int(cy)), radius, thickness)
    if progress <= 0:
        return
    steps = max(6, int(72 * progress))
    start = -math.pi / 2  # saat 12 yönünden başla
    angles = [start + 2 * math.pi * progress * i / steps for i in range(steps + 1)]
    inner_radius = radius - thickness
    outer = [(cx + radius * math.cos(a), cy + radius * math.sin(a)) for a in angles]
    inner = [(cx + inner_radius * math.cos(a), cy + inner_radius * math.sin(a)) for a in reversed(angles)]
    pygame.draw.polygon(surface, color, outer + inner)


def draw_gaze_cursor(surface: pygame.Surface, point: Point, fonts: Fonts, progress: float = 0.0) -> None:
    """Bakılan yeri yarı saydam küçük bir daire ve dolan halka ile gösterir."""
    radius = fonts.px(18)
    size = radius * 2 + 4
    dot = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.circle(dot, (*theme.CURSOR, 70), (size // 2, size // 2), radius)
    pygame.draw.circle(dot, (*theme.CURSOR, 200), (size // 2, size // 2), radius, 2)
    surface.blit(dot, (int(point[0]) - size // 2, int(point[1]) - size // 2))
    if progress > 0:
        draw_ring(surface, point, radius + fonts.px(10), fonts.px(6), progress, theme.ACCENT)


def draw_banner(surface: pygame.Surface, text: str, fonts: Fonts) -> None:
    """Ekranın üst ortasına uyarı şeridi çizer."""
    image = fonts.body.render(text, True, theme.WARNING)
    padding_x, padding_y = fonts.px(32), fonts.px(16)
    rect = image.get_rect()
    rect.inflate_ip(padding_x * 2, padding_y * 2)
    # Üst başlık satırının altına yerleştir ki mod başlığını kapatmasın.
    rect.midtop = (surface.get_width() // 2, fonts.px(140))
    pygame.draw.rect(surface, theme.WARNING_SOFT, rect, border_radius=fonts.px(12))
    pygame.draw.rect(surface, theme.WARNING, rect, width=2, border_radius=fonts.px(12))
    surface.blit(image, image.get_rect(center=rect.center))


class GazeButton:
    """Üzerine belirli süre bakınca seçilen buton."""

    def __init__(self, rect: pygame.Rect, label: str, sublabel: str = "",
                 dwell_seconds: Optional[float] = None, hit_padding: int = 0) -> None:
        """rect: görünen alan; dwell_seconds verilmezse genel ayar kullanılır."""
        self.rect = pygame.Rect(rect)
        self.label = label
        self.sublabel = sublabel
        self.dwell_seconds = dwell_seconds
        self.hit_rect = self.rect.inflate(hit_padding * 2, hit_padding * 2)
        self.timer = DwellTimer()
        self.hovered = False
        self.visible = True
        self.caption = ""      # Etiketin altındaki küçük açıklama satırı
        self.warning = False   # True ise buton uyarı renginde çizilir

    def extend_to_screen_edges(self, screen_size: Tuple[int, int], reach: int) -> None:
        """Ekran kenarına yakın butonun algılama alanını kenara kadar uzatır.

        Kullanıcı ekranın dışına doğru bakınca bakış noktası ekranın kenarına sabitlenir.
        Kenardaki butonun algılama alanı kenara kadar uzanırsa bu bakış da butonu seçer;
        böylece köşe butonları küçük görünse de kolayca hedeflenir.
        """
        width, height = screen_size
        r = self.hit_rect
        left = 0 if r.left <= reach else r.left
        top = 0 if r.top <= reach else r.top
        right = width if width - r.right <= reach else r.right
        bottom = height if height - r.bottom <= reach else r.bottom
        self.hit_rect = pygame.Rect(left, top, right - left, bottom - top)

    @property
    def progress(self) -> float:
        """Seçim ilerlemesi (0-1)."""
        return self.timer.progress

    def update(self, gaze: Optional[Point], dt: float, default_dwell: float) -> bool:
        """Bakış butonun üzerindeyse ilerletir; seçim tamamlanınca True döner."""
        if not self.visible:
            self.hovered = False
            self.timer.reset()
            return False
        self.hovered = gaze is not None and self.hit_rect.collidepoint(gaze)
        duration = self.dwell_seconds if self.dwell_seconds is not None else default_dwell
        return self.timer.update(self.hovered, dt, duration)

    def draw(self, surface: pygame.Surface, fonts: Fonts) -> None:
        """Butonu, yazılarını ve alt kenardaki ilerleme çubuğunu çizer."""
        if not self.visible:
            return
        radius = fonts.px(18)
        if self.warning:
            fill, border, bar_color = theme.WARNING_SOFT, theme.WARNING, theme.WARNING
        else:
            fill = theme.SURFACE_ACTIVE if self.hovered else theme.SURFACE
            border = theme.ACCENT if self.hovered else theme.BORDER
            bar_color = theme.ACCENT
        pygame.draw.rect(surface, fill, self.rect, border_radius=radius)
        pygame.draw.rect(surface, border, self.rect, width=3 if self.hovered else 2, border_radius=radius)

        if self.progress > 0:
            bar_h = fonts.px(8)
            inner = self.rect.inflate(-radius * 2, 0)
            bar = pygame.Rect(inner.left, self.rect.bottom - bar_h - fonts.px(10),
                              int(inner.width * self.progress), bar_h)
            pygame.draw.rect(surface, bar_color, bar, border_radius=bar_h // 2)

        if self.caption:
            label_color = theme.WARNING if self.warning else theme.INK
            center_x = self.rect.centerx
            draw_text_center(surface, self.label, fonts.button, label_color,
                             (center_x, self.rect.centery - fonts.px(16)))
            draw_text_center(surface, self.caption, fonts.small, theme.INK_SOFT,
                             (center_x, self.rect.centery + fonts.px(22)))
            return

        if self.sublabel:
            label_y = self.rect.centery - fonts.px(30)
            draw_text_center(surface, self.label, fonts.heading, theme.INK, (self.rect.centerx, label_y))
            lines = wrap_text(self.sublabel, fonts.body, self.rect.width - fonts.px(60))
            y = label_y + fonts.px(62)
            for line in lines:
                draw_text_center(surface, line, fonts.body, theme.INK_SOFT, (self.rect.centerx, y))
                y += fonts.body.get_linesize()
        else:
            draw_text_center(surface, self.label, fonts.button, theme.INK, self.rect.center)
