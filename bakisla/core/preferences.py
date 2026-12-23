"""Kullanıcı tercihleri: Ayarlar ekranından değiştirilen ve bir sonraki açılışta hatırlanan seçimler.

.env dosyası kurulum ayarları içindir (kamera numarası, model adı gibi). Kullanıcının uygulama
içinden bakarak değiştirdiği tercihler ise ayrı bir JSON dosyasında tutulur
(kullanici_ayarlari.json, .gitignore'da). Dosya yoksa veya bozuksa varsayılanlar kullanılır;
bilinmeyen ya da hatalı değerler yok sayılır, program çökmez.
"""

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

# Her tercihin alabileceği değerler (Ayarlar ekranında sırayla dolaşılır).
CHOICES = {
    "dwell_seconds": [1.0, 1.25, 1.5, 2.0, 2.5, 3.0],
    "show_cursor": [True, False],
    "cursor_size": ["küçük", "orta", "büyük"],
    "tracking": ["sakin", "dengeli", "hızlı"],
    "theme": ["açık", "koyu"],
    "sound": [True, False],
    "pose_warning": [True, False],
    "learn_from_selection": [True, False],
    "auto_fix": [True, False],
    "eye_gestures": ["kapalı", "duraklat", "seç ve duraklat"],
    "speech": [True, False],
    "break_reminder": [True, False],
    "sheet_flow": [True, False],
    "reading_focus": [True, False],
}
# Takip seçeneğinin yumuşatma katsayısı: küçük değer = daha sakin ama daha geç imleç.
TRACKING_ALPHA = {"sakin": 0.15, "dengeli": 0.25, "hızlı": 0.4}
CURSOR_SCALE = {"küçük": 0.7, "orta": 1.0, "büyük": 1.4}


@dataclass
class Preferences:
    """Kullanıcının uygulama içinden seçtiği tercihler."""

    dwell_seconds: float = 1.5
    show_cursor: bool = True
    cursor_size: str = "orta"
    tracking: str = "dengeli"
    theme: str = "açık"
    sound: bool = True
    pose_warning: bool = True
    learn_from_selection: bool = True
    auto_fix: bool = True  # başını çevirip dönünce otomatik hızlı düzelt
    eye_gestures: str = "duraklat"  # gözleri kapatarak seçme / duraklatma
    speech: bool = True             # Tarif Asistanı adımları sesli okur
    break_reminder: bool = True     # uzun süre ekrana bakınca göz molası önerir
    sheet_flow: bool = False        # Nota Çevirici: yarım yarım kendiliğinden yenilenen sayfa
    reading_focus: bool = False     # Okuma Asistanı: okunmayan paragraflar soluklaşır

    def cycle(self, name: str) -> None:
        """Bir tercihi seçenekler listesindeki bir sonraki değere geçirir (sondaysa başa döner)."""
        options = CHOICES[name]
        current = getattr(self, name)
        index = options.index(current) if current in options else -1
        setattr(self, name, options[(index + 1) % len(options)])


def load_preferences(path: Path, default_dwell: Optional[float] = None) -> Preferences:
    """Tercihleri dosyadan okur; dosya yoksa varsayılanlarla (ve .env'deki seçim süresiyle) başlar."""
    prefs = Preferences()
    if default_dwell is not None:
        prefs.dwell_seconds = default_dwell
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return prefs
    for field in fields(Preferences):
        value = data.get(field.name) if isinstance(data, dict) else None
        if field.name == "dwell_seconds" and isinstance(value, (int, float)) and 0.5 <= value <= 4.0:
            prefs.dwell_seconds = float(value)
        elif value in CHOICES.get(field.name, []):
            setattr(prefs, field.name, value)
    return prefs


def save_preferences(path: Path, prefs: Preferences) -> None:
    """Tercihleri dosyaya yazar; yazılamazsa (salt okunur klasör vb.) sessizce devam eder."""
    try:
        Path(path).write_text(json.dumps(asdict(prefs), ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        print(f"[ayar] Tercihler kaydedilemedi: {exc}")
