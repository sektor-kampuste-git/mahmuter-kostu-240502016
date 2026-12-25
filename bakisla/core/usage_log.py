"""Model çağrılarının kaydı: token, süre, maliyet ve sonuç.

Her çağrı `izler/YYYY-AA-GG.jsonl` dosyasına bir satır yazılır. Belge metni ve açıklama yazılmaz,
yalnızca ne olduğu ve kaça mal olduğu yazılır. Klasör repoya gitmez.
"""

import json
from datetime import datetime
from pathlib import Path


class UsageLog:
    """Günlük kayıt dosyası ve maliyet hesabı."""

    def __init__(self, folder: Path, price_file: Path) -> None:
        """folder: kayıt klasörü; price_file: 1 milyon token başına USD fiyatları."""
        self.folder = folder
        try:
            self.prices = json.loads(price_file.read_text(encoding="utf-8"))["modeller"]
        except (OSError, ValueError, KeyError):
            self.prices = {}

    def cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        """Çağrının USD maliyeti. Listede olmayan model (ör. bu bilgisayardaki) 0 sayılır."""
        price = self.prices.get(model, {})
        return (input_tokens * price.get("girdi", 0.0) + output_tokens * price.get("cikti", 0.0)) / 1_000_000

    def _today(self) -> Path:
        return self.folder / f"{datetime.now():%Y-%m-%d}.jsonl"

    def write(self, **fields) -> None:
        """Bir satır ekler. Diske yazılamazsa uygulama durmaz."""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self._today(), "a", encoding="utf-8") as file:
                file.write(json.dumps({"zaman": f"{datetime.now():%H:%M:%S}", **fields}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def spent_today(self) -> float:
        """Bugün harcanan toplam USD (günlük bütçe freni için)."""
        try:
            lines = self._today().read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0.0
        return sum(json.loads(line).get("usd", 0.0) for line in lines if line.strip())
