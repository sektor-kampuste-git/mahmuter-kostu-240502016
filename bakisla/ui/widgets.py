"""Arayüz parçaları: bakarak seçilen buton, ilerleme halkası, bakış imleci, uyarı."""

import math
import time
from typing import List, Optional, Tuple

import pygame

from core.dwell import DwellTimer
from ui import theme
from ui.icons import draw_icon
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


def draw_gaze_cursor(surface: pygame.Surface, point: Point, fonts: Fonts, progress: float = 0.0,
                     scale: float = 1.0) -> None:
    """Bakılan yeri yumuşak parıltılı yarı saydam bir daire ve dolan halka ile gösterir."""
    radius = max(6, int(fonts.px(18) * scale))
    glow = radius * 2
    size = glow * 2 + 4
    dot = pygame.Surface((size, size), pygame.SRCALPHA)
    center = (size // 2, size // 2)
    for k in range(4):  # dıştan içe koyulaşan halkalar: yumuşak parıltı
        pygame.draw.circle(dot, (*theme.CURSOR, 10 + 8 * k), center, glow - k * (glow - radius) // 4)
    pygame.draw.circle(dot, (*theme.CURSOR, 80), center, radius)
    pygame.draw.circle(dot, (*theme.CURSOR, 220), center, radius, 2)
    surface.blit(dot, (int(point[0]) - size // 2, int(point[1]) - size // 2))
    if progress > 0:
        draw_ring(surface, point, radius + fonts.px(10), fonts.px(6), progress, theme.ACCENT)


def draw_banner(surface: pygame.Surface, text: str, fonts: Fonts) -> pygame.Rect:
    """Ekranın üst ortasına uyarı şeridi çizer; şeridin alanını döndürür."""
    image = fonts.body.render(text, True, theme.WARNING)
    padding_x, padding_y = fonts.px(32), fonts.px(16)
    rect = image.get_rect()
    rect.inflate_ip(padding_x * 2, padding_y * 2)
    # Üst başlık ve alt başlık satırının altına yerleştir ki onları kapatmasın.
    rect.midtop = (surface.get_width() // 2, fonts.px(158))
    pygame.draw.rect(surface, theme.WARNING_SOFT, rect, border_radius=fonts.px(12))
    pygame.draw.rect(surface, theme.WARNING, rect, width=2, border_radius=fonts.px(12))
    surface.blit(image, image.get_rect(center=rect.center))
    return rect


def draw_pose_banner(surface: pygame.Surface, hint: str, offset: Point, fonts: Fonts) -> None:
    """Duruş uyarısı: yön cümlesi ve küçük bir gösterge (halka = kalibrasyon yeri, nokta = baş).

    Kullanıcı noktayı halkanın içine getirince kalibrasyondaki duruşa dönmüş olur.
    """
    image = fonts.body.render(hint, True, theme.WARNING)
    gauge = fonts.px(64)
    pad = fonts.px(18)
    rect = pygame.Rect(0, 0, image.get_width() + gauge + 3 * pad, max(image.get_height(), gauge) + 2 * pad)
    rect.midtop = (surface.get_width() // 2, fonts.px(158))
    pygame.draw.rect(surface, theme.WARNING_SOFT, rect, border_radius=fonts.px(12))
    pygame.draw.rect(surface, theme.WARNING, rect, width=2, border_radius=fonts.px(12))
    center = (rect.left + pad + gauge // 2, rect.centery)
    pygame.draw.circle(surface, theme.SURFACE, center, gauge // 2)
    pygame.draw.circle(surface, theme.ACCENT, center, gauge // 5, 2)  # hedef: kalibrasyon duruşu
    dot = (int(center[0] + offset[0] * gauge * 0.42), int(center[1] + offset[1] * gauge * 0.42))
    pygame.draw.circle(surface, theme.WARNING, dot, fonts.px(7))
    surface.blit(image, image.get_rect(midleft=(rect.left + 2 * pad + gauge, rect.centery)))


class GazeButton:
    """Üzerine belirli süre bakınca seçilen buton.

    Bakış gelince renk ve gölge yumuşakça değişir (hover_level 0'dan 1'e kayar); bu, kullanıcıya
    "bakışın burada" geri bildirimini ani bir renk sıçraması olmadan verir.
    """

    # Bir buton bakarak seçildiğinde çağrılan dinleyici (App kayma düzeltmesi için ayarlar).
    selection_listener = None

    def __init__(self, rect: pygame.Rect, label: str, sublabel: str = "",
                 dwell_seconds: Optional[float] = None, hit_padding: int = 0,
                 icon: str = "", accent: Optional[Tuple[int, int, int]] = None) -> None:
        """rect: görünen alan; dwell_seconds verilmezse genel ayar kullanılır; icon: ui/icons.py adı."""
        self.rect = pygame.Rect(rect)
        self.label = label
        self.sublabel = sublabel
        self.dwell_seconds = dwell_seconds
        self.hit_rect = self.rect.inflate(hit_padding * 2, hit_padding * 2)
        self.timer = DwellTimer()
        self.hovered = False
        self.hover_level = 0.0  # 0 = bakılmıyor, 1 = bakılıyor (yumuşak geçiş)
        self.visible = True
        self.caption = ""      # Etiketin altındaki küçük açıklama satırı
        self.warning = False   # True ise buton uyarı renginde çizilir
        self.icon = icon
        self.accent = accent   # None ise temanın vurgu rengi kullanılır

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
            self.hover_level = 0.0
            self.timer.reset()
            return False
        self.hovered = gaze is not None and self.hit_rect.collidepoint(gaze)
        # Bakış gelince/gidince geri bildirim saniyenin ~1/6'sında yumuşakça değişir.
        step = dt * 6.0
        self.hover_level = min(1.0, self.hover_level + step) if self.hovered else max(0.0, self.hover_level - step)
        duration = self.dwell_seconds if self.dwell_seconds is not None else default_dwell
        selected = self.timer.update(self.hovered, dt, duration)
        if selected and GazeButton.selection_listener is not None:
            GazeButton.selection_listener(self)
        return selected

    def draw(self, surface: pygame.Surface, fonts: Fonts) -> None:
        """Butonu (gölge, yumuşak vurgu, ikon), yazılarını ve ilerleme çubuğunu çizer."""
        if not self.visible:
            return
        radius = fonts.px(18)
        accent = self.accent or theme.ACCENT
        h = self.hover_level
        if self.warning:
            fill, border, bar_color = theme.WARNING_SOFT, theme.WARNING, theme.WARNING
        else:
            fill = theme.mix(theme.SURFACE, theme.SURFACE_ACTIVE, h)
            border = theme.mix(theme.BORDER, accent, h)
            bar_color = accent
        lift = int(fonts.px(4) * h)  # bakılınca buton hafifçe yükselir, gölgesi belirginleşir
        rect = self.rect.move(0, -lift)
        shadow = self.rect.move(0, fonts.px(3))
        pygame.draw.rect(surface, theme.SHADOW, shadow, border_radius=radius)
        pygame.draw.rect(surface, fill, rect, border_radius=radius)
        pygame.draw.rect(surface, border, rect, width=2 + int(h + 0.5), border_radius=radius)

        if self.progress > 0:
            bar_h = fonts.px(8)
            inner = rect.inflate(-radius * 2, 0)
            bar = pygame.Rect(inner.left, rect.bottom - bar_h - fonts.px(10),
                              int(inner.width * self.progress), bar_h)
            pygame.draw.rect(surface, bar_color, bar, border_radius=bar_h // 2)

        if self.caption:
            label_color = theme.WARNING if self.warning else theme.INK
            draw_text_center(surface, self.label, fonts.button, label_color,
                             (rect.centerx, rect.centery - fonts.px(16)))
            draw_text_center(surface, self.caption, fonts.small, theme.INK_SOFT,
                             (rect.centerx, rect.centery + fonts.px(22)))
            return

        if self.sublabel:
            label_y = rect.centery - fonts.px(30)
            if self.icon:  # büyük kutu: ikon üstte, başlık ve açıklama altta
                icon_size = min(rect.width, rect.height) * 0.16
                draw_icon(surface, self.icon, (rect.centerx, label_y - icon_size * 1.5), icon_size,
                          accent, t=time.monotonic() * (1.0 + 2.0 * h), width=fonts.px(4))
                label_y += int(icon_size * 0.6)
            draw_text_center(surface, self.label, fonts.heading, theme.INK, (rect.centerx, label_y))
            lines = wrap_text(self.sublabel, fonts.body, rect.width - fonts.px(60))
            y = label_y + fonts.px(62)
            for line in lines:
                draw_text_center(surface, line, fonts.body, theme.INK_SOFT, (rect.centerx, y))
                y += fonts.body.get_linesize()
        elif self.icon:  # küçük buton: ikon solda, yazı sağda
            icon_size = rect.height * 0.22
            label = fonts.button.render(self.label, True, theme.INK)
            total = icon_size * 2 + fonts.px(14) + label.get_width()
            left = rect.centerx - total / 2
            draw_icon(surface, self.icon, (left + icon_size, rect.centery), icon_size, accent,
                      t=time.monotonic() * (1.0 + 2.0 * h), width=fonts.px(3))
            surface.blit(label, label.get_rect(midleft=(left + icon_size * 2 + fonts.px(14), rect.centery)))
        else:
            draw_text_center(surface, self.label, fonts.button, theme.INK, rect.center)
