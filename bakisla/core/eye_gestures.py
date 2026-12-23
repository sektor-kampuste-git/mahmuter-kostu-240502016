"""Göz kapağı: yarı kapalı kareleri ayıklama ve göz kapatma hareketleri.

Hareketler: kısa kırpma, "kapatıp seç" ve "uzun kapatıp duraklat".

Bakışla kontrolün bilinen sorunu "Midas dokunuşu"dur: göz hem bakmak hem seçmek için kullanıldığı
için kullanıcı sadece okurken de bir şey seçilebilir. Benzer projeler (OptiKey'in uyku tuşu, göz
kırparak tıklayan webcam uygulamaları) bunu ayrı bir "seç" ya da "dur" hareketiyle çözer.

Gözlerin kapalı kaldığı süreye göre:

    0 ─────── 0.5 ─ 0.6 ──────── 1.5 ────── 2.0 sn ──>
      kırpma          seç (açınca)            duraklat (kapalıyken; sesle haber verilir)

- Doğal göz kırpma 0.1-0.4 saniye sürer; bu yüzden 0.5 saniyenin altı hiçbir şey seçmez.
- İki göz birden kapalı olmalı: tek gözdeki ölçüm hatası veya yarım kısma sayılmaz.
- Kapanmanın çoğunda gözler tam kapalı olmalı; gözünü kısarak bakmak hareket değildir.
- Aşağı (tezgâha, enstrümana) bakan göz kameraya kapalı görünür. Bu yüzden baş kalibrasyondaki
  eğimden uzaksa (steady=False) kapanma hareket sayılmaz.

Yarı kapalı kareler (LidMonitor): kamera saniyede ~15 kare okur, göz kırpma ise 0.1-0.2 saniye
sürer. Bu yüzden kırpmaların çoğunda "tam kapalı" an kareye hiç girmez, kapak yarı yoldayken
görüntülenir. Gerçek kayıtta bu karelerde irisin dikey ölçümü 0.03-0.05 kayıyordu; bakışın ekranın
tepesinden dibine inmesi ise yalnızca ~0.035. Sabit bir eşik bunları göremediği için her kişinin
kendi son birkaç saniyedeki göz açıklığı ölçü alınır.
"""

from collections import deque
from statistics import median
from typing import Deque, Optional

BLINK = "kırpma"
SELECT = "seç"
PAUSE = "duraklat"

BLINK_MAX_SECONDS = 0.5
SELECT_MIN_SECONDS = 0.6
SELECT_MAX_SECONDS = 1.5
PAUSE_SECONDS = 2.0
FULL_CLOSURE_SHARE = 0.6     # hareket için karelerin en az bu kadarında gözler tam kapalı olmalı

LOWERED_RATIO = 0.62         # açıklık, kişinin olağan açıklığının bu katının altındaysa kapak inmiştir
                             # (kayıtlarda ekranın altına bakarken oran en düşük 0.66)
HISTORY_FRAMES = 60          # olağan açıklık son ~4 saniyenin medyanıdır
ADAPT_SECONDS = 3.0          # kapak bundan uzun "inik" ama açıksa olağan açıklık değişmiş demektir


class LidMonitor:
    """Göz açıklığını kişinin olağan açıklığıyla karşılaştırıp kapağın inip inmediğini söyler."""

    def __init__(self) -> None:
        """Geçmiş boş başlar; ilk kareler açık göz kabul edilir."""
        self._history: Deque[float] = deque(maxlen=HISTORY_FRAMES)
        self._low_since: Optional[float] = None

    def is_lowered(self, openness: float, closed: bool, now: float) -> bool:
        """Kapak inmişse (tam ya da yarı kapalı) True. closed: iki göz de tam kapalı."""
        usual = median(self._history) if len(self._history) >= 5 else openness
        lowered = closed or openness < LOWERED_RATIO * usual
        if not lowered:
            self._low_since = None
            self._history.append(openness)
            return False
        if self._low_since is None:
            self._low_since = now
        if not closed and now - self._low_since > ADAPT_SECONDS:
            self._history.clear()  # ışık/oturuş değişti ya da kullanıcı gözünü kısarak bakıyor
            self._history.append(openness)
        return True


class EyeClosureDetector:
    """Kare kare "gözler kapalı mı" bilgisini alıp hareketlere çevirir."""

    def __init__(self) -> None:
        """Gözler açıkken başlar."""
        self._closed_since: Optional[float] = None
        self._steady = True
        self._paused_reported = False
        self._frames = 0
        self._full_frames = 0

    @property
    def is_closed(self) -> bool:
        """Gözler şu anda kapalı mı?"""
        return self._closed_since is not None

    def closed_seconds(self, now: float) -> float:
        """Gözler ne kadar süredir kapalı (açıksa 0)."""
        return 0.0 if self._closed_since is None else now - self._closed_since

    @property
    def _deliberate(self) -> bool:
        """Kapanma bilinçli bir hareket olabilir mi? (baş sabit ve gözler çoğunlukla tam kapalı)"""
        return self._steady and self._full_frames >= FULL_CLOSURE_SHARE * self._frames

    def update(self, closed: bool, now: float, steady: bool = True, full: bool = True) -> Optional[str]:
        """Yeni bir kareyi işler; bir hareket tamamlandıysa adını (BLINK, SELECT, PAUSE) döndürür.

        closed: kapak inmiş (yarı kapalı kareler dahil); full: gözler tam kapalı.
        """
        if closed:
            if self._closed_since is None:
                self._closed_since = now
                self._steady = True
                self._paused_reported = False
                self._frames = self._full_frames = 0
            self._steady = self._steady and steady
            self._frames += 1
            self._full_frames += int(full)
            if self._deliberate and not self._paused_reported and now - self._closed_since >= PAUSE_SECONDS:
                self._paused_reported = True
                return PAUSE
            return None

        if self._closed_since is None:
            return None
        duration = now - self._closed_since
        self._closed_since = None
        if duration < BLINK_MAX_SECONDS:
            return BLINK
        if self._deliberate and SELECT_MIN_SECONDS <= duration <= SELECT_MAX_SECONDS:
            return SELECT
        return None

    def cancel(self) -> None:
        """Yüz kaybolunca yarım kalan kapanmayı unutur."""
        self._closed_since = None
