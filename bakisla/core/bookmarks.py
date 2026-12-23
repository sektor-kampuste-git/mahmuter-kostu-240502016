"""Okuma yer imleri: kullanıcının bir metinde en son okuduğu paragrafı hatırlar.

Yer imini kullanıcı koymaz; okuma takibi son bakılan paragrafı zaten bildiği için kendiliğinden
kaydedilir. Dosyada yalnızca başlık ve paragraf numarası durur (okuma_yerleri.json, .gitignore'da).
"""

import json
from pathlib import Path
from typing import Dict, Optional


class Bookmarks:
    """Metin başına son okunan paragrafı JSON dosyasında tutar."""

    def __init__(self, path: Path) -> None:
        """Dosya yoksa veya bozuksa boş başlar."""
        self._path = Path(path)
        self._places: Dict[str, int] = {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            self._places = {k: v for k, v in data.items() if isinstance(v, int) and v > 0}

    @staticmethod
    def _key(title: str, paragraph_count: int) -> str:
        """Paragraf sayısı da anahtara girer: metin değiştiyse eski yer imi kullanılmaz."""
        return f"{title} ({paragraph_count})"

    def get(self, title: str, paragraph_count: int) -> Optional[int]:
        """Kayıtlı paragraf numarası; yoksa veya geçersizse None."""
        place = self._places.get(self._key(title, paragraph_count))
        return place if place is not None and place < paragraph_count else None

    def set(self, title: str, paragraph_count: int, paragraph: Optional[int]) -> None:
        """Yeri kaydeder; None ya da ilk paragraf verilirse yer imini siler."""
        key = self._key(title, paragraph_count)
        if (paragraph or 0) == self._places.get(key, 0):
            return
        if paragraph:
            self._places[key] = paragraph
        else:
            self._places.pop(key, None)
        try:
            self._path.write_text(json.dumps(self._places, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            print(f"[okuma] Yer imi kaydedilemedi: {exc}")
