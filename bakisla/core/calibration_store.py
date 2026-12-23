"""Kaydedilmiş kalibrasyonları okur (önceki kalibrasyonları modele katmak ve analiz için).

Kalibrasyon kayıtları kalibrasyon_kayitlari/kalibrasyon_<kimlik>.json dosyalarıdır.
Kimlik, kalibrasyonun bittiği tarih ve saattir; dosya adına göre sıralamak zamana göre sıralamaktır.
"""

import json
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from core.gaze_mapper import CalibrationPoint

MIN_LOG_COLUMNS = 8  # göz kapağı sütunları olmayan çok eski kayıtlar atlanır


def points_from_log(log: dict) -> List[CalibrationPoint]:
    """Bir kalibrasyon kaydındaki noktaları CalibrationPoint listesine çevirir.

    Uzaklık sütunu model girdisine sonradan eklendi. 8 sütunlu kayıtlarda uzaklık "ek_ornekler"
    içinde (tz) varsa oradan alınır; böylece eski kayıtlar da ışın modeliyle denenebilir.
    """
    extra_columns = log.get("ek_sutunlar") or []
    depth_index = extra_columns.index("tz") if "tz" in extra_columns else None
    points = []
    for p in log["noktalar"]:
        if not p["ornekler"]:
            continue
        samples = np.array(p["ornekler"], dtype=np.float64)
        extra = p.get("ek_ornekler") or []
        if samples.shape[1] == 8 and depth_index is not None and len(extra) == len(samples):
            depth = np.array([row[depth_index] if row[depth_index] is not None else 0.0 for row in extra])
            samples = np.column_stack([samples, depth])
        points.append(CalibrationPoint(tuple(p["hedef"]), samples,
                                       p.get("kontrol", False), p.get("bas_hareketi", False)))
    return points


def load_recent(folder: Optional[Path], screen_size: Tuple[int, int], limit: int,
                before_id: Optional[str] = None) -> List[List[CalibrationPoint]]:
    """Aynı ekran boyutundaki son `limit` kalibrasyonu (eskiden yeniye) döndürür.

    before_id verilirse yalnızca o kimlikten önceki kayıtlar alınır (analizde "o anki geçmiş").
    Eski biçimdeki (göz kapağı verisi olmayan, 8'den az sütunlu) kayıtlar atlanır.
    Uzaklık sütunu olmayan (8 sütunlu) kayıtlar okunur; eksik sütun 0 sayılır.
    Okunamayan dosya programı durdurmaz, sadece atlanır.
    """
    if folder is None or limit <= 0 or not folder.is_dir():
        return []
    sessions = []
    for path in sorted(folder.glob("kalibrasyon_*.json")):
        calibration_id = path.stem.replace("kalibrasyon_", "")
        if before_id is not None and calibration_id >= before_id:
            continue
        try:
            log = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        if list(log.get("ekran", [])) != list(screen_size) or log.get("hata_px") is None:
            continue
        points = points_from_log(log)
        if not points or points[0].samples.shape[1] < MIN_LOG_COLUMNS:
            continue
        sessions.append(points)
    return sessions[-limit:]
