"""Ders metinlerini JSON dosyasından okuyup doğrular.

Beklenen biçim (data/dersler.json):

    {
      "dersler": [
        {
          "baslik": "Fotosentez",
          "aciklama": "Biyoloji · 9. sınıf",
          "paragraflar": [
            {"metin": "Asıl paragraf...", "basit": "Daha basit anlatımı..."}
          ]
        }
      ]
    }

"basit" isteğe bağlıdır. Yoksa o paragraf için yardım butonu çıkmaz,
ama okuma süresi yine ölçülür.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple


@dataclass
class Paragraph:
    """Bir paragrafın asıl metni ve önceden yazılmış basit anlatımı."""

    text: str
    simple: str = ""

    @property
    def word_count(self) -> int:
        """Paragraftaki kelime sayısı (beklenen okuma süresi için)."""
        return len(self.text.split())


@dataclass
class Lesson:
    """Başlık, kısa açıklama ve paragraflardan oluşan ders metni."""

    title: str
    subtitle: str
    paragraphs: List[Paragraph] = field(default_factory=list)


def _parse_paragraph(raw) -> Optional[Paragraph]:
    """Tek paragrafı okur. Düz metin veya {"metin", "basit"} olabilir."""
    if isinstance(raw, str):
        return Paragraph(raw.strip()) if raw.strip() else None
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("metin", "")).strip()
    if not text:
        return None
    return Paragraph(text, str(raw.get("basit", "")).strip())


def _parse_lesson(raw) -> Optional[Lesson]:
    """Tek bir dersi okur. Başlığı veya paragrafı olmayan ders atlanır."""
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("baslik", "")).strip()
    paragraphs = [p for p in (_parse_paragraph(r) for r in raw.get("paragraflar") or []) if p]
    if not title or not paragraphs:
        return None
    return Lesson(title, str(raw.get("aciklama", "")).strip(), paragraphs)


def load_lessons(path: Path) -> Tuple[List[Lesson], str]:
    """Dersleri okur. (ders listesi, hata mesajı) döndürür; hata yoksa mesaj boştur."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [], f"Ders dosyası bulunamadı: {path}"
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return [], f"Ders dosyası okunamadı (JSON hatası): {exc}"

    raw_list = data.get("dersler") if isinstance(data, dict) else None
    if not isinstance(raw_list, list):
        return [], "Ders dosyasında 'dersler' listesi yok."
    lessons = [lesson for lesson in (_parse_lesson(item) for item in raw_list) if lesson]
    if not lessons:
        return [], "Ders dosyasında kullanılabilir ders yok."
    return lessons, ""
