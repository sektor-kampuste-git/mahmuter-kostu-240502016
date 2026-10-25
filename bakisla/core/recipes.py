"""Tarif verisini JSON dosyasından okuyup doğrular.

Beklenen biçim (data/tarifler.json):

    {
      "tarifler": [
        {
          "ad": "Menemen",
          "porsiyon": "2 kişilik",
          "malzemeler": ["3 yumurta", "..."],
          "adimlar": [
            {"metin": "Biberleri doğrayın."},
            {"metin": "Domatesleri pişirin.", "sure_dakika": 5}
          ]
        }
      ]
    }

"sure_dakika" isteğe bağlıdır. Varsa o adımda zamanlayıcı butonu çıkar.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple


@dataclass
class RecipeStep:
    """Tarifin tek bir adımı."""

    text: str
    seconds: Optional[int] = None  # Zamanlayıcı süresi; yoksa None


@dataclass
class Recipe:
    """Bir tarifin adı, malzemeleri ve adımları."""

    name: str
    servings: str
    ingredients: List[str]
    steps: List[RecipeStep] = field(default_factory=list)

    @property
    def total_minutes(self) -> int:
        """Süresi belli adımların toplam süresi (dakika)."""
        return round(sum(step.seconds or 0 for step in self.steps) / 60)


def _parse_step(raw) -> Optional[RecipeStep]:
    """Tek bir adımı okur. Adım düz metin veya {"metin", "sure_dakika"} olabilir."""
    if isinstance(raw, str):
        return RecipeStep(raw.strip()) if raw.strip() else None
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("metin", "")).strip()
    if not text:
        return None
    minutes = raw.get("sure_dakika")
    seconds = None
    if isinstance(minutes, (int, float)) and not isinstance(minutes, bool) and minutes > 0:
        seconds = int(round(minutes * 60))
    return RecipeStep(text, seconds)


def _parse_recipe(raw) -> Optional[Recipe]:
    """Tek bir tarifi okur. Adı veya adımı olmayan tarif atlanır."""
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("ad", "")).strip()
    steps = [s for s in (_parse_step(r) for r in raw.get("adimlar") or []) if s is not None]
    if not name or not steps:
        return None
    ingredients = [str(i).strip() for i in raw.get("malzemeler") or [] if str(i).strip()]
    return Recipe(name=name, servings=str(raw.get("porsiyon", "")).strip(),
                  ingredients=ingredients, steps=steps)


def load_recipes(path: Path) -> Tuple[List[Recipe], str]:
    """Tarifleri okur. (tarif listesi, hata mesajı) döndürür; hata yoksa mesaj boştur."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [], f"Tarif dosyası bulunamadı: {path}"
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return [], f"Tarif dosyası okunamadı (JSON hatası): {exc}"

    raw_list = data.get("tarifler") if isinstance(data, dict) else None
    if not isinstance(raw_list, list):
        return [], "Tarif dosyasında 'tarifler' listesi yok."

    recipes = [r for r in (_parse_recipe(item) for item in raw_list) if r is not None]
    skipped = len(raw_list) - len(recipes)
    if skipped:
        print(f"[tarif] {skipped} tarif eksik bilgi (ad veya adım) nedeniyle atlandı.")
    if not recipes:
        return [], "Tarif dosyasında kullanılabilir tarif yok."
    return recipes, ""
