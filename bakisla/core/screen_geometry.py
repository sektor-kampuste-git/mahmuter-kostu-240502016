"""Ekranın fiziksel boyutu ve kameranın ekrandaki yeri (geometrik bakış modeli için).

Geometrik model bakışı "gözden çıkıp ekrana çarpan bir ışın" olarak hesaplar. Bunun için
iki şey bilinmeli:
    px_per_cm   ekranda 1 cm kaç piksel (ekranın fiziksel genişliğinden)
    camera_px   kameranın ekran koordinatındaki yeri (dizüstünde ekranın üst ortası)

Fiziksel genişlik sırasıyla şuralardan alınır: .env'deki BAKISLA_SCREEN_WIDTH_CM,
Windows'un ekrandan okuduğu boyut (GetDeviceCaps), ikisi de yoksa 15,6" dizüstü (34,5 cm).
Kayıtlarla yapılan denemede bu değer %25 yanlış olsa bile sonuç belirgin değişmedi.
Bu modül Pygame kullanmaz.
"""

import sys
from dataclasses import dataclass
from typing import Optional, Tuple

DEFAULT_WIDTH_CM = 34.5      # 15,6" 16:10 / 16:9 dizüstü ekran genişliği
MIN_WIDTH_CM, MAX_WIDTH_CM = 15.0, 150.0


@dataclass(frozen=True)
class ScreenGeometry:
    """Ekranın piksel/cm oranı ve kameranın ekrandaki konumu (piksel)."""

    px_per_cm: float
    camera_px: Tuple[float, float]


def windows_screen_width_cm() -> Optional[float]:
    """Windows'un bildirdiği ana ekran genişliğini (cm) döndürür; okunamazsa None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        dc = user32.GetDC(0)
        try:
            width_mm = gdi32.GetDeviceCaps(dc, 4)  # HORZSIZE: ekranın genişliği (mm)
        finally:
            user32.ReleaseDC(0, dc)
    except (AttributeError, OSError):
        return None
    width_cm = width_mm / 10.0
    return width_cm if MIN_WIDTH_CM <= width_cm <= MAX_WIDTH_CM else None


def screen_geometry(window_size: Tuple[int, int], desktop_width_px: int,
                    width_cm_override: float = 0.0) -> ScreenGeometry:
    """Pencere boyutu ve masaüstü genişliğinden geometriyi kurar.

    width_cm_override 0 ise ekran genişliği Windows'tan okunur. Kamera ekranın üst ortasında
    varsayılır; pencere modunda bu yaklaşık bir değerdir.
    """
    width_cm = width_cm_override if MIN_WIDTH_CM <= width_cm_override <= MAX_WIDTH_CM else None
    width_cm = width_cm or windows_screen_width_cm() or DEFAULT_WIDTH_CM
    px_per_cm = max(desktop_width_px, window_size[0]) / width_cm
    return ScreenGeometry(px_per_cm=px_per_cm, camera_px=(window_size[0] / 2.0, 0.0))
