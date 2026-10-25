"""İris konumunu ekran koordinatına çeviren eşleme (polinom regresyon).

Kalibrasyonda 9 noktanın her biri için (iris_x, iris_y) -> (ekran_x, ekran_y)
çifti toplanır. Bu çiftlerden 2. dereceden bir polinom öğrenilir:

    ekran_x = a0 + a1*x + a2*y + a3*x*y + a4*x^2 + a5*y^2
    ekran_y = b0 + b1*x + b2*y + b3*x*y + b4*x^2 + b5*y^2

Katsayılar NumPy ile en küçük kareler yöntemiyle bulunur. Küçük bir
"ridge" cezası eklenir; bu, az veriyle aşırı uyumu (overfitting) azaltır.
"""

from typing import Optional, Sequence, Tuple

import numpy as np

RIDGE_PENALTY = 1e-3


def _design_matrix(features: np.ndarray) -> np.ndarray:
    """(x, y) özelliklerinden polinom terimlerini içeren matrisi oluşturur."""
    x = features[:, 0]
    y = features[:, 1]
    return np.column_stack([np.ones_like(x), x, y, x * y, x * x, y * y])


class GazeMapper:
    """Kalibrasyon verisinden öğrenip iris konumundan ekran noktası tahmin eder."""

    MIN_POINTS = 6  # 6 katsayı olduğu için en az 6 farklı nokta gerekli

    def __init__(self) -> None:
        """Henüz eğitilmemiş boş bir eşleme oluşturur."""
        self._coefficients: Optional[np.ndarray] = None
        self._mean = np.zeros(2)
        self._std = np.ones(2)
        self.mean_error_px = 0.0

    @property
    def is_ready(self) -> bool:
        """Eşleme eğitildiyse True döner."""
        return self._coefficients is not None

    def fit(self, features: Sequence[Sequence[float]], targets: Sequence[Sequence[float]]) -> bool:
        """Kalibrasyon verisiyle katsayıları hesaplar. Başarılıysa True döner."""
        feats = np.asarray(features, dtype=np.float64)
        targs = np.asarray(targets, dtype=np.float64)
        if len(feats) < self.MIN_POINTS or len(feats) != len(targs):
            return False

        # Özellikleri ölçekle (ortalama 0, std 1): sayısal olarak daha kararlı olur.
        self._mean = feats.mean(axis=0)
        self._std = feats.std(axis=0)
        self._std[self._std < 1e-9] = 1.0
        scaled = (feats - self._mean) / self._std

        design = _design_matrix(scaled)
        penalty = RIDGE_PENALTY * np.eye(design.shape[1])
        penalty[0, 0] = 0.0  # sabit terimi cezalandırma
        try:
            self._coefficients = np.linalg.solve(design.T @ design + penalty, design.T @ targs)
        except np.linalg.LinAlgError:
            self._coefficients = None
            return False

        predictions = design @ self._coefficients
        self.mean_error_px = float(np.linalg.norm(predictions - targs, axis=1).mean())
        return True

    def predict(self, feature: Sequence[float]) -> Optional[Tuple[float, float]]:
        """Tek bir iris özelliğinden ekran koordinatı (x, y) tahmin eder."""
        if self._coefficients is None:
            return None
        scaled = (np.asarray(feature, dtype=np.float64).reshape(1, 2) - self._mean) / self._std
        point = _design_matrix(scaled) @ self._coefficients
        return float(point[0, 0]), float(point[0, 1])

    def reset(self) -> None:
        """Eşlemeyi siler (yeniden kalibrasyon için)."""
        self._coefficients = None
        self.mean_error_px = 0.0


def leave_one_out_error(features: Sequence[Sequence[float]],
                        targets: Sequence[Sequence[float]]) -> Optional[float]:
    """Her noktayı dışarıda bırakıp kalanlarla tahmin ederek ortalama hatayı (piksel) ölçer.

    Eğitimde kullanılmayan noktaya ne kadar yakın tahmin yapıldığını gösterdiği için
    kalibrasyon kalitesinin daha dürüst bir ölçüsüdür.
    """
    feats = np.asarray(features, dtype=np.float64)
    targs = np.asarray(targets, dtype=np.float64)
    if len(feats) <= GazeMapper.MIN_POINTS:
        return None
    errors = []
    for i in range(len(feats)):
        keep = np.arange(len(feats)) != i
        mapper = GazeMapper()
        if not mapper.fit(feats[keep], targs[keep]):
            return None
        predicted = mapper.predict(feats[i])
        errors.append(float(np.hypot(predicted[0] - targs[i][0], predicted[1] - targs[i][1])))
    return float(np.mean(errors))
