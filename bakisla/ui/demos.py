"""Kalibrasyon anlatımındaki küçük canlandırmalar: ne yapılacağını yazıyla birlikte gösterir.

Solda minik bir ekran ve üzerinde nokta, sağda bir yüz çizilir. Yüzün göz bebekleri noktayı izler;
baş hareketi anlatılırken yüz döner ama göz bebekleri noktada kalır.
"""

import math
from typing import Sequence, Tuple

import pygame

from ui import theme
from ui.theme import Fonts

Point = Tuple[float, float]
POINT_SECONDS = 1.1   # canlandırmada nokta bir yerde bu kadar kalır
TURN_SECONDS = 4.0    # başın bir sağa bir sola tam turu


def _draw_face(surface: pygame.Surface, center: Point, r: float, turn: Point, look: Point, width: int) -> None:
    """Basit bir yüz çizer. turn: başın dönüşü, look: göz bebeklerinin yönü (ekran yönünde, -1..1)."""
    cx, cy = center
    outline = pygame.Rect(0, 0, int(r * 1.7), int(r * 2.1))
    outline.center = (int(cx), int(cy))
    pygame.draw.ellipse(surface, theme.SURFACE, outline)
    pygame.draw.ellipse(surface, theme.INK, outline, width)
    fx, fy = cx + turn[0] * r * 0.17, cy + turn[1] * r * 0.24  # baş dönünce gözler ve burun birlikte kayar
    for side in (-1, 1):
        eye = pygame.Rect(0, 0, int(r * 0.5), int(r * 0.34))
        eye.center = (int(fx + side * r * 0.36), int(fy - r * 0.2))
        pygame.draw.ellipse(surface, theme.BACKGROUND, eye)
        pygame.draw.ellipse(surface, theme.INK, eye, max(1, width - 1))
        pupil = (int(eye.centerx + look[0] * r * 0.13), int(eye.centery + look[1] * r * 0.07))
        pygame.draw.circle(surface, theme.ACCENT, pupil, int(r * 0.1))
    nose_x = fx + turn[0] * r * 0.12
    pygame.draw.line(surface, theme.INK, (nose_x, fy), (nose_x + r * 0.04, fy + r * 0.28), max(1, width - 1))
    pygame.draw.line(surface, theme.INK, (fx - r * 0.2, fy + r * 0.55), (fx + r * 0.2, fy + r * 0.55), width)


def _layout(area: pygame.Rect) -> Tuple[pygame.Rect, Point, float]:
    """Canlandırma alanını minik ekran (solda) ve yüz (sağda) olarak böler."""
    screen = pygame.Rect(0, 0, int(area.height * 1.5), int(area.height * 0.94))
    face_r = area.height * 0.4
    gap = area.height * 0.35
    left = area.centerx - (screen.width + gap + face_r * 1.7) / 2
    screen.midleft = (int(left), area.centery)
    return screen, (screen.right + gap + face_r * 0.85, area.centery), face_r


def _draw_small_screen(surface: pygame.Surface, screen: pygame.Rect, fonts: Fonts) -> None:
    """Minik ekranın çerçevesi."""
    pygame.draw.rect(surface, theme.SURFACE, screen, border_radius=fonts.px(12))
    pygame.draw.rect(surface, theme.BORDER, screen, fonts.px(3), border_radius=fonts.px(12))


def _draw_dot(surface: pygame.Surface, position: Point, fonts: Fonts) -> None:
    """Kalibrasyondaki noktanın küçüğü."""
    center = (int(position[0]), int(position[1]))
    pygame.draw.circle(surface, theme.ACCENT_SOFT, center, fonts.px(16))
    pygame.draw.circle(surface, theme.ACCENT, center, fonts.px(8))


def draw_points_demo(surface: pygame.Surface, area: pygame.Rect, points: Sequence[Point], t: float,
                     fonts: Fonts) -> None:
    """Nokta sırayla gezer, baş sabit durur, yalnızca göz bebekleri izler. points: 0-1 oranları."""
    screen, face, r = _layout(area)
    _draw_small_screen(surface, screen, fonts)
    spots = [(screen.left + screen.width * (0.08 + 0.84 * x), screen.top + screen.height * (0.1 + 0.8 * y))
             for x, y in points]
    for x, y in spots:
        pygame.draw.circle(surface, theme.BORDER, (int(x), int(y)), fonts.px(5))
    step, part = divmod(t / POINT_SECONDS, 1.0)
    index = int(step) % len(spots)
    ease = min(1.0, part / 0.35)
    ease = 1 - (1 - ease) ** 3
    start = spots[index - 1] if step >= 1 else spots[index]
    dot = tuple(a + (b - a) * ease for a, b in zip(start, spots[index]))
    _draw_dot(surface, dot, fonts)
    look = ((dot[0] - screen.centerx) / (screen.width / 2), (dot[1] - screen.centery) / (screen.height / 2))
    _draw_face(surface, face, r, (0.0, 0.0), look, fonts.px(3))


def draw_head_demo(surface: pygame.Surface, area: pygame.Rect, horizontal: bool, t: float, fonts: Fonts) -> None:
    """Nokta ortada durur; baş döner, göz bebekleri ters yöne kayarak noktada kalır."""
    screen, face, r = _layout(area)
    _draw_small_screen(surface, screen, fonts)
    _draw_dot(surface, screen.center, fonts)
    swing = math.sin(t * 2 * math.pi / TURN_SECONDS)
    turn = (swing, 0.0) if horizontal else (0.0, swing)
    # Göstergenin küçüğü: gerçek bölümde de aynı çizgi ve iki halka görünür.
    half = fonts.px(90 if horizontal else 62)
    if horizontal:
        origin, axis = (screen.centerx, screen.centery + fonts.px(56)), (1, 0)
    else:
        origin, axis = (screen.centerx + fonts.px(70), screen.centery), (0, 1)

    def at(k: float) -> Tuple[int, int]:
        """Gösterge üzerindeki yer (k: -1..1)."""
        return int(origin[0] + axis[0] * k * half), int(origin[1] + axis[1] * k * half)

    pygame.draw.line(surface, theme.BORDER, at(-1), at(1), fonts.px(3))
    for side in (-1, 1):
        pygame.draw.line(surface, theme.WARNING, at(side), at(side * 1.3), fonts.px(4))
        reached = swing * side > 0.6
        pygame.draw.circle(surface, theme.ACCENT if reached else theme.SURFACE, at(side * 0.75), fonts.px(9))
        pygame.draw.circle(surface, theme.ACCENT, at(side * 0.75), fonts.px(9), fonts.px(2))
    pygame.draw.circle(surface, theme.INK, at(swing * 0.9), fonts.px(6))
    _draw_face(surface, face, r, turn, (-turn[0] * 0.8, -turn[1] * 0.8), fonts.px(3))
