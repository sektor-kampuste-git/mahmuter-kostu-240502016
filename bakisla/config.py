"""Uygulama ayarları.

Ayarlar ortam değişkenlerinden okunur. Proje klasöründe bir `.env` dosyası
varsa önce o yüklenir. Değer yoksa veya hatalıysa varsayılan kullanılır.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent
ENV_PREFIX = "BAKISLA_"


def load_env_file(path: Path) -> None:
    """`.env` dosyasındaki ANAHTAR=DEĞER satırlarını ortam değişkenlerine ekler."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        # Sistemde zaten tanımlı olan değişken .env'den önceliklidir.
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _read_float(name: str, default: float, low: float, high: float) -> float:
    """Ortam değişkenini ondalık sayı olarak okur, aralık dışındaysa sınırlar."""
    raw = os.environ.get(ENV_PREFIX + name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        print(f"[ayar] {ENV_PREFIX}{name}='{raw}' geçersiz, varsayılan {default} kullanılıyor.")
        return default
    return max(low, min(high, value))


def _read_int(name: str, default: int, low: int, high: int) -> int:
    """Ortam değişkenini tam sayı olarak okur, aralık dışındaysa sınırlar."""
    return int(round(_read_float(name, default, low, high)))


def _read_bool(name: str, default: bool) -> bool:
    """Ortam değişkenini evet/hayır değeri olarak okur (1, true, evet...)."""
    raw = os.environ.get(ENV_PREFIX + name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "evet", "on")


def _read_choice(name: str, default: str, choices: tuple) -> str:
    """Ortam değişkenini verilen seçeneklerden biri olarak okur; değilse varsayılanı kullanır."""
    raw = (os.environ.get(ENV_PREFIX + name) or "").strip().lower()
    if raw and raw not in choices:
        print(f"[ayar] {ENV_PREFIX}{name}='{raw}' geçersiz, varsayılan {default} kullanılıyor.")
    return raw if raw in choices else default


@dataclass
class Settings:
    """Uygulamanın çalışırken kullandığı tüm ayarlar."""

    camera_index: int
    camera_width: int
    camera_height: int
    dwell_seconds: float
    menu_dwell_seconds: float
    sheet_dwell_seconds: float
    smoothing: float
    reading_wpm: float
    break_minutes: float
    fullscreen: bool
    screen_width_cm: float
    geometric_model: bool
    window_width: int
    window_height: int
    model_path: Path
    data_dir: Path
    sheet_dir: Path
    calibration_log_dir: Optional[Path]
    calibration_history: int
    docs_dir: Path
    llm_enabled: bool
    llm_url: str
    llm_model: str
    llm_think: str
    llm_provider: str
    llm_allow_remote: bool
    llm_daily_budget: float
    llm_api_key: str = field(repr=False)   # ekrana ya da kayda yazılmasın
    log_dir: Path

    MIN_DWELL = 0.5
    MAX_DWELL = 4.0

    def change_dwell(self, delta: float) -> None:
        """Bekleme (dwell) süresini verilen miktar kadar artırır/azaltır."""
        new_value = round(self.dwell_seconds + delta, 2)
        self.dwell_seconds = max(self.MIN_DWELL, min(self.MAX_DWELL, new_value))


def load_settings() -> Settings:
    """`.env` ve ortam değişkenlerinden ayarları okuyup Settings nesnesi döndürür."""
    load_env_file(BASE_DIR / ".env")
    model_default = BASE_DIR / "models" / "face_landmarker.task"
    return Settings(
        camera_index=_read_int("CAMERA_INDEX", 0, 0, 10),
        camera_width=_read_int("CAMERA_WIDTH", 640, 320, 1920),
        camera_height=_read_int("CAMERA_HEIGHT", 480, 240, 1080),
        dwell_seconds=_read_float("DWELL_SECONDS", 1.5, Settings.MIN_DWELL, Settings.MAX_DWELL),
        menu_dwell_seconds=_read_float("MENU_DWELL_SECONDS", 2.0, 1.0, 5.0),
        sheet_dwell_seconds=_read_float("SHEET_DWELL_SECONDS", 2.0, 1.0, 5.0),
        smoothing=_read_float("SMOOTHING", 0.25, 0.05, 1.0),
        reading_wpm=_read_float("READING_WPM", 180, 60, 600),
        break_minutes=_read_float("BREAK_MINUTES", 20.0, 1.0, 120.0),
        fullscreen=_read_bool("FULLSCREEN", True),
        screen_width_cm=_read_float("SCREEN_WIDTH_CM", 0.0, 0.0, 150.0),
        geometric_model=_read_bool("GEOMETRIC_MODEL", False),
        window_width=_read_int("WINDOW_WIDTH", 1280, 800, 3840),
        window_height=_read_int("WINDOW_HEIGHT", 720, 600, 2160),
        model_path=Path(os.environ.get(ENV_PREFIX + "MODEL_PATH") or model_default),
        data_dir=BASE_DIR / "data",
        sheet_dir=Path(os.environ.get(ENV_PREFIX + "SHEET_DIR") or BASE_DIR / "data" / "notalar"),
        calibration_log_dir=(BASE_DIR / "kalibrasyon_kayitlari"
                             if _read_bool("SAVE_CALIBRATION", True) else None),
        calibration_history=_read_int("CALIBRATION_HISTORY", 0, 0, 10),
        docs_dir=Path(os.environ.get(ENV_PREFIX + "DOCS_DIR") or BASE_DIR / "data" / "belgeler"),
        llm_enabled=_read_bool("LLM_ENABLED", True),
        llm_url=os.environ.get(ENV_PREFIX + "LLM_URL") or "http://127.0.0.1:11434",
        llm_model=os.environ.get(ENV_PREFIX + "LLM_MODEL") or "gpt-oss:20b",
        llm_think=_read_choice("LLM_THINK", "low", ("low", "medium", "high", "off")),
        llm_provider=_read_choice("LLM_PROVIDER", "ollama", ("ollama", "openai")),
        llm_allow_remote=_read_bool("LLM_ALLOW_REMOTE", False),
        llm_daily_budget=_read_float("LLM_DAILY_BUDGET_USD", 0.5, 0.0, 100.0),
        llm_api_key=os.environ.get(ENV_PREFIX + "LLM_API_KEY") or "",
        log_dir=BASE_DIR / "izler",
    )
