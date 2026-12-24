"""Basit çizgi ikonları: hazır resim dosyası ya da emoji yerine pygame'in çizim fonksiyonlarıyla.

Her ikon bir merkez noktası ve boyut alır; `t` (saniye) verilirse küçük bir hareket yapar
(tencereden buhar yükselir, nota hafifçe sallanır). Böylece menü canlı görünür ama
dikkat dağıtacak kadar hareketli olmaz.
"""

import math
from typing import Callable, Dict, Tuple

import pygame

Color = Tuple[int, int, int]


def _pot(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Tencere ve üstünden yükselen buhar."""
    body = pygame.Rect(0, 0, r * 1.6, r * 0.95)
    body.midtop = (cx, cy - r * 0.05)
    pygame.draw.rect(s, color, body, width=w, border_radius=int(r * 0.18))
    pygame.draw.line(s, color, (body.left - r * 0.25, body.top + r * 0.2), (body.left, body.top + r * 0.2), w)
    pygame.draw.line(s, color, (body.right, body.top + r * 0.2), (body.right + r * 0.25, body.top + r * 0.2), w)
    pygame.draw.line(s, color, (body.left - r * 0.1, body.top), (body.right + r * 0.1, body.top), w)
    for i, dx in enumerate((-0.4, 0.0, 0.4)):  # buhar: yukarı doğru dalgalanan üç çizgi
        x0 = cx + dx * r
        rise = (t * 0.6 + i * 0.33) % 1.0
        points = [(x0 + math.sin((k / 6 + rise) * 2 * math.pi) * r * 0.08, cy - r * 0.2 - k * r * 0.12)
                  for k in range(6)]
        pygame.draw.lines(s, color, False, points, max(1, w - 1))


def _note(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Sekizlik nota (hafifçe sallanır)."""
    tilt = math.sin(t * 2.0) * r * 0.06
    head = pygame.Rect(0, 0, r * 0.75, r * 0.55)
    head.center = (cx - r * 0.25, cy + r * 0.5)
    pygame.draw.ellipse(s, color, head)
    stem_x = head.right - w / 2
    top = (stem_x + tilt, cy - r * 0.8)
    pygame.draw.line(s, color, (stem_x, head.centery), top, w + 1)
    pygame.draw.lines(s, color, False, [top, (top[0] + r * 0.45, top[1] + r * 0.35), (top[0] + r * 0.35, top[1] + r * 0.75)], w)


def _book(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Açık kitap: iki sayfa ve satır çizgileri."""
    left = [(cx, cy - r * 0.55), (cx - r * 0.95, cy - r * 0.7), (cx - r * 0.95, cy + r * 0.55), (cx, cy + r * 0.7)]
    right = [(cx, cy - r * 0.55), (cx + r * 0.95, cy - r * 0.7), (cx + r * 0.95, cy + r * 0.55), (cx, cy + r * 0.7)]
    pygame.draw.polygon(s, color, left, w)
    pygame.draw.polygon(s, color, right, w)
    for k in range(3):
        y = cy - r * 0.3 + k * r * 0.28
        pygame.draw.line(s, color, (cx - r * 0.75, y - r * 0.05), (cx - r * 0.2, y + r * 0.02), max(1, w - 1))
        pygame.draw.line(s, color, (cx + r * 0.2, y + r * 0.02), (cx + r * 0.75, y - r * 0.05), max(1, w - 1))


def _gear(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Dişli (ayarlar), yavaşça döner."""
    teeth = 8
    points = []
    for k in range(teeth * 2):
        angle = t * 0.4 + k * math.pi / teeth
        radius = r * (0.85 if k % 2 == 0 else 0.62)
        points.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    pygame.draw.polygon(s, color, points, w)
    pygame.draw.circle(s, color, (int(cx), int(cy)), int(r * 0.25), w)


def _target(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Hedef (hızlı düzelt): iç içe halkalar, ortadaki nokta atar."""
    pygame.draw.circle(s, color, (int(cx), int(cy)), int(r * 0.85), w)
    pygame.draw.circle(s, color, (int(cx), int(cy)), int(r * 0.5), w)
    pulse = 1 + 0.15 * math.sin(t * 4)
    pygame.draw.circle(s, color, (int(cx), int(cy)), int(r * 0.18 * pulse))


def _crosshair(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Artı işareti ve köşe çizgileri (kalibrasyon)."""
    pygame.draw.circle(s, color, (int(cx), int(cy)), int(r * 0.15))
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        pygame.draw.line(s, color, (cx + dx * r * 0.35, cy + dy * r * 0.35), (cx + dx * r * 0.85, cy + dy * r * 0.85), w)
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        x, y = cx + sx * r * 0.85, cy + sy * r * 0.85
        pygame.draw.line(s, color, (x, y), (x - sx * r * 0.3, y), w)
        pygame.draw.line(s, color, (x, y), (x, y - sy * r * 0.3), w)


def _eye(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Göz (göz molası): birkaç saniyede bir kırpılır."""
    phase = t % 4.0
    openness = abs(phase - 0.15) / 0.15 if phase < 0.3 else 1.0
    steps = 12
    top = [(cx + r * (2 * k / steps - 1), cy - math.sin(math.pi * k / steps) * r * 0.55 * openness)
           for k in range(steps + 1)]
    bottom = [(x, 2 * cy - y) for x, y in top]
    pygame.draw.lines(s, color, False, top, w)
    pygame.draw.lines(s, color, False, bottom, w)
    if openness > 0.5:
        pygame.draw.circle(s, color, (int(cx), int(cy)), int(r * 0.28))


def _speech(s: pygame.Surface, cx: float, cy: float, r: float, color: Color, t: float, w: int) -> None:
    """Konuşma balonu: içindeki üç nokta sırayla yükselir."""
    left, right, top, bottom = cx - r * 0.95, cx + r * 0.95, cy - r * 0.75, cy + r * 0.4
    pygame.draw.rect(s, color, pygame.Rect(left, top, right - left, bottom - top), width=w, border_radius=int(r * 0.3))
    pygame.draw.lines(s, color, False, [(cx - r * 0.45, bottom), (cx - r * 0.5, cy + r * 0.85), (cx, bottom)], w)
    for i in range(3):
        lift = max(0.0, math.sin(t * 2.5 - i * 0.8)) * r * 0.12
        pygame.draw.circle(s, color, (int(cx + (i - 1) * r * 0.45), int((top + bottom) / 2 - lift)), max(2, int(r * 0.1)))


ICONS: Dict[str, Callable] = {"pot": _pot, "note": _note, "book": _book, "speech": _speech, "gear": _gear,
                               "target": _target, "crosshair": _crosshair, "eye": _eye}


def draw_icon(surface: pygame.Surface, name: str, center: Tuple[float, float], size: float,
              color: Color, t: float = 0.0, width: int = 3) -> None:
    """Adı verilen ikonu `size` yarıçapında çizer; bilinmeyen ad sessizce atlanır."""
    painter = ICONS.get(name)
    if painter is not None:
        painter(surface, center[0], center[1], size, color, t, width)
