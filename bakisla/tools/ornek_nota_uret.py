"""data/notalar klasörüne örnek nota sayfaları (PNG) üretir.

Telif sorunu olmaması için hazır bir eser yerine Do majör gam, üçlü aralık
ve arpej alıştırmaları çizilir. Uygulamayı denemek ve tanıtım videosu için yeterlidir.

Çalıştırma (bakisla klasöründe):  python tools/ornek_nota_uret.py
"""

from pathlib import Path
from typing import List

import pygame

PAGE_W, PAGE_H = 1240, 1754          # A4, 150 dpi
LINE_GAP = 20                        # Porte çizgileri arası boşluk (px)
STAFF_LEFT, STAFF_RIGHT = 110, 1130
FIRST_STAFF_Y = 330                  # İlk portenin en alt çizgisi
STAFF_SPACING = 170                  # Porteler arası mesafe
STAFFS_PER_PAGE = 8
INK = (20, 20, 20)
PAPER = (255, 255, 253)

# Notanın porte üzerindeki yeri: 0 = alt çizgi (Mi), her adım yarım çizgi aralığı.
# -2 = Do (ek çizgi gerekir), 8 = üst çizgi (Fa)
PAGES = [
    ("Gam alıştırması", "scale"),
    ("Üçlü aralıklar", "thirds"),
    ("Arpejler", "arpeggio"),
]


def staff_notes(kind: str, staff_index: int) -> List[int]:
    """Bir porte için 16 notalık (4 ölçü x 4 dörtlük) dizi üretir."""
    if kind == "scale":
        base = -2 + staff_index % 4
        return [base + i for i in range(8)] + [base + 7 - i for i in range(8)]
    if kind == "thirds":
        base = -2 + staff_index % 3
        notes = []
        for i in range(8):
            notes += [base + i, base + i + 2] if i % 2 == 0 else [base + i + 2, base + i]
        return notes[:16]
    base = -2 + staff_index % 3
    notes = []
    for root_offset in (0, 3, 4, 0):  # I - IV - V - I
        root = base + root_offset
        notes += [root, root + 2, root + 4, root + 2]
    return notes


def draw_note(surface: pygame.Surface, x: int, bottom_y: int, position: int) -> None:
    """Tek bir dörtlük notayı (baş, sap, gerekirse ek çizgi) çizer."""
    y = bottom_y - position * LINE_GAP // 2
    head = pygame.Rect(0, 0, int(LINE_GAP * 1.35), LINE_GAP)
    head.center = (x, y)
    pygame.draw.ellipse(surface, INK, head)
    if position < 4:   # Alt yarıdaki notaların sapı yukarı
        pygame.draw.line(surface, INK, (head.right - 1, y), (head.right - 1, y - LINE_GAP * 3.5), 2)
    else:              # Üst yarıdakilerin sapı aşağı
        pygame.draw.line(surface, INK, (head.left, y), (head.left, y + LINE_GAP * 3.5), 2)
    for ledger in range(-2, position - 1, -2) if position <= -2 else ():
        ly = bottom_y - ledger * LINE_GAP // 2
        pygame.draw.line(surface, INK, (head.left - 8, ly), (head.right + 8, ly), 2)


def draw_staff(surface: pygame.Surface, bottom_y: int, notes: List[int], clef_font) -> None:
    """Beş çizgili porteyi, sol anahtarını, ölçü çizgilerini ve notaları çizer."""
    for line in range(5):
        y = bottom_y - line * LINE_GAP
        pygame.draw.line(surface, INK, (STAFF_LEFT, y), (STAFF_RIGHT, y), 2)
    pygame.draw.line(surface, INK, (STAFF_LEFT, bottom_y - 4 * LINE_GAP), (STAFF_LEFT, bottom_y), 2)
    pygame.draw.line(surface, INK, (STAFF_RIGHT, bottom_y - 4 * LINE_GAP), (STAFF_RIGHT, bottom_y), 3)

    notes_left = STAFF_LEFT + 90
    if clef_font is not None:
        clef = clef_font.render("\U0001D11E", True, INK)
        surface.blit(clef, clef.get_rect(midleft=(STAFF_LEFT + 6, bottom_y - 2 * LINE_GAP - 4)))

    measure_w = (STAFF_RIGHT - notes_left) / 4
    for measure in range(4):
        start = notes_left + measure * measure_w
        if measure > 0:
            pygame.draw.line(surface, INK, (int(start), bottom_y - 4 * LINE_GAP), (int(start), bottom_y), 2)
        for beat in range(4):
            x = int(start + measure_w * (beat + 0.5) / 4)
            draw_note(surface, x, bottom_y, notes[measure * 4 + beat])


def draw_page(number: int, total: int, subtitle: str, kind: str, fonts) -> pygame.Surface:
    """Başlıklı, numaralı tam bir nota sayfası çizer."""
    title_font, sub_font, number_font, clef_font = fonts
    page = pygame.Surface((PAGE_W, PAGE_H))
    page.fill(PAPER)
    title = title_font.render("Do Majör Etüt", True, INK)
    page.blit(title, title.get_rect(center=(PAGE_W // 2, 110)))
    sub = sub_font.render(f"{number}. {subtitle}", True, INK)
    page.blit(sub, sub.get_rect(center=(PAGE_W // 2, 175)))

    for i in range(STAFFS_PER_PAGE):
        draw_staff(page, FIRST_STAFF_Y + i * STAFF_SPACING + 4 * LINE_GAP, staff_notes(kind, i), clef_font)

    footer = number_font.render(f"{number} / {total}", True, INK)
    page.blit(footer, footer.get_rect(center=(PAGE_W // 2, PAGE_H - 70)))
    return page


def main() -> None:
    """Sayfaları üretip data/notalar klasörüne kaydeder."""
    pygame.font.init()
    title_font = pygame.font.SysFont("georgia,timesnewroman,serif", 56, bold=True)
    sub_font = pygame.font.SysFont("georgia,timesnewroman,serif", 34, italic=True)
    number_font = pygame.font.SysFont("georgia,timesnewroman,serif", 30)
    clef_font = pygame.font.SysFont("segoeuisymbol", 96)  # Sol anahtarı simgesi bu yazı tipinde var
    if clef_font.size("\U0001D11E")[0] < 10:
        clef_font = None

    out_dir = Path(__file__).resolve().parent.parent / "data" / "notalar"
    out_dir.mkdir(parents=True, exist_ok=True)
    fonts = (title_font, sub_font, number_font, clef_font)
    for number, (subtitle, kind) in enumerate(PAGES, start=1):
        page = draw_page(number, len(PAGES), subtitle, kind, fonts)
        path = out_dir / f"etut_sayfa_{number:02d}.png"
        pygame.image.save(page, str(path))
        print(f"Kaydedildi: {path}")


if __name__ == "__main__":
    main()
