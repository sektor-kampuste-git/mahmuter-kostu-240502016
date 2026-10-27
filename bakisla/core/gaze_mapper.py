"""Göz özelliklerini ekran koordinatına çeviren eşleme.

Her eksen için ayrı bir denklem kurulur (x, y: irisin göz içindeki konumu):

    ekran_x = a0 + a1*x + a2*y + a3*x*y + a4*x^2 + a5*baş_dönüşü
    ekran_y = b0 + b1*x + b2*y + b3*x*y + b4*x^2 + b5*göz_açıklığı + b6*üst_kapak

Neden eksenler ayrı?
    - Yatay bakışı en çok başın sağa-sola dönüşü etkiler: göz aynı yerde dursa bile
      baş dönünce bakılan nokta kayar.
    - İrisin dikey hareketi yatayın yaklaşık beşte biri kadar küçüktür. Göz aşağı bakınca
      üst kapak da iner, yukarı bakınca kalkar; kapaklar dikey bakışa güçlü bir ek ipucu verir.
    Her eksene sadece ona yararlı terimleri vermek, gereksiz terimlerin gürültü
    öğrenmesini engeller. Kullanıcı kalibrasyonlarında bu yapı en düşük hatayı verdi
    (docs/kod-aciklamasi.md, 4. bölüm).

y^2 terimi bilerek yok: dikey sinyal zayıf olduğu için gerçek bir eğriliği değil
gürültüyü öğreniyordu.

Katsayılar NumPy ile ridge (cezalı) en küçük kareler yöntemiyle bulunur.

Model girdisi her örnek için 8 sayıdır:
    [iris_x, iris_y, baş_dönüş, baş_eğilme, baş_x, baş_y, göz_açıklığı, üst_kapak]
"""

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np

INPUT_SIZE = 8
YAW_COLUMN = 2         # başın sağa-sola dönüşü (yatay denklemde kullanılır)
LID_COLUMNS = (6, 7)   # göz açıklığı ve üst kapak konumu (dikey denklemde kullanılır)
# Baş eğilmesi ve konumu da kaydedilir ama kayıtlarda modele katkısı görülmedi.

EYE_TERMS = 5         # sabit + x + y + x*y + x^2
EYE_PENALTY = 1e-3    # İris terimleri için küçük ceza
EXTRA_PENALTY = 2e-2  # Ek terimler biraz daha cezalandırılır: işe yaramıyorsa küçük kalsın
OUTLIER_LIMIT = 3.0   # Medyandan bu kadar "MAD" uzaktaki örnekler atılır
MIN_SAMPLES = 6


class GazeMapper:
    """Kalibrasyon verisinden öğrenip göz özelliklerinden ekran noktası tahmin eder."""

    MIN_POINTS = 6  # 5 polinom katsayısı + ek terimler için yeterli nokta

    def __init__(self, use_head: bool = False, use_lids: bool = False) -> None:
        """use_head: yatay denkleme baş dönüşü, use_lids: dikey denkleme göz kapakları eklensin mi?"""
        self.use_head = use_head
        self.use_lids = use_lids
        # Her eksenin denklemine eklenecek sütunlar: (yatay, dikey)
        self._extra = ([YAW_COLUMN] if use_head else [], list(LID_COLUMNS) if use_lids else [])
        self._coefficients: Optional[List[np.ndarray]] = None
        self._mean = np.zeros(INPUT_SIZE)
        self._std = np.ones(INPUT_SIZE)
        self.validation_error_px: Optional[float] = None

    @property
    def is_ready(self) -> bool:
        """Eşleme eğitildiyse True döner."""
        return self._coefficients is not None

    @property
    def name(self) -> str:
        """Modelin okunabilir adı."""
        parts = []
        if self.use_head:
            parts.append("baş dönüşü (yatay)")
        if self.use_lids:
            parts.append("göz kapağı (dikey)")
        return "göz + " + " + ".join(parts) if parts else "sadece göz"

    @staticmethod
    def _design(scaled: np.ndarray, extra: List[int]) -> np.ndarray:
        """Ölçeklenmiş satırlardan polinom ve ek terim sütunlarını oluşturur."""
        x, y = scaled[:, 0], scaled[:, 1]
        columns = [np.ones_like(x), x, y, x * y, x * x]
        columns += [scaled[:, c] for c in extra]
        return np.column_stack(columns)

    def fit(self, features: np.ndarray, targets: np.ndarray) -> bool:
        """Örnek satırlarıyla (N x 8) her eksenin katsayılarını hesaplar. Başarılıysa True döner."""
        feats = as_rows(features)
        targs = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        if len(feats) < self.MIN_POINTS or len(feats) != len(targs):
            return False

        # Özellikleri ölçekle (ortalama 0, std 1): sayısal olarak daha kararlı olur.
        self._mean = feats.mean(axis=0)
        self._std = feats.std(axis=0)
        self._std[self._std < 1e-9] = 1.0
        scaled = (feats - self._mean) / self._std

        coefficients = []
        for axis in (0, 1):
            design = self._design(scaled, self._extra[axis])
            # Ceza, örnek sayısıyla orantılı: 20 örnek de 400 örnek de aynı etkide olsun.
            penalty = np.full(design.shape[1], EYE_PENALTY)
            penalty[EYE_TERMS:] = EXTRA_PENALTY
            penalty[0] = 0.0  # sabit terimi cezalandırma
            try:
                coefficients.append(np.linalg.solve(
                    design.T @ design + np.diag(penalty) * len(feats), design.T @ targs[:, axis]))
            except np.linalg.LinAlgError:
                self._coefficients = None
                return False
        self._coefficients = coefficients
        return True

    def predict_many(self, features: np.ndarray) -> np.ndarray:
        """Birden çok satır için ekran noktalarını (N x 2) tahmin eder."""
        scaled = (as_rows(features) - self._mean) / self._std
        return np.column_stack([self._design(scaled, self._extra[axis]) @ self._coefficients[axis]
                                for axis in (0, 1)])

    def predict(self, feature: Sequence[float]) -> Optional[Tuple[float, float]]:
        """Tek bir örnekten ekran koordinatı (x, y) tahmin eder."""
        if self._coefficients is None:
            return None
        point = self.predict_many(np.asarray(feature, dtype=np.float64))
        return float(point[0, 0]), float(point[0, 1])

    def reset(self) -> None:
        """Eşlemeyi siler (yeniden kalibrasyon için)."""
        self._coefficients = None
        self.validation_error_px = None


def as_rows(features) -> np.ndarray:
    """Girdiyi 8 sütunlu satırlara çevirir; eksik sütunları (eski kayıtlar) sıfırla tamamlar."""
    rows = np.atleast_2d(np.asarray(features, dtype=np.float64))
    if rows.shape[1] < INPUT_SIZE:
        rows = np.hstack([rows, np.zeros((len(rows), INPUT_SIZE - rows.shape[1]))])
    return rows[:, :INPUT_SIZE]


def remove_outliers(samples: np.ndarray) -> np.ndarray:
    """Bir noktaya ait örneklerden, iris özelliği medyandan çok uzak olanları atar.

    Bakış noktaya oturmadan önceki kayma veya yarım göz kırpma gibi anlarda
    iris ölçümü sapar. Medyan ve MAD (medyandan mutlak sapmaların medyanı),
    ortalama ve standart sapmanın aksine bu sapmalardan etkilenmez.
    """
    samples = as_rows(samples)
    if len(samples) < MIN_SAMPLES:
        return samples
    eye = samples[:, :2]
    median = np.median(eye, axis=0)
    mad = np.median(np.abs(eye - median), axis=0) * 1.4826  # normal dağılımda std'ye denk
    mad[mad < 1e-9] = 1e-9
    keep = np.all(np.abs(eye - median) <= OUTLIER_LIMIT * mad, axis=1)
    return samples[keep] if keep.sum() >= MIN_SAMPLES else samples


@dataclass
class CalibrationPoint:
    """Kalibrasyonda gösterilen bir nokta ve o sırada toplanan örnekler."""

    target: Tuple[float, float]
    samples: np.ndarray
    is_validation: bool = False


@dataclass
class CalibrationResult:
    """Kalibrasyonun sonucu: seçilen model, ölçülen hata ve kontrol noktası tahminleri."""

    mapper: GazeMapper
    error_px: Optional[float]
    model_errors: dict = field(default_factory=dict)  # model adı -> ölçülen hata
    checks: List[Tuple[Tuple[float, float], Tuple[float, float]]] = field(default_factory=list)


def _stack(points: List[CalibrationPoint]) -> Tuple[np.ndarray, np.ndarray]:
    """Noktaların örneklerini tek bir eğitim tablosunda birleştirir."""
    features = np.vstack([p.samples for p in points])
    targets = np.vstack([np.tile(p.target, (len(p.samples), 1)) for p in points])
    return features, targets


def _corner_indices(points: List[CalibrationPoint]) -> set:
    """Izgaranın 4 köşe noktasının sırasını bulur."""
    grid = [(i, p.target) for i, p in enumerate(points) if not p.is_validation]
    xs = [t[0] for _, t in grid]
    ys = [t[1] for _, t in grid]
    return {i for i, t in grid if t[0] in (min(xs), max(xs)) and t[1] in (min(ys), max(ys))}


def _leave_one_out(points: List[CalibrationPoint], use_head: bool, use_lids: bool):
    """Köşeler dışındaki her noktayı dışarıda bırakıp kalanlarla tahmin eder.

    Model o noktayı hiç görmeden tahmin ettiği için gerçek kullanımdaki hatayı yansıtır.
    Köşeler atlanır: köşe dışarıda kalınca tahmin ekstrapolasyon olur ve hatayı abartır.
    (ortalama hata, [(nokta, tahmin), ...]) döndürür.
    """
    corners = _corner_indices(points)
    errors, predictions = [], []
    for i, point in enumerate(points):
        if i in corners:
            continue
        mapper = GazeMapper(use_head, use_lids)
        train_x, train_y = _stack([p for j, p in enumerate(points) if j != i])
        if not mapper.fit(train_x, train_y):
            return None, []
        predicted = np.median(mapper.predict_many(point.samples), axis=0)
        errors.append(float(np.hypot(*(predicted - np.asarray(point.target)))))
        predictions.append((point, (float(predicted[0]), float(predicted[1]))))
    return (float(np.mean(errors)) if errors else None), predictions


def fit_calibration(points: List[CalibrationPoint]) -> Optional[CalibrationResult]:
    """Tam modeli kurar; güvenlik için "sadece göz" modeliyle karşılaştırır. Veri yetmezse None.

    Tam model (yatayda baş dönüşü, dikeyde göz kapağı) kullanıcı kayıtlarının hepsinde
    daha iyiydi. Yine de baş veya kapak ölçümü bir kalibrasyonda bozuk gelirse diye iki
    model karşılaştırılır ve dışarıda bırakılan noktalarda daha az hata yapan seçilir.
    """
    points = [CalibrationPoint(p.target, remove_outliers(p.samples), p.is_validation)
              for p in points if len(p.samples) >= MIN_SAMPLES]
    if len(points) < GazeMapper.MIN_POINTS + 1:
        return None

    all_x, all_y = _stack(points)
    has_head = bool(np.any(np.abs(all_x[:, YAW_COLUMN]) > 1e-9))
    has_lids = bool(np.any(np.abs(all_x[:, list(LID_COLUMNS)]) > 1e-9))
    candidates = [(False, False)]
    if has_head or has_lids:
        candidates.append((has_head, has_lids))

    best = None
    model_errors = {}
    for use_head, use_lids in candidates:
        error, predictions = _leave_one_out(points, use_head, use_lids)
        if error is None:
            continue
        model_errors[GazeMapper(use_head, use_lids).name] = error
        if best is None or error < best[2]:
            best = (use_head, use_lids, error, predictions)

    use_head, use_lids, error, predictions = best if best else (False, False, None, [])
    final = GazeMapper(use_head, use_lids)
    if not final.fit(all_x, all_y):
        return None
    final.validation_error_px = error
    checks = [(p.target, pred) for p, pred in predictions if p.is_validation]
    return CalibrationResult(final, error, model_errors, checks)
