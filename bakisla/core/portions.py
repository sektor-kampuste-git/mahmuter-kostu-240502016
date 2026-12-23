"""Porsiyon hesabı: malzeme satırının başındaki miktarı istenen katla çarpar.

"2 yemek kaşığı tereyağı" x 1.5 -> "3 yemek kaşığı tereyağı"
"1/2 çay bardağı süt"     x 3   -> "1½ çay bardağı süt"
"2-3 diş sarımsak"        x 2   -> "4-6 diş sarımsak"
"Tuz, karabiber"          x 2   -> değişmez (miktar yok, damak tadına göre)
"""

import re

SCALES = (1.0, 1.5, 2.0, 0.5)   # porsiyon butonuna her bakışta sıradaki
FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3}
# Miktar: "1 1/2", "1/2", "1½", "½", "2,5", "2"
_NUMBER = r"(?:\d+\s+\d+/\d+|\d+/\d+|\d*[½¼¾⅓⅔]|\d+(?:[.,]\d+)?)"
_AMOUNT = re.compile(rf"^\s*({_NUMBER})(?:\s*-\s*({_NUMBER}))?(?=\s)")
_HALF = re.compile(r"^\s*yarım(?=\s)", re.IGNORECASE)


def _parse(text: str) -> float:
    """Miktar yazısını sayıya çevirir ("1 1/2" -> 1.5, "1½" -> 1.5, "2,5" -> 2.5)."""
    if text[-1] in FRACTIONS:
        return (float(text[:-1]) if text[:-1] else 0.0) + FRACTIONS[text[-1]]
    if "/" in text:
        *whole, fraction = text.split()
        top, bottom = fraction.split("/")
        return (float(whole[0]) if whole else 0.0) + float(top) / max(1.0, float(bottom))
    return float(text.replace(",", "."))


def format_amount(value: float) -> str:
    """Sayıyı mutfakta okunacak biçimde yazar: 1.5 -> "1½", 3.0 -> "3", 0.4 -> "0,4"."""
    whole = int(value + 0.02)
    rest = value - whole
    if abs(rest) <= 0.02:
        return str(whole)
    for symbol, fraction in FRACTIONS.items():
        if abs(rest - fraction) <= 0.02:
            return f"{whole or ''}{symbol}"
    return f"{value:.1f}".replace(".", ",")


def scale_amount(text: str, factor: float) -> str:
    """Satırın başındaki miktarı `factor` ile çarpar; miktar yoksa satırı olduğu gibi döndürür."""
    if factor == 1.0:
        return text
    half = _HALF.match(text)
    if half:
        return format_amount(0.5 * factor) + text[half.end():]
    match = _AMOUNT.match(text)
    if match is None:
        return text
    amounts = [format_amount(_parse(part) * factor) for part in match.groups() if part]
    return "-".join(amounts) + text[match.end():]
