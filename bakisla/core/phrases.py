"""Konuşma Panosu'nun konularını ve cümlelerini JSON dosyasından okur.

Beklenen biçim (data/cumleler.json):

    {
      "konular": [
        {
          "ad": "İhtiyaçlar",
          "cumleler": [
            {"kisa": "Su", "cumle": "Su içebilir miyim?"},
            "Biraz dinlenmek istiyorum."
          ]
        }
      ]
    }

"kisa" kutuda büyük yazılan addır; verilmezse cümlenin ilk iki kelimesi yazılır. Ekranda bir seferde en fazla
6 kutu gösterilir: webcam'in hassasiyeti daha küçük kutulara yetmez.

Kişisel cümleler (isimler, hastalıklar...) repoya gitmesin diye ayrı bir dosyaya yazılabilir:
data/cumlelerim.json varsa hazır dosyanın yerine o kullanılır (.gitignore'da).
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

MAX_BOXES = 6
DEFAULT_FILE = "cumleler.json"
PERSONAL_FILE = "cumlelerim.json"


@dataclass
class Phrase:
    """Bakınca söylenen tek bir cümle."""

    label: str  # kutudaki kısa ad
    text: str   # sesli söylenen cümle


@dataclass
class Topic:
    """Bir konu ve altındaki cümleler."""

    name: str
    phrases: List[Phrase]

    @property
    def preview(self) -> str:
        """Konu kutusunda gösterilen örnekler (ilk üç cümlenin kısa adı)."""
        return ", ".join(p.label for p in self.phrases[:3])


def _parse_phrase(raw) -> Optional[Phrase]:
    """Tek bir cümleyi okur; düz metin veya {"kisa", "cumle"} olabilir."""
    if isinstance(raw, str):
        raw = {"cumle": raw}
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("cumle") or "").strip()
    label = str(raw.get("kisa") or "").strip()
    if not label:
        words = text.split()
        label = " ".join(words[:2]).rstrip(".,!?") + ("…" if len(words) > 2 else "")
    return Phrase(label, text) if text else None


def _limit(items: list, what: str) -> list:
    """Ekrana sığmayan kutuları atar ve bunu bildirir."""
    if len(items) > MAX_BOXES:
        print(f"[pano] {what}: en fazla {MAX_BOXES} kutu gösterilebilir, {len(items) - MAX_BOXES} tanesi atlandı.")
    return items[:MAX_BOXES]


def _parse_topic(raw) -> Optional[Topic]:
    """Tek bir konuyu okur. Adı veya cümlesi olmayan konu atlanır."""
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("ad") or "").strip()
    items = raw.get("cumleler")
    phrases = [p for p in map(_parse_phrase, items if isinstance(items, list) else []) if p is not None]
    return Topic(name, _limit(phrases, name)) if name and phrases else None


def load_topics(folder: Path) -> Tuple[List[Topic], str]:
    """Konuları okur. (konu listesi, hata mesajı) döndürür; hata yoksa mesaj boştur.

    Kişisel dosya bozuksa hazır cümleler kullanılır ve hata mesajı yine de döner.
    """
    personal = Path(folder) / PERSONAL_FILE
    if not personal.is_file():
        return _load_file(Path(folder) / DEFAULT_FILE)
    topics, error = _load_file(personal)
    if topics:
        return topics, error
    return _load_file(Path(folder) / DEFAULT_FILE)[0], error


def _load_file(path: Path) -> Tuple[List[Topic], str]:
    """Tek bir cümle dosyasını okur."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return [], f"Cümle dosyası bulunamadı: {path.name}"
    except (OSError, ValueError) as exc:
        return [], f"{path.name} okunamadı: {exc}"
    raw_list = data.get("konular") if isinstance(data, dict) else None
    if not isinstance(raw_list, list):
        return [], f"{path.name} içinde 'konular' listesi yok."
    topics = [t for t in map(_parse_topic, raw_list) if t is not None]
    if not topics:
        return [], f"{path.name} içinde kullanılabilir konu yok."
    return _limit(topics, "Konular"), ""
