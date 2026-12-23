"""Kaydedilmiş kalibrasyonları ve doğrulama turlarını inceler.

Uygulama kalibrasyon_kayitlari/ klasörüne iki tür dosya yazar:
    kalibrasyon_<kimlik>.json      kalibrasyon sırasında toplanan örnekler
    dogrulama_<tur>_<tarih>.json   kalibrasyondan sonraki doğrulama turları (V tuşu)
Doğrulama kayıtları "kalibrasyon_kimligi" alanıyla kendi kalibrasyonlarına bağlıdır.

Rapor bölümleri:
    1. Kalibrasyon içi hata (tek tek dışarıda bırakma): ek bilgi; zamanla kaymayı göremez.
    2. Doğrulama turları: zamana ve duruşa göre hata, yatay/dikey ayrı.
    3. Hatanın bileşenleri: sabit kayma, ölçek hatası, kalan hata ve titreme.
    4. Kaymanın nedeni: hata ile baş duruşu, uzaklık, parlaklık değişimi arasındaki korelasyon.
    5. Model seçenekleri: aynı doğrulama turlarında önceki kalibrasyonları kullanma ve baş hareketi
       bölümünü kullanma seçeneklerinin önce/sonra karşılaştırması.

Çalıştırma (bakisla klasöründe):
    python tools/kalibrasyon_analiz.py
"""

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.calibration_store import load_recent, points_from_log  # noqa: E402
from core.gaze_mapper import CalibrationPoint, fit_calibration  # noqa: E402
from config import load_settings  # noqa: E402
from core.screen_geometry import screen_geometry  # noqa: E402
from core.validation import PROTOCOL  # noqa: E402

LOG_DIR = Path(__file__).resolve().parent.parent / "kalibrasyon_kayitlari"
ROUND_ORDER = [r.key for r in PROTOCOL]

# Model girdisi sırasıyla doğrulama satırındaki sütun adları (core/eye_tracker.EyeSample.model_input)
MODEL_INPUT_COLUMNS = ["iris_x", "iris_y", "yaw", "pitch", "tx", "ty", "goz_acikligi", "ust_kapak", "tz"]
# Kaymayı açıklayabilecek değişkenler: (rapor adı, doğrulama sütunu)
COVARIATES = [("zaman (dk)", "zaman_sn"), ("yaw", "yaw"), ("pitch", "pitch"), ("roll", "roll"),
              ("tx (cm)", "tx"), ("ty (cm)", "ty"), ("tz (cm)", "tz"),
              ("göz arası px", "goz_arasi_px"), ("parlaklık", "parlaklik")]


# ---------------------------------------------------------------------- okuma

def load_logs(folder: Path):
    """Kalibrasyon ve doğrulama kayıtlarını okuyup kimliğe göre eşleştirir."""
    calibrations: Dict[str, dict] = {}
    for path in sorted(folder.glob("kalibrasyon_*.json")):
        log = json.loads(path.read_text(encoding="utf-8"))
        # Eski kayıtlarda "kimlik" yok; dosya adındaki tarih kimlik yerine kullanılır.
        log["_kimlik"] = log.get("kimlik") or path.stem.replace("kalibrasyon_", "")
        log["_dosya"] = path.name
        calibrations[log["_kimlik"]] = log
    validations: Dict[str, List[dict]] = defaultdict(list)
    for path in sorted(folder.glob("dogrulama_*.json")):
        log = json.loads(path.read_text(encoding="utf-8"))
        log["_dosya"] = path.name
        validations[log.get("kalibrasyon_kimligi")].append(log)
    return calibrations, validations


def log_geometry(log: dict):
    """Işın modeli açıksa (BAKISLA_GEOMETRIC_MODEL=1) kaydın ekran boyutuyla geometri; kapalıysa None.

    Uygulamayla aynı modeli kurmak için .env'deki ayara uyulur. Ekran genişliği bu bilgisayardan okunur.
    """
    settings = load_settings()
    if not settings.geometric_model:
        return None
    size = tuple(int(v) for v in log["ekran"])
    return screen_geometry(size, size[0], settings.screen_width_cm)


def calibration_points(log: dict) -> List[CalibrationPoint]:
    """Kalibrasyon kaydındaki noktaları model eğitimi için hazırlar (baş bölümü işaretiyle)."""
    return points_from_log(log)


def fit_variant(calibration: dict, folder: Path, history_count: int, use_head_phase: bool):
    """Bir kalibrasyonu belirli seçeneklerle yeniden kurar.

    history_count: eğitime katılacak önceki kalibrasyon sayısı (o kalibrasyondan önceki kayıtlar).
    use_head_phase: False ise baş hareketi bölümü yok sayılır.
    """
    points = calibration_points(calibration)
    if not use_head_phase:
        points = [p for p in points if not p.head_motion]
    history = load_recent(folder, tuple(calibration["ekran"]), history_count,
                          before_id=calibration["_kimlik"])
    if not use_head_phase:
        history = [[p for p in session if not p.head_motion] for session in history]
    return fit_calibration(points, history, log_geometry(calibration))


def calibration_reference(log: dict) -> Dict[str, float]:
    """Kalibrasyon sırasındaki ortalama baş duruşu, uzaklık ve parlaklık (karşılaştırma için)."""
    model_rows = np.vstack([np.array(p["ornekler"], dtype=float) for p in log["noktalar"]])
    reference = {name: float(np.mean(model_rows[:, i])) for i, name in enumerate(MODEL_INPUT_COLUMNS)
                 if i < model_rows.shape[1]}
    extra_columns = log.get("ek_sutunlar")
    if extra_columns:
        extra = np.array([row for p in log["noktalar"] for row in p.get("ek_ornekler", [])], dtype=float)
        for i, name in enumerate(extra_columns):
            if len(extra) and name != "zaman_sn":
                reference[name] = float(np.nanmean(extra[:, i]))
    reference["zaman_sn"] = 0.0
    return reference


def target_table(validation: dict) -> List[dict]:
    """Bir doğrulama turundaki her hedef için medyan değerleri çıkarır."""
    columns = validation["sutunlar"]
    index = {name: i for i, name in enumerate(columns)}
    targets = []
    for item in validation["hedefler"]:
        rows = np.array([[np.nan if v is None else v for v in row] for row in item["ornekler"]], dtype=float)
        if len(rows) == 0:
            continue
        medians = {name: float(np.nanmedian(rows[:, i])) for name, i in index.items()}
        medians["std_x"] = float(np.nanstd(rows[:, index["tahmin_x"]]))
        medians["std_y"] = float(np.nanstd(rows[:, index["tahmin_y"]]))
        medians["tur"] = validation["tur"]
        medians["bolum"] = item.get("bolum", 0)
        medians["_satirlar"] = rows
        medians["_index"] = index
        targets.append(medians)
    return targets


# ---------------------------------------------------------------------- hesaplar

def error_summary(dx: np.ndarray, dy: np.ndarray) -> dict:
    """Ortalama/medyan uzaklık hatası ile ortalama yatay ve dikey mutlak hata."""
    distance = np.hypot(dx, dy)
    return {"ort": distance.mean(), "med": np.median(distance),
            "yatay": np.abs(dx).mean(), "dikey": np.abs(dy).mean()}


def components(targets: List[dict]) -> dict:
    """Hatayı bileşenlerine ayırır.

    - Sabit kayma (bias): bütün hedeflerdeki ortalama (tahmin - hedef). Hepsi aynı yöne kaymışsa büyüktür.
    - Ölçek: her eksende tahmin = a + kazanç * hedef doğrusu. Kazanç < 1 ise tahminler ortaya sıkışmış,
      > 1 ise kenarlara doğru açılmış demektir.
    - Kalan hata: kayma ve ölçek düzeltildikten sonra hedefler arasında kalan sapma (RMS).
    - Titreme: aynı hedefe bakarken tek tek kare tahminlerinin standart sapması.
    """
    tx = np.array([t["hedef_x"] for t in targets])
    ty = np.array([t["hedef_y"] for t in targets])
    px = np.array([t["tahmin_x"] for t in targets])
    py = np.array([t["tahmin_y"] for t in targets])
    result = {"kayma_x": float(np.mean(px - tx)), "kayma_y": float(np.mean(py - ty))}
    for axis, target, pred in (("x", tx, px), ("y", ty, py)):
        if np.ptp(target) > 1e-6 and len(target) >= 3:
            gain, offset = np.polyfit(target, pred, 1)
            residual = pred - (offset + gain * target)
            result[f"kazanc_{axis}"] = float(gain)
            result[f"kalan_{axis}"] = float(np.sqrt(np.mean(residual ** 2)))
        else:
            result[f"kazanc_{axis}"] = float("nan")
            result[f"kalan_{axis}"] = float("nan")
    result["titreme_x"] = float(np.mean([t["std_x"] for t in targets]))
    result["titreme_y"] = float(np.mean([t["std_y"] for t in targets]))
    total_sq = np.mean((px - tx) ** 2 + (py - ty) ** 2)
    bias_sq = result["kayma_x"] ** 2 + result["kayma_y"] ** 2
    result["kayma_payi"] = float(bias_sq / total_sq) if total_sq > 0 else float("nan")
    return result


def correlation(a: np.ndarray, b: np.ndarray) -> float:
    """Pearson korelasyonu (değişken sabitse NaN)."""
    mask = ~(np.isnan(a) | np.isnan(b))
    if mask.sum() < 4 or np.std(a[mask]) < 1e-12 or np.std(b[mask]) < 1e-12:
        return float("nan")
    return float(np.corrcoef(a[mask], b[mask])[0, 1])


def refit_predictions(calibration: dict, targets: List[dict], folder: Path,
                      history_count: Optional[int] = None, use_head_phase: bool = True) -> Optional[np.ndarray]:
    """Kalibrasyon kaydından modeli yeniden kurar, doğrulama hedeflerini tahmin eder (medyan).

    Varsayılan seçeneklerle kaydedilen tahminle aynı sonucu vermesi beklenir (kontrol);
    seçenekler değiştirilerek aynı doğrulama verisinde önce/sonra karşılaştırma yapılır.
    """
    if history_count is None:
        history_count = calibration.get("gecmis_kalibrasyon_sayisi", 0)
    result = fit_variant(calibration, folder, history_count, use_head_phase)
    if result is None:
        return None
    predictions = []
    for t in targets:
        rows, index = t["_satirlar"], t["_index"]
        features = rows[:, [index[c] for c in MODEL_INPUT_COLUMNS]]
        features = features[~np.isnan(features).any(axis=1)]
        predictions.append(np.median(result.mapper.predict_many(features), axis=0))
    return np.array(predictions)


# ---------------------------------------------------------------------- rapor

def fmt(value: float, digits: int = 0) -> str:
    """Sayıyı tablo için yazıya çevirir (NaN -> '-')."""
    return "-" if value is None or np.isnan(value) else f"{value:.{digits}f}"


def report_loo(calibrations: Dict[str, dict]) -> None:
    """Bölüm 1: kalibrasyon içi hata (ek bilgi)."""
    print("=" * 100)
    print("1. KALİBRASYON İÇİ HATA (tek tek dışarıda bırakma) - ek bilgi, zamanla kaymayı göremez")
    print("=" * 100)
    for cal_id, log in calibrations.items():
        result = fit_calibration(calibration_points(log), geometry=log_geometry(log))
        if result is None:
            print(f"  {cal_id}: yeterli veri yok")
            continue
        errors = "  ".join(f"{name}: {err:.0f} px" for name, err in result.model_errors.items())
        print(f"  {cal_id}  seçilen: {result.mapper.name:45s} {errors}")


def report_validation(cal_id: str, calibration: dict, validations: List[dict], folder: Path) -> List[dict]:
    """Bölüm 2-3: bir kalibrasyonun doğrulama turları. Korelasyon için hedef listesini döndürür."""
    validations = sorted(validations, key=lambda v: ROUND_ORDER.index(v["tur"])
                         if v["tur"] in ROUND_ORDER else 99)
    print(f"\nKalibrasyon {cal_id}  (ekran {calibration['ekran'][0]}x{calibration['ekran'][1]}, "
          f"model: {validations[0].get('model')})")

    all_targets: List[dict] = []
    print("  tur          dakika  hedef   ortalama  medyan   yatay  dikey   t0'a göre   yeniden_hesap")
    base = None
    for validation in validations:
        targets = target_table(validation)
        if not targets:
            continue
        all_targets.extend(targets)
        dx = np.array([t["tahmin_x"] - t["hedef_x"] for t in targets])
        dy = np.array([t["tahmin_y"] - t["hedef_y"] for t in targets])
        summary = error_summary(dx, dy)
        if validation["tur"] == "t0":
            base = summary["ort"]
        change = f"{100 * (summary['ort'] / base - 1):+.0f}%" if base else "-"
        refit = refit_predictions(calibration, targets, folder)
        refit_error = "-" if refit is None else fmt(np.mean(np.hypot(
            refit[:, 0] - [t["hedef_x"] for t in targets], refit[:, 1] - [t["hedef_y"] for t in targets])))
        minutes = np.median([t["zaman_sn"] for t in targets]) / 60
        print(f"  {validation['tur']:11s} {minutes:6.1f}  {len(targets):5d}   {summary['ort']:8.0f}  "
              f"{summary['med']:6.0f}  {summary['yatay']:6.0f} {summary['dikey']:6.0f}   {change:>9s}   "
              f"{refit_error:>8s}")

    print("\n  Hatanın bileşenleri (px; kazanç 1.00 = ölçek hatası yok, <1 = tahminler ortaya sıkışmış)")
    print("  tur          kayma_x  kayma_y  kayma_payı  kazanç_x  kazanç_y  kalan_x  kalan_y  titreme_x  titreme_y")
    for validation in validations:
        targets = [t for t in all_targets if t["tur"] == validation["tur"]]
        if len(targets) < 3:
            continue
        c = components(targets)
        print(f"  {validation['tur']:11s} {c['kayma_x']:+8.0f} {c['kayma_y']:+8.0f}  {100 * c['kayma_payi']:8.0f}%"
              f"  {fmt(c['kazanc_x'], 2):>8s}  {fmt(c['kazanc_y'], 2):>8s}  {fmt(c['kalan_x']):>7s}"
              f"  {fmt(c['kalan_y']):>7s}  {c['titreme_x']:9.0f}  {c['titreme_y']:9.0f}")

    reference = calibration_reference(calibration)
    for t in all_targets:
        t["_delta"] = {name: t[column] - reference[column] if column in reference else np.nan
                       for name, column in COVARIATES}
        if "zaman_sn" in t:
            t["_delta"]["zaman (dk)"] = t["zaman_sn"] / 60
    return all_targets


def report_correlations(title: str, targets: List[dict]) -> None:
    """Bölüm 4: hata ile değişkenlerin kalibrasyon anına göre sapması arasındaki korelasyon."""
    if len(targets) < 6:
        print(f"\n  {title}: korelasyon için yeterli hedef yok ({len(targets)})")
        return
    dx = np.array([t["tahmin_x"] - t["hedef_x"] for t in targets])
    dy = np.array([t["tahmin_y"] - t["hedef_y"] for t in targets])
    distance = np.hypot(dx, dy)
    print(f"\n  {title} ({len(targets)} hedef): hata ile kalibrasyon anına göre değişim arasındaki korelasyon")
    print("  değişken          değişim aralığı        r(yatay hata)  r(dikey hata)  r(toplam hata)   en büyük r²")
    rows = []
    for name, _ in COVARIATES:
        delta = np.array([t["_delta"].get(name, np.nan) for t in targets], dtype=float)
        if np.all(np.isnan(delta)):
            continue
        r = [correlation(delta, dx), correlation(delta, dy), correlation(delta, distance)]
        best = np.nanmax(np.square(r)) if not np.all(np.isnan(r)) else np.nan
        span = f"{np.nanmin(delta):+.3g} .. {np.nanmax(delta):+.3g}"
        rows.append((best, name, span, r))
    for best, name, span, r in sorted(rows, key=lambda x: -np.nan_to_num(x[0], nan=-1)):
        print(f"  {name:16s}  {span:22s}  {fmt(r[0], 2):>13s}  {fmt(r[1], 2):>13s}  {fmt(r[2], 2):>14s}"
              f"   {fmt(best, 2):>10s}")


def report_variants(per_calibration: Dict[str, List[dict]], calibrations: Dict[str, dict], folder: Path) -> None:
    """Bölüm 5: model seçeneklerini aynı doğrulama turlarında karşılaştırır (tur tur, ortalama hata px)."""
    variants = [("sadece kendi kalibrasyonu, baş bölümü yok", 0, False),
                ("sadece kendi kalibrasyonu + baş bölümü", 0, True),
                ("kendi + önceki 3, baş bölümü yok", 3, False),
                ("kendi + önceki 3 + baş bölümü", 3, True)]
    print()
    print("=" * 100)
    print("5. MODEL SEÇENEKLERİ: aynı doğrulama turlarında ortalama hata (px). Karar bu tabloya göre verilir.")
    print("=" * 100)
    for cal_id, targets in per_calibration.items():
        calibration = calibrations[cal_id]
        rounds = sorted({t["tur"] for t in targets}, key=lambda k: ROUND_ORDER.index(k) if k in ROUND_ORDER else 99)
        print()
        print(f"  Kalibrasyon {cal_id}")
        print("  " + "seçenek".ljust(46) + "".join(f"{r:>9s}" for r in rounds) + "   ortalama  medyan")
        for name, history_count, use_head in variants:
            errors = []
            for r in rounds:
                round_targets = [t for t in targets if t["tur"] == r]
                pred = refit_predictions(calibration, round_targets, folder, history_count, use_head)
                if pred is None:
                    errors.append(np.nan)
                    continue
                truth = np.array([[t["hedef_x"], t["hedef_y"]] for t in round_targets])
                errors.append(float(np.mean(np.hypot(*(pred - truth).T))))
            print("  " + name.ljust(46) + "".join(f"{fmt(e):>9s}" for e in errors)
                  + f"   {fmt(np.nanmean(errors)):>8s}  {fmt(np.nanmedian(errors)):>6s}")


def main() -> None:
    """Klasördeki bütün kayıtları okuyup raporu yazdırır."""
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else LOG_DIR
    calibrations, validations = load_logs(folder)
    if not calibrations:
        print(f"Kayıt bulunamadı: {folder}")
        return
    report_loo(calibrations)

    linked = [cid for cid in calibrations if validations.get(cid)]
    print("\n" + "=" * 100)
    print("2-3. DOĞRULAMA TURLARI: zamana/duruşa göre hata ve hatanın bileşenleri")
    print("=" * 100)
    if not linked:
        print("  Doğrulama kaydı yok. Uygulamada kalibrasyondan sonra V tuşuyla doğruluk testini yapın.")
        return
    pooled: List[dict] = []
    per_calibration = {}
    for cal_id in linked:
        per_calibration[cal_id] = report_validation(cal_id, calibrations[cal_id], validations[cal_id], folder)
        pooled.extend(per_calibration[cal_id])

    print("\n" + "=" * 100)
    print("4. KAYMANIN NEDENİ: hangi değişim hatayla birlikte artıyor?")
    print("=" * 100)
    for cal_id, targets in per_calibration.items():
        report_correlations(f"Kalibrasyon {cal_id}", targets)
    if len(per_calibration) > 1:
        report_correlations("Bütün kalibrasyonlar birlikte", pooled)
    report_variants(per_calibration, calibrations, folder)


if __name__ == "__main__":
    main()
