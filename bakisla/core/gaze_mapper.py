"""İris konumunu (ve baş duruşunu) ekran koordinatına çeviren eşleme.

Temel model 2. dereceden bir polinomdur (x, y: irisin göz içindeki konumu):

    ekran_x = a0 + a1*x + a2*y + a3*x*y + a4*x^2 + a5*y^2 (+ baş terimleri)
    ekran_y = b0 + b1*x + b2*y + b3*x*y + b4*x^2 + b5*y^2 (+ baş terimleri)

Baş biraz dönünce veya kayınca, göz aynı yerde dursa bile bakılan nokta değişir.
Bunu düzeltmek için modele baş özellikleri doğrusal terim olarak eklenebilir:
    - 2 terim: başın sağa-sola dönüşü ve yukarı-aşağı eğilmesi
    - 4 terim: bunlara ek olarak başın kameraya göre x ve y konumu

Hangi modelin daha iyi olduğu kişiden kişiye değişir. Bu yüzden kalibrasyonda üçü de
denenir, eğitimde kullanılmayan kontrol noktalarında en az hata yapan seçilir
(fit_calibration). Katsayılar NumPy ile ridge (cezalı) en küçük kareler yöntemiyle bulunur.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np

HEAD_TERM_OPTIONS = (0, 2, 4)
MODEL_NAMES = {0: "sadece göz", 2: "göz + baş açısı", 4: "göz + baş açısı + konumu"}
EYE_PENALTY = 1e-3   # Göz terimleri için küçük ceza
HEAD_PENALTY = 5e-2  # Baş terimleri daha çok cezalandırılır: gerçekten işe yaramıyorsa küçük kalsın
OUTLIER_LIMIT = 3.0  # Medyandan bu kadar "MAD" uzaktaki örnekler atılır
MIN_SAMPLES = 6


def _design_matrix(scaled: np.ndarray, head_terms: int) -> np.ndarray:
    """Ölçeklenmiş özelliklerden polinom + baş terimlerini içeren matrisi oluşturur."""
    x, y = scaled[:, 0], scaled[:, 1]
    columns = [np.ones_like(x), x, y, x * y, x * x, y * y]
    columns += [scaled[:, 2 + i] for i in range(head_terms)]
    return np.column_stack(columns)


class GazeMapper:
    """Kalibrasyon verisinden öğrenip göz/baş özelliklerinden ekran noktası tahmin eder."""

    MIN_POINTS = 6  # 6 polinom katsayısı için en az 6 farklı nokta gerekli

    def __init__(self, head_terms: int = 0) -> None:
        """head_terms: modele eklenecek baş özelliği sayısı (0, 2 veya 4)."""
        self.head_terms = head_terms
        self._coefficients: Optional[np.ndarray] = None
        self._mean = np.zeros(6)
        self._std = np.ones(6)
        self.validation_error_px: Optional[float] = None

    @property
    def is_ready(self) -> bool:
        """Eşleme eğitildiyse True döner."""
        return self._coefficients is not None

    @property
    def name(self) -> str:
        """Modelin okunabilir adı."""
        return MODEL_NAMES.get(self.head_terms, f"{self.head_terms} baş terimi")

    def fit(self, features: np.ndarray, targets: np.ndarray) -> bool:
        """Örnek satırlarıyla (N x 6) katsayıları hesaplar. Başarılıysa True döner."""
        feats = _as_rows(features)
        targs = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        if len(feats) < self.MIN_POINTS or len(feats) != len(targs):
            return False

        # Özellikleri ölçekle (ortalama 0, std 1): sayısal olarak daha kararlı olur.
        self._mean = feats.mean(axis=0)
        self._std = feats.std(axis=0)
        self._std[self._std < 1e-9] = 1.0
        design = _design_matrix((feats - self._mean) / self._std, self.head_terms)

        # Ceza, örnek sayısıyla orantılı: 20 örnek de 200 örnek de aynı etkide olsun.
        penalty = np.full(design.shape[1], EYE_PENALTY)
        penalty[6:] = HEAD_PENALTY
        penalty[0] = 0.0  # sabit terimi cezalandırma
        try:
            self._coefficients = np.linalg.solve(design.T @ design + np.diag(penalty) * len(feats),
                                                 design.T @ targs)
        except np.linalg.LinAlgError:
            self._coefficients = None
            return False
        return True

    def predict_many(self, features: np.ndarray) -> np.ndarray:
        """Birden çok satır için ekran noktalarını (N x 2) tahmin eder."""
        scaled = (_as_rows(features) - self._mean) / self._std
        return _design_matrix(scaled, self.head_terms) @ self._coefficients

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


def _as_rows(features) -> np.ndarray:
    """Girdiyi 6 sütunlu satırlara çevirir; baş bilgisi yoksa sıfırlarla tamamlar."""
    rows = np.atleast_2d(np.asarray(features, dtype=np.float64))
    if rows.shape[1] < 6:
        rows = np.hstack([rows, np.zeros((len(rows), 6 - rows.shape[1]))])
    return rows[:, :6]


def remove_outliers(samples: np.ndarray) -> np.ndarray:
    """Bir noktaya ait örneklerden, göz özelliği medyandan çok uzak olanları atar.

    Bakış noktaya oturmadan önceki kayma veya yarım göz kırpma gibi anlarda
    iris ölçümü sapar. Medyan ve MAD (medyandan mutlak sapmaların medyanı),
    ortalama ve standart sapmanın aksine bu sapmalardan etkilenmez.
    """
    samples = _as_rows(samples)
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
    model_errors: dict = field(default_factory=dict)  # model adı -> kontrol hatası
    checks: List[Tuple[Tuple[float, float], Tuple[float, float]]] = field(default_factory=list)


def _stack(points: List[CalibrationPoint]) -> Tuple[np.ndarray, np.ndarray]:
    """Noktaların örneklerini tek bir eğitim tablosunda birleştirir."""
    features = np.vstack([p.samples for p in points])
    targets = np.vstack([np.tile(p.target, (len(p.samples), 1)) for p in points])
    return features, targets


def _check_error(mapper: GazeMapper, checks: List[CalibrationPoint]):
    """Kontrol noktalarında ortalama hatayı ve her noktanın tahminini hesaplar."""
    results = []
    for point in checks:
        predicted = np.median(mapper.predict_many(point.samples), axis=0)
        results.append((point.target, (float(predicted[0]), float(predicted[1]))))
    errors = [np.hypot(p[0] - t[0], p[1] - t[1]) for t, p in results]
    return float(np.mean(errors)), results


def fit_calibration(points: List[CalibrationPoint]) -> Optional[CalibrationResult]:
    """Model seçer ve son eşlemeyi kurar. Yeterli veri yoksa None döner.

    1. Her model, sadece ızgara noktalarıyla eğitilir.
    2. Eğitimde kullanılmayan kontrol noktalarında hatası ölçülür.
    3. En az hatalı model, bu kez tüm noktalarla yeniden eğitilir.
    """
    points = [CalibrationPoint(p.target, remove_outliers(p.samples), p.is_validation)
              for p in points if len(p.samples) >= MIN_SAMPLES]
    train = [p for p in points if not p.is_validation]
    checks = [p for p in points if p.is_validation]
    if len(train) < GazeMapper.MIN_POINTS:
        return None

    train_x, train_y = _stack(train)
    has_head = np.any(np.abs(train_x[:, 2:]) > 1e-9)
    options = HEAD_TERM_OPTIONS if has_head else (0,)

    best = None
    model_errors = {}
    if checks:
        for head_terms in options:
            mapper = GazeMapper(head_terms)
            if not mapper.fit(train_x, train_y):
                continue
            error, predictions = _check_error(mapper, checks)
            model_errors[mapper.name] = error
            if best is None or error < best[1]:
                best = (head_terms, error, predictions)

    head_terms, error, predictions = best if best else (0, None, [])
    final = GazeMapper(head_terms)
    all_x, all_y = _stack(points)
    if not final.fit(all_x, all_y):
        return None
    final.validation_error_px = error
    return CalibrationResult(final, error, model_errors, predictions)
