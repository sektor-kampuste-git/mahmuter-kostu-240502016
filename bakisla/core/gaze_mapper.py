"""Göz özelliklerini ekran koordinatına çeviren eşleme.

Her eksen için ayrı bir denklem kurulur (x, y: irisin göz içindeki konumu):

    ekran_x = a0 + a1*x + a2*y + a3*x*y + a4*x^2 (+ a5*baş_dönüşü)
    ekran_y = b0 + b1*x + b2*y + b3*x*y + b4*x^2 + b5*göz_açıklığı + b6*üst_kapak (+ b7*baş_eğimi)

Göz kapakları dikey bakışa ek ipucu verir: göz aşağı bakınca üst kapak da iner.
y^2 terimi bilerek yok: dikey sinyal zayıf, gürültüyü öğreniyordu.

İsteğe bağlı ışın modeli (yatay eksen, BAKISLA_GEOMETRIC_MODEL=1; varsayılan kapalı):
    Bakış, gözden çıkıp ekrana çarpan bir ışın gibi hesaplanır.
    göz_açısı  = a0 + a1*x + a2*y + a3*x*y + a4*x^2          (kalibrasyonla öğrenilir)
    bakış_açısı = göz_açısı + c * baş_dönüşü
    ekran_x    = kamera_x + px_cm * (göz_konumu_x + uzaklık * tan(bakış_açısı))
    Göz konumu ve uzaklık (cm) MediaPipe'ın baş matrisinden gelir, px_cm ekranın fiziksel
    boyutundan (core/screen_geometry.py). Neden: Kayıtlarda kullanıcı oturumdan oturuma
    29 ile 42 cm arasında farklı uzaklıkta oturuyordu; aynı göz hareketi yakında ekranda daha
    az, uzakta daha çok yol demek. Işın modeli uzaklığı ve yana kaymayı kendisi hesaba katar.
    Simülasyonda iyi çalıştı ama gerçek kayıtlarda piksel modelini açıkça geçemedi
    (docs/kod-aciklamasi.md, "Aralık ölçümleri"); bu yüzden kapalı. Uzaklık bilgisi yoksa
    (eski kayıtlar) açık olsa bile piksel modeli kullanılır.

Baş terimleri sadece öğrenilebiliyorsa kullanılır:
    Kalibrasyonda baş neredeyse hiç dönmez; "baş dönünce imleç ne kadar kayar" bu veriden
    öğrenilemez. Bu yüzden kalibrasyonda kısa bir "baş hareketi" bölümü var: kullanıcı
    ortadaki noktaya bakarken başını çevirir. Hedef sabit olduğu için bu bölüm, baş dönünce
    gözün ne kadar ters döndüğünü gösterir. Baş terimleri yalnızca bölüm yeterliyse eklenir
    (ışın modelinde yatay için bu bölümden tek bir sayı, c, öğrenilir; yetersizse c = 0.5).
    Kullanıcının pratikte hiç yapmayacağı aşırı dönüşler (±15°'den fazla) eğitime alınmaz.

Önceki kalibrasyonlar (isteğe bağlı, history): son birkaç kalibrasyonun verisi de eğitime
katılabilir (o anki kalibrasyon 3 kat ağırlıkla). Varsayılan olarak kapalı.

Katsayılar NumPy ile ridge (cezalı) en küçük kareler yöntemiyle bulunur.
Model girdisi her örnek için 9 sayıdır:
    [iris_x, iris_y, baş_dönüş, baş_eğilme, baş_x, baş_y, göz_açıklığı, üst_kapak, baş_z]
    (açılar radyan, konumlar cm; baş_z kameradan uzaklığın eksi işaretlisidir)
"""

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np

from core.screen_geometry import ScreenGeometry

INPUT_SIZE = 9
YAW_COLUMN = 2         # başın sağa-sola dönüşü (yatay denklemde)
PITCH_COLUMN = 3       # başın yukarı-aşağı eğilmesi (dikey denklemde)
TX_COLUMN = 4          # başın yana konumu (cm); kamerada +x kullanıcının solu
LID_COLUMNS = (6, 7)   # göz açıklığı ve üst kapak konumu (dikey denklemde)
DISTANCE_COLUMN = 8    # başın kameraya göre z konumu (cm, kameranın önü eksi)
MIN_DISTANCE_CM = 10.0  # bundan yakın/geçersiz uzaklık "bilgi yok" sayılır

EYE_TERMS = 5         # sabit + x + y + x*y + x^2
EYE_PENALTY = 1e-3    # İris terimleri için küçük ceza
EXTRA_PENALTY = 2e-2  # Ek terimler biraz daha cezalandırılır: işe yaramıyorsa küçük kalsın
OUTLIER_LIMIT = 3.0   # Medyandan bu kadar "MAD" uzaktaki örnekler atılır
MIN_SAMPLES = 6

HEAD_MOTION_MIN_STD = np.radians(2.0)  # baş bölümünde baş en az bu kadar oynamalı (std)
HEAD_MOTION_MAX_ROWS = 30              # baş bölümü örnekleri seyreltilir: tek nokta eğitimi ezmesin
HEAD_MOTION_RANGE = np.radians(15.0)   # kalibrasyon duruşundan bundan fazla dönen kareler atılır
HEAD_COUPLING_PRIOR = 0.5              # baş bölümü yetersizse yatay baş katsayısı (c)
HEAD_COUPLING_MIN_STD = np.radians(3.0)  # c'yi öğrenmek için baş dönüşünün en az std'si
MAX_ANGLE = 1.3                        # tan() patlamasın diye bakış açısı sınırı (radyan)
OWN_WEIGHT = 3                         # geçmiş varken o anki kalibrasyonun ağırlığı


class GazeMapper:
    """Kalibrasyon verisinden öğrenip göz özelliklerinden ekran noktası tahmin eder."""

    MIN_POINTS = 6  # 5 polinom katsayısı + ek terimler için yeterli nokta

    def __init__(self, use_head: bool = False, use_lids: bool = False,
                 geometry: Optional[ScreenGeometry] = None,
                 head_coupling: float = HEAD_COUPLING_PRIOR) -> None:
        """use_head: baş terimleri; use_lids: göz kapakları (dikey);
        geometry: verilirse ve uzaklık ölçülüyorsa yatay eksen ışın modeliyle hesaplanır;
        head_coupling: ışın modelinde baş dönüşünün katsayısı (c)."""
        self.use_head = use_head
        self.use_lids = use_lids
        self.geometry = geometry
        self.head_coupling = head_coupling
        self.geometric = False  # fit() uzaklık bilgisini görünce karar verir
        self._coefficients: Optional[List[np.ndarray]] = None
        self._mean = np.zeros(INPUT_SIZE)
        self._std = np.ones(INPUT_SIZE)
        self._reference = np.zeros(INPUT_SIZE)  # kalibrasyondaki ortanca satır (eksik ölçüm için)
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
        if self.geometric:
            parts.append("uzaklık/konum")
        return "göz + " + " + ".join(parts) if parts else "sadece göz"

    def _extra(self, axis: int) -> List[int]:
        """Eksenin denklemine eklenen ek sütunlar."""
        if axis == 0:
            # Işın modelinde baş dönüşü fiziksel olarak eklenir, ayrıca terim gerekmez.
            return [YAW_COLUMN] if self.use_head and not self.geometric else []
        return (list(LID_COLUMNS) if self.use_lids else []) + ([PITCH_COLUMN] if self.use_head else [])

    @staticmethod
    def _design(scaled: np.ndarray, extra: List[int]) -> np.ndarray:
        """Ölçeklenmiş satırlardan polinom ve ek terim sütunlarını oluşturur."""
        x, y = scaled[:, 0], scaled[:, 1]
        columns = [np.ones_like(x), x, y, x * y, x * x]
        columns += [scaled[:, c] for c in extra]
        return np.column_stack(columns)

    def _head(self, rows: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Işın modeli için (baş dönüşü, gözün yana konumu cm, uzaklık cm) döndürür.

        Uzaklığı ölçülemeyen satırlarda (ör. baş matrisi gelmedi) kalibrasyondaki değerler kullanılır.
        Kamerada +x kullanıcının solu olduğu için ekran yönüne çevirirken işaret değişir.
        """
        valid = rows[:, DISTANCE_COLUMN] < -MIN_DISTANCE_CM
        rows = np.where(valid[:, None], rows, self._reference)
        return rows[:, YAW_COLUMN], -rows[:, TX_COLUMN], -rows[:, DISTANCE_COLUMN]

    def needed_angle(self, rows: np.ndarray, target_x: np.ndarray) -> np.ndarray:
        """Gözden ekrandaki hedefe giden ışının yatay açısı (radyan, ekranda sağ artı)."""
        _, eye_x, distance = self._head(rows)
        target_cm = (target_x - self.geometry.camera_px[0]) / self.geometry.px_per_cm
        return np.arctan((target_cm - eye_x) / distance)

    def eye_angle(self, rows: np.ndarray) -> np.ndarray:
        """Işın modelinde göz özelliklerinden öğrenilen yatay göz açısı (baş katkısı hariç)."""
        scaled = (as_rows(rows) - self._mean) / self._std
        return self._design(scaled, self._extra(0)) @ self._coefficients[0]

    def fit(self, features: np.ndarray, targets: np.ndarray) -> bool:
        """Örnek satırlarıyla (N x 9) her eksenin katsayılarını hesaplar. Başarılıysa True döner."""
        feats = as_rows(features)
        targs = np.asarray(targets, dtype=np.float64).reshape(-1, 2)
        if len(feats) < self.MIN_POINTS or len(feats) != len(targs):
            return False
        self.geometric = self.geometry is not None and has_distance(feats)
        self._reference = np.median(feats, axis=0)

        # Özellikleri ölçekle (ortalama 0, std 1): sayısal olarak daha kararlı olur.
        self._mean = feats.mean(axis=0)
        self._std = feats.std(axis=0)
        self._std[self._std < 1e-9] = 1.0
        scaled = (feats - self._mean) / self._std

        coefficients = []
        for axis in (0, 1):
            design = self._design(scaled, self._extra(axis))
            goal = targs[:, axis]
            if axis == 0 and self.geometric:
                # Hedefe giden açıdan başın katkısını çıkar: kalan, gözün kendi açısıdır.
                yaw, _, _ = self._head(feats)
                goal = self.needed_angle(feats, goal) + self.head_coupling * yaw
            # Ceza, örnek sayısıyla orantılı: 20 örnek de 400 örnek de aynı etkide olsun.
            penalty = np.full(design.shape[1], EYE_PENALTY)
            penalty[EYE_TERMS:] = EXTRA_PENALTY
            penalty[0] = 0.0  # sabit terimi cezalandırma
            try:
                coefficients.append(np.linalg.solve(
                    design.T @ design + np.diag(penalty) * len(feats), design.T @ goal))
            except np.linalg.LinAlgError:
                self._coefficients = None
                return False
        self._coefficients = coefficients
        return True

    def predict_many(self, features: np.ndarray) -> np.ndarray:
        """Birden çok satır için ekran noktalarını (N x 2) tahmin eder."""
        rows = as_rows(features)
        scaled = (rows - self._mean) / self._std
        y = self._design(scaled, self._extra(1)) @ self._coefficients[1]
        x = self._design(scaled, self._extra(0)) @ self._coefficients[0]
        if self.geometric:
            yaw, eye_x, distance = self._head(rows)
            angle = np.clip(x - self.head_coupling * yaw, -MAX_ANGLE, MAX_ANGLE)
            x = self.geometry.camera_px[0] + self.geometry.px_per_cm * (eye_x + distance * np.tan(angle))
        return np.column_stack([x, y])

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


def has_distance(rows: np.ndarray) -> bool:
    """Tüm satırlarda geçerli bir uzaklık ölçümü varsa True (eski kayıtlarda bu sütun 0'dır)."""
    return bool(len(rows)) and bool(np.all(as_rows(rows)[:, DISTANCE_COLUMN] < -MIN_DISTANCE_CM))


def as_rows(features) -> np.ndarray:
    """Girdiyi 9 sütunlu satırlara çevirir; eksik sütunları (eski kayıtlar) sıfırla tamamlar."""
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
    head_coupling: float = HEAD_COUPLING_PRIOR  # ışın modelinde baş dönüşü katsayısı (c)
    head_coupling_learned: bool = False         # c baş bölümünden mi öğrenildi


def _pose_reference(points: List[CalibrationPoint]) -> Optional[np.ndarray]:
    """Baş bölümü dışındaki örneklerin ortanca baş dönüşü ve eğimi (radyan)."""
    rows = [as_rows(p.samples) for p in points if not p.head_motion and len(p.samples)]
    if not rows:
        return None
    return np.median(np.vstack(rows)[:, [YAW_COLUMN, PITCH_COLUMN]], axis=0)


def prepare_points(points: List[CalibrationPoint]) -> List[CalibrationPoint]:
    """Eğitime hazırlar: az örnekli noktaları atar, aykırı örnekleri temizler, baş bölümünü kırpar.

    Baş bölümünde iris bilerek çok değiştiği için aykırı temizliği yapılmaz. Onun yerine
    kalibrasyon duruşundan ±15°'den fazla dönülen kareler atılır (kayıtlarda bir kullanıcı
    başını ±34° çevirmişti; bu açılarda yüz noktaları da bozuluyor ve kullanımda böyle bakılmıyor)
    ve kalan kareler seyreltilir.
    """
    reference = _pose_reference(points)
    prepared = []
    for p in points:
        if len(p.samples) < MIN_SAMPLES:
            continue
        if p.head_motion:
            rows = as_rows(p.samples)
            if reference is not None:
                keep = np.all(np.abs(rows[:, [YAW_COLUMN, PITCH_COLUMN]] - reference) <= HEAD_MOTION_RANGE, axis=1)
                rows = rows[keep]
            if len(rows) < MIN_SAMPLES:
                continue
            step = max(1, int(np.ceil(len(rows) / HEAD_MOTION_MAX_ROWS)))
            samples = rows[::step]
        else:
            samples = remove_outliers(p.samples)
        prepared.append(CalibrationPoint(p.target, samples, p.is_validation, p.head_motion))
    return prepared


def head_motion_spread(points: List[CalibrationPoint]) -> float:
    """Baş bölümündeki baş dönüşü ve eğiminin küçük olanının standart sapması (radyan); bölüm yoksa 0."""
    rows = [as_rows(p.samples) for p in points if p.head_motion]
    if not rows:
        return 0.0
    rows = np.vstack(rows)
    return float(min(rows[:, YAW_COLUMN].std(), rows[:, PITCH_COLUMN].std()))


def _stack(points: List[CalibrationPoint]) -> Tuple[np.ndarray, np.ndarray]:
    """Noktaların örneklerini tek bir eğitim tablosunda birleştirir."""
    features = np.vstack([as_rows(p.samples) for p in points])
    targets = np.vstack([np.tile(p.target, (len(p.samples), 1)) for p in points])
    return features, targets


def _training_set(own: List[CalibrationPoint], history: List[CalibrationPoint]) -> Tuple[np.ndarray, np.ndarray]:
    """Eğitim tablosu: önceki kalibrasyonlar + o anki kalibrasyon (geçmiş varsa 3 kat ağırlıklı)."""
    weight = OWN_WEIGHT if history else 1
    return _stack(history + own * weight)


def learn_head_coupling(points: List[CalibrationPoint], geometry: Optional[ScreenGeometry],
                        use_lids: bool) -> Optional[float]:
    """Baş bölümünden ışın modelinin baş katsayısını (c, 0..1) öğrenir; öğrenilemiyorsa None.

    Baş bölümünde hedef sabittir: baş ne kadar dönerse dönsün bakış açısı aynı kalmalıdır.
    Göz açısı ızgaradan öğrenilir, c ise baş bölümündeki "kalan" açıyı en iyi açıklayan sayıdır.
    c ile göz açısının sabiti birbirini etkilediği için birkaç kez sırayla düzeltilir.
    """
    heads = [p for p in points if p.head_motion]
    train = [p for p in points if not p.head_motion]
    if geometry is None or not heads:
        return None
    head_rows, head_targets = _stack(heads)
    if not has_distance(head_rows) or head_rows[:, YAW_COLUMN].std() < HEAD_COUPLING_MIN_STD:
        return None
    train_rows, train_targets = _stack(train)
    yaw_reference = np.median(train_rows[:, YAW_COLUMN])
    deviation = head_rows[:, YAW_COLUMN] - yaw_reference
    coupling = HEAD_COUPLING_PRIOR
    for _ in range(3):
        mapper = GazeMapper(False, use_lids, geometry, coupling)
        if not mapper.fit(train_rows, train_targets) or not mapper.geometric:
            return None
        residual = (mapper.needed_angle(head_rows, head_targets[:, 0])
                    - (mapper.eye_angle(head_rows) - coupling * head_rows[:, YAW_COLUMN]))
        coupling = float(np.clip(coupling - np.sum(deviation * residual) / np.sum(deviation ** 2), 0.0, 1.0))
    return coupling


def _corner_indices(points: List[CalibrationPoint]) -> set:
    """Izgaranın 4 köşe noktasının sırasını bulur."""
    grid = [(i, p.target) for i, p in enumerate(points) if not p.is_validation and not p.head_motion]
    xs = [t[0] for _, t in grid]
    ys = [t[1] for _, t in grid]
    return {i for i, t in grid if t[0] in (min(xs), max(xs)) and t[1] in (min(ys), max(ys))}


def _leave_one_out(points: List[CalibrationPoint], history: List[CalibrationPoint],
                   make_mapper):
    """Köşeler ve baş bölümü dışındaki her noktayı dışarıda bırakıp kalanlarla tahmin eder.

    Model o noktayı hiç görmeden tahmin ettiği için kalibrasyon anındaki gerçek hatayı yansıtır.
    Köşeler atlanır: köşe dışarıda kalınca tahmin ekstrapolasyon olur ve hatayı abartır.
    make_mapper: boş bir GazeMapper üreten fonksiyon.
    (ortalama hata, [(nokta, tahmin), ...]) döndürür.
    """
    corners = _corner_indices(points)
    errors, predictions = [], []
    for i, point in enumerate(points):
        if i in corners or point.head_motion:
            continue
        mapper = make_mapper()
        train_x, train_y = _training_set([p for j, p in enumerate(points) if j != i], history)
        if not mapper.fit(train_x, train_y):
            return None, []
        predicted = np.median(mapper.predict_many(point.samples), axis=0)
        errors.append(float(np.hypot(*(predicted - np.asarray(point.target)))))
        predictions.append((point, (float(predicted[0]), float(predicted[1]))))
    return (float(np.mean(errors)) if errors else None), predictions


def fit_calibration(points: List[CalibrationPoint],
                    history: Optional[List[List[CalibrationPoint]]] = None,
                    geometry: Optional[ScreenGeometry] = None) -> Optional[CalibrationResult]:
    """Modeli kurar. history: önceki kalibrasyonların noktaları (en eskiden yeniye). Veri yetmezse None.

    geometry verilirse ve uzaklık ölçülmüşse yatay eksen ışın modeliyle kurulur.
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
    learned = learn_head_coupling(points, geometry, has_lids)
    coupling = HEAD_COUPLING_PRIOR if learned is None else learned
    candidates = [(False, False)]
    if has_head or has_lids:
        candidates.append((has_head, has_lids))

    best = None
    model_errors = {}
    for use_head, use_lids in candidates:
        def make(use_head=use_head, use_lids=use_lids):
            return GazeMapper(use_head, use_lids, geometry, coupling)
        error, predictions = _leave_one_out(points, history_points, make)
        if error is None:
            continue
        probe = make()
        probe.fit(*_training_set(points, history_points))
        model_errors[probe.name] = error
        if best is None or error < best[2]:
            best = (use_head, use_lids, error, predictions)

    use_head, use_lids, error, predictions = best if best else (False, False, None, [])
    final = GazeMapper(use_head, use_lids, geometry, coupling)
    train_x, train_y = _training_set(points, history_points)
    if not final.fit(train_x, train_y):
        return None
    final.validation_error_px = error
    checks = [(p.target, pred) for p, pred in predictions if p.is_validation]
    return CalibrationResult(final, error, model_errors, checks,
                             history_sessions=len(history or []),
                             head_motion_std_deg=float(np.degrees(head_motion_spread(points))),
                             head_coupling=coupling, head_coupling_learned=learned is not None)
