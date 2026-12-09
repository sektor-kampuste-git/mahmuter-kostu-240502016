"""Göz özelliklerini ekran koordinatına çeviren eşleme.

Her eksen için ayrı bir denklem kurulur (x, y: irisin göz içindeki konumu):

    ekran_x = a0 + a1*x + a2*y + a3*x*y + a4*x^2 (+ a5*baş_dönüşü)
    ekran_y = b0 + b1*x + b2*y + b3*x*y + b4*x^2 + b5*göz_açıklığı + b6*üst_kapak (+ b7*baş_eğimi)

Göz kapakları: İrisin dikey hareketi yatayın yaklaşık beşte biri kadar küçüktür. Göz aşağı
bakınca üst kapak da iner; kapaklar dikey bakışa ek ipucu verir.

Baş terimleri (parantez içindekiler) sadece öğrenilebiliyorsa kullanılır:
    Normal kalibrasyonda baş neredeyse hiç dönmez (0.4-2°). Bu veriden "baş 1° dönünce imleç
    ne kadar kayar" sorusunun cevabı öğrenilemez; kayıtlarda aynı katsayı oturumdan oturuma
    5° için 140 px ile 990 px arasında değişiyordu ve başını çeviren kullanıcının imleci uçuyordu.
    Bu yüzden kalibrasyonda kısa bir "baş hareketi" bölümü var: kullanıcı ortadaki noktaya
    bakarken başını sağa-sola ve yukarı-aşağı çevirir. Hedef sabit olduğu için bu bölüm,
    baş dönünce gözün ne kadar ters döndüğünü doğrudan gösterir. Baş terimleri yalnızca bu
    bölümde baş yeterince hareket ettiyse modele eklenir.

Önceki kalibrasyonlar (isteğe bağlı, history): Kullanıcı her oturumda biraz farklı oturur. Sadece
o anki kalibrasyonla kurulan model başka bir duruşta çok yanılır. Son birkaç kalibrasyonun verisi
de eğitime katılabilir (o anki kalibrasyon 3 kat ağırlıkla). Kayıtlarda bu, sonraki oturumun
duruşunda hatayı azalttı ama kalibrasyon anındaki hatayı artırdı; karar doğruluk testine kadar
bekliyor, bu yüzden uygulamada varsayılan olarak kapalı.

y^2 terimi bilerek yok: dikey sinyal zayıf olduğu için gürültüyü öğreniyordu.
Katsayılar NumPy ile ridge (cezalı) en küçük kareler yöntemiyle bulunur.

Model girdisi her örnek için 8 sayıdır:
    [iris_x, iris_y, baş_dönüş, baş_eğilme, baş_x, baş_y, göz_açıklığı, üst_kapak]
"""

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np

INPUT_SIZE = 8
YAW_COLUMN = 2         # başın sağa-sola dönüşü (yatay denklemde)
PITCH_COLUMN = 3       # başın yukarı-aşağı eğilmesi (dikey denklemde)
LID_COLUMNS = (6, 7)   # göz açıklığı ve üst kapak konumu (dikey denklemde)

EYE_TERMS = 5         # sabit + x + y + x*y + x^2
EYE_PENALTY = 1e-3    # İris terimleri için küçük ceza
EXTRA_PENALTY = 2e-2  # Ek terimler biraz daha cezalandırılır: işe yaramıyorsa küçük kalsın
OUTLIER_LIMIT = 3.0   # Medyandan bu kadar "MAD" uzaktaki örnekler atılır
MIN_SAMPLES = 6

HEAD_MOTION_MIN_STD = np.radians(2.0)  # baş bölümünde baş en az bu kadar oynamalı (std)
HEAD_MOTION_MAX_ROWS = 60              # baş bölümü örnekleri seyreltilir: tek nokta eğitimi ezmesin
OWN_WEIGHT = 3                         # geçmiş varken o anki kalibrasyonun ağırlığı


class GazeMapper:
    """Kalibrasyon verisinden öğrenip göz özelliklerinden ekran noktası tahmin eder."""

    MIN_POINTS = 6  # 5 polinom katsayısı + ek terimler için yeterli nokta

    def __init__(self, use_head: bool = False, use_lids: bool = False) -> None:
        """use_head: baş dönüşü (yatay) ve eğimi (dikey); use_lids: göz kapakları (dikey) eklensin mi?"""
        self.use_head = use_head
        self.use_lids = use_lids
        x_extra = [YAW_COLUMN] if use_head else []
        y_extra = (list(LID_COLUMNS) if use_lids else []) + ([PITCH_COLUMN] if use_head else [])
        self._extra = (x_extra, y_extra)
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
        if self.use_lids:
            parts.append("göz kapağı")
        if self.use_head:
            parts.append("baş duruşu")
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
    head_motion: bool = False  # True: hedef sabitken başın bilerek hareket ettirildiği bölüm


@dataclass
class CalibrationResult:
    """Kalibrasyonun sonucu: seçilen model, ölçülen hata ve kontrol noktası tahminleri."""

    mapper: GazeMapper
    error_px: Optional[float]
    model_errors: dict = field(default_factory=dict)  # model adı -> ölçülen hata
    checks: List[Tuple[Tuple[float, float], Tuple[float, float]]] = field(default_factory=list)
    history_sessions: int = 0     # eğitime katılan önceki kalibrasyon sayısı
    head_motion_std_deg: float = 0.0  # baş bölümünde baş dönüşünün standart sapması (derece)


def prepare_points(points: List[CalibrationPoint]) -> List[CalibrationPoint]:
    """Eğitime hazırlar: az örnekli noktaları atar, aykırı örnekleri temizler, baş bölümünü seyreltir.

    Baş bölümünde iris bilerek çok değiştiği için aykırı temizliği yapılmaz.
    """
    prepared = []
    for p in points:
        if len(p.samples) < MIN_SAMPLES:
            continue
        if p.head_motion:
            rows = as_rows(p.samples)
            step = max(1, int(np.ceil(len(rows) / HEAD_MOTION_MAX_ROWS)))
            samples = rows[::step]
        else:
            samples = remove_outliers(p.samples)
        prepared.append(CalibrationPoint(p.target, samples, p.is_validation, p.head_motion))
    return prepared


def head_motion_spread(points: List[CalibrationPoint]) -> float:
    """Baş bölümündeki baş dönüşü ve eğiminin küçük olanının standart sapması (radyan); bölüm yoksa 0."""
    rows = [p.samples for p in points if p.head_motion]
    if not rows:
        return 0.0
    rows = np.vstack(rows)
    return float(min(rows[:, YAW_COLUMN].std(), rows[:, PITCH_COLUMN].std()))


def _stack(points: List[CalibrationPoint]) -> Tuple[np.ndarray, np.ndarray]:
    """Noktaların örneklerini tek bir eğitim tablosunda birleştirir."""
    features = np.vstack([p.samples for p in points])
    targets = np.vstack([np.tile(p.target, (len(p.samples), 1)) for p in points])
    return features, targets


def _training_set(own: List[CalibrationPoint], history: List[CalibrationPoint]) -> Tuple[np.ndarray, np.ndarray]:
    """Eğitim tablosu: önceki kalibrasyonlar + o anki kalibrasyon (geçmiş varsa 3 kat ağırlıklı)."""
    weight = OWN_WEIGHT if history else 1
    return _stack(history + own * weight)


def _corner_indices(points: List[CalibrationPoint]) -> set:
    """Izgaranın 4 köşe noktasının sırasını bulur."""
    grid = [(i, p.target) for i, p in enumerate(points) if not p.is_validation and not p.head_motion]
    xs = [t[0] for _, t in grid]
    ys = [t[1] for _, t in grid]
    return {i for i, t in grid if t[0] in (min(xs), max(xs)) and t[1] in (min(ys), max(ys))}


def _leave_one_out(points: List[CalibrationPoint], history: List[CalibrationPoint],
                   use_head: bool, use_lids: bool):
    """Köşeler ve baş bölümü dışındaki her noktayı dışarıda bırakıp kalanlarla tahmin eder.

    Model o noktayı hiç görmeden tahmin ettiği için kalibrasyon anındaki gerçek hatayı yansıtır.
    Köşeler atlanır: köşe dışarıda kalınca tahmin ekstrapolasyon olur ve hatayı abartır.
    (ortalama hata, [(nokta, tahmin), ...]) döndürür.
    """
    corners = _corner_indices(points)
    errors, predictions = [], []
    for i, point in enumerate(points):
        if i in corners or point.head_motion:
            continue
        mapper = GazeMapper(use_head, use_lids)
        train_x, train_y = _training_set([p for j, p in enumerate(points) if j != i], history)
        if not mapper.fit(train_x, train_y):
            return None, []
        predicted = np.median(mapper.predict_many(point.samples), axis=0)
        errors.append(float(np.hypot(*(predicted - np.asarray(point.target)))))
        predictions.append((point, (float(predicted[0]), float(predicted[1]))))
    return (float(np.mean(errors)) if errors else None), predictions


def fit_calibration(points: List[CalibrationPoint],
                    history: Optional[List[List[CalibrationPoint]]] = None) -> Optional[CalibrationResult]:
    """Modeli kurar. history: önceki kalibrasyonların noktaları (en eskiden yeniye). Veri yetmezse None.

    Adaylar: "sadece göz" ve tam model (göz kapağı + baş bölümü yeterliyse baş duruşu).
    Köşeler dışındaki noktalarda dışarıda bırakma hatası daha düşük olan seçilir.
    """
    points = prepare_points(points)
    history_points = [p for session in (history or []) for p in prepare_points(session)]
    if len([p for p in points if not p.head_motion]) < GazeMapper.MIN_POINTS + 1:
        return None

    all_x, _ = _stack(points)
    has_lids = bool(np.any(np.abs(all_x[:, list(LID_COLUMNS)]) > 1e-9))
    spread = head_motion_spread(points + history_points)
    has_head = spread >= HEAD_MOTION_MIN_STD
    candidates = [(False, False)]
    if has_head or has_lids:
        candidates.append((has_head, has_lids))

    best = None
    model_errors = {}
    for use_head, use_lids in candidates:
        error, predictions = _leave_one_out(points, history_points, use_head, use_lids)
        if error is None:
            continue
        model_errors[GazeMapper(use_head, use_lids).name] = error
        if best is None or error < best[2]:
            best = (use_head, use_lids, error, predictions)

    use_head, use_lids, error, predictions = best if best else (False, False, None, [])
    final = GazeMapper(use_head, use_lids)
    train_x, train_y = _training_set(points, history_points)
    if not final.fit(train_x, train_y):
        return None
    final.validation_error_px = error
    checks = [(p.target, pred) for p, pred in predictions if p.is_validation]
    return CalibrationResult(final, error, model_errors, checks,
                             history_sessions=len(history or []),
                             head_motion_std_deg=float(np.degrees(head_motion_spread(points))))
