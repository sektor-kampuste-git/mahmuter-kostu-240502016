"""Kaydedilmiş kalibrasyonları inceler: her model için kontrol noktalarındaki hatayı yazdırır.

Uygulama her kalibrasyonda kalibrasyon_kayitlari/ klasörüne bir JSON dosyası yazar
(BAKISLA_SAVE_CALIBRATION=1 iken). Bu araç o dosyaları okuyup modelleri tekrar karşılaştırır.
Kalibrasyon kodunda bir değişiklik yapınca, eski kayıtlarla yeni kodun daha iyi olup
olmadığını kişinin tekrar kalibrasyon yapmasına gerek kalmadan ölçmeye yarar.

Çalıştırma (bakisla klasöründe):
    python tools/kalibrasyon_analiz.py              -> tüm kayıtlar
    python tools/kalibrasyon_analiz.py dosya.json   -> tek kayıt
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.gaze_mapper import CalibrationPoint, fit_calibration  # noqa: E402

LOG_DIR = Path(__file__).resolve().parent.parent / "kalibrasyon_kayitlari"


def analyse(path: Path) -> None:
    """Tek bir kaydı okuyup model hatalarını ve nokta başına sapmayı yazdırır."""
    log = json.loads(path.read_text(encoding="utf-8"))
    points = [CalibrationPoint(tuple(p["hedef"]), np.array(p["ornekler"]), p["kontrol"])
              for p in log["noktalar"]]
    width = log["ekran"][0]
    print(f"\n{path.name}  (ekran {log['ekran'][0]}x{log['ekran'][1]}, kayıttaki hata: {log.get('hata_px')})")
    print("  örnek sayıları:", [len(p.samples) for p in points])

    result = fit_calibration(points)
    if result is None:
        print("  Yeterli veri yok.")
        return
    for name, error in result.model_errors.items():
        mark = "  <- seçildi" if name == result.mapper.name else ""
        print(f"  {name:46s} {error:6.0f} px  (ekran genişliğinin %{100 * error / width:.1f}'i){mark}")
    for target, predicted in result.checks:
        dx, dy = predicted[0] - target[0], predicted[1] - target[1]
        print(f"  kontrol ({target[0]:5.0f},{target[1]:5.0f}): sapma x {dx:+5.0f}  y {dy:+5.0f}")


def main() -> None:
    """Komut satırında verilen veya klasördeki tüm kayıtları inceler."""
    paths = [Path(a) for a in sys.argv[1:]] or sorted(LOG_DIR.glob("kalibrasyon_*.json"))
    if not paths:
        print(f"Kayıt bulunamadı: {LOG_DIR}")
        return
    for path in paths:
        analyse(path)


if __name__ == "__main__":
    main()
