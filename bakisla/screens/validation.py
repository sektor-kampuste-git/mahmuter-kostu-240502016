"""Doğruluk testi ekranı: kalibrasyondan sonra test protokolünü adım adım yürütür.

Protokol (core/validation.PROTOCOL):
    1. Hemen (kalibrasyondan hemen sonra)
    2. 2. dakika
    3. 5. dakika
    4. Öne / arkaya eğilerek
    5. Sağa / sola kayarak

Her turda kalibrasyon noktalarından farklı, rastgele 10 hedef gösterilir. Her hedefte nokta
kayar, göz oturana kadar beklenir, sonra 1 saniye boyunca o anki modelin tahmini ve ham
ölçümler kaydedilir. Bakış imleci gizlidir: kullanıcı imleci kovalamasın, hedefe baksın.
Turlar arasında uygulama normal kullanılabilir; sıradaki tur hazır olunca ses çalar.
Kayıtlar kalibrasyon kaydıyla aynı klasöre, aynı kalibrasyon kimliğiyle yazılır.
"""

import math
import time
from typing import List, Optional

import pygame

from core.validation import (PROTOCOL, SAMPLE_COLUMNS, random_targets, round_error, sample_row,
                             save_log)
from screens.base import Point, Screen
from ui import theme
from ui.widgets import draw_text_center

MOVE_SECONDS = 0.6
SETTLE_SECONDS = 0.6     # göz hedefe otursun diye kayıt öncesi bekleme
RECORD_SECONDS = 1.0
MIN_SAMPLES = 8
BRIEF_SECONDS = 4.0      # tur veya bölüm başında talimatı okuma süresi
RESULT_SECONDS = 6.0


class ValidationScreen(Screen):
    """Test protokolünü yöneten ekran."""

    show_cursor = False
    show_pose_warning = False  # eğilme ve kayma turlarında duruş bilerek değiştiriliyor

    OVERVIEW = "overview"   # tur listesi ve geri sayım
    BRIEF = "brief"         # bölüm talimatı
    RUN = "run"             # hedefler gösteriliyor
    RESULT = "result"       # tur sonucu

    def __init__(self, app) -> None:
        """Protokol ilerlemesini tutan değişkenleri hazırlar."""
        super().__init__(app)
        self.calibration_id: Optional[str] = None
        self.results: dict = {}          # tur anahtarı -> hata özeti
        self.state = self.OVERVIEW
        self.round_index = 0
        self.targets: List[Point] = []
        self.target_segments: List[int] = []
        self.rows: List[List[list]] = []
        self.target_index = 0
        self.phase_time = 0.0
        self.last_result: Optional[dict] = None
        self.last_predictions: List[Optional[Point]] = []
        self._last_frame_id = -1
        self._announced: set = set()

    # ------------------------------------------------------------------ protokol durumu

    def _sync_calibration(self) -> None:
        """Yeni bir kalibrasyon yapıldıysa protokolü baştan başlatır."""
        if self.app.calibration_id != self.calibration_id:
            self.calibration_id = self.app.calibration_id
            self.results = {}
            self._announced = set()
            self.state = self.OVERVIEW

    def _elapsed(self) -> float:
        """Kalibrasyon bittikten sonra geçen süre (saniye)."""
        return time.monotonic() - self.app.calibration_finished_at

    def _next_round(self) -> Optional[int]:
        """Sıradaki yapılmamış turun numarası (hepsi bittiyse None)."""
        for i, test_round in enumerate(PROTOCOL):
            if test_round.key not in self.results:
                return i
        return None

    def _seconds_until_ready(self, index: int) -> float:
        """Turun başlayabilmesine kalan süre (hazırsa 0)."""
        return max(0.0, PROTOCOL[index].start_minute * 60 - self._elapsed())

    def on_enter(self, **kwargs) -> None:
        """Ekran açılınca kalibrasyon değişti mi kontrol eder, tur listesini gösterir."""
        super().on_enter(**kwargs)
        self._sync_calibration()
        # Yarıda bırakılan tur geçersizdir; ekrana dönülünce listeden yeniden başlanır.
        self.state = self.OVERVIEW

    def handle_event(self, event: pygame.event.Event) -> None:
        """Boşluk: sıradaki turu başlat veya sonuçtan listeye dön."""
        if event.type != pygame.KEYDOWN or event.key != pygame.K_SPACE:
            return
        if self.state == self.RESULT:
            self.state = self.OVERVIEW
        elif self.state == self.OVERVIEW:
            index = self._next_round()
            if index is not None and self._seconds_until_ready(index) == 0 and not self.app.mouse_mode:
                self._start_round(index)

    def _start_round(self, index: int) -> None:
        """Turun hedeflerini üretir ve ilk bölümün talimatını gösterir."""
        width, height = self.app.screen_size
        avoid = [point for point, _ in self.app.screens["calibration"].points]
        test_round = PROTOCOL[index]
        self.round_index = index
        self.targets = random_targets(test_round.target_count, width, height, avoid)
        self.target_segments = [i for i, seg in enumerate(test_round.segments) for _ in range(seg.count)]
        self.rows = [[] for _ in self.targets]
        self.target_index = 0
        self._begin_brief()

    def _begin_brief(self) -> None:
        """Bölüm talimatını gösterme aşamasına geçer."""
        self.state = self.BRIEF
        self.phase_time = 0.0

    # ------------------------------------------------------------------ güncelleme

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Duruma göre talimat süresini, hedef kaydını veya sonuç süresini ilerletir."""
        self._sync_calibration()
        if self.state == self.BRIEF:
            self.phase_time += dt
            if self.phase_time >= BRIEF_SECONDS:
                self.state = self.RUN
                self.phase_time = 0.0
        elif self.state == self.RUN:
            self._update_run(dt)
        elif self.state == self.RESULT:
            self.phase_time += dt
            if self.phase_time >= RESULT_SECONDS:
                self.state = self.OVERVIEW

    def _update_run(self, dt: float) -> None:
        """Hedefi kaydırır, bekler, kaydeder; bitince sonraki hedefe veya bölüme geçer."""
        if not self.app.face_visible:
            return  # yüz yokken süre durur
        self.phase_time += dt
        if self.phase_time >= MOVE_SECONDS + SETTLE_SECONDS:
            self._record_sample()
        if self.phase_time < MOVE_SECONDS + SETTLE_SECONDS + RECORD_SECONDS:
            return
        if len(self.rows[self.target_index]) < MIN_SAMPLES:
            self.phase_time = MOVE_SECONDS + SETTLE_SECONDS  # göz kırpma vb.: biraz daha kaydet
            return

        self.target_index += 1
        self.phase_time = 0.0
        if self.target_index >= len(self.targets):
            self._finish_round()
        elif self.target_segments[self.target_index] != self.target_segments[self.target_index - 1]:
            self._begin_brief()  # yeni duruş bölümü: önce talimat

    def _record_sample(self) -> None:
        """Yeni bir kare geldiyse hedef, tahmin ve ham ölçümleri bir satır olarak saklar."""
        sample = self.app.eye_tracker.latest_sample()
        if sample is None or sample.frame_id == self._last_frame_id:
            return
        self._last_frame_id = sample.frame_id
        if not (sample.face_found and sample.eyes_open and sample.model_input is not None):
            return
        prediction = self.app.gaze_tracker.mapper.predict(sample.model_input)
        target = self.targets[self.target_index]
        seconds = sample.timestamp - self.app.calibration_finished_at
        self.rows[self.target_index].append(
            sample_row(sample, seconds, target, prediction, self.app.gaze_point))

    def _finish_round(self) -> None:
        """Turun hatasını hesaplar, kaydı yazar ve sonucu gösterir."""
        test_round = PROTOCOL[self.round_index]
        self.last_predictions = [self._median_prediction(rows) for rows in self.rows]
        self.last_result = round_error(self.targets, self.last_predictions)
        self.results[test_round.key] = self.last_result
        log = {
            "kalibrasyon_kimligi": self.calibration_id,
            "tur": test_round.key,
            "tur_adi": test_round.title,
            "tarih": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ekran": list(self.app.screen_size),
            "model": self.app.gaze_tracker.mapper.name,
            "ozet": self.last_result,
            "sutunlar": SAMPLE_COLUMNS,
            "hedefler": [
                {"hedef": list(target), "bolum": segment,
                 "talimat": test_round.segments[segment].instruction, "ornekler": rows}
                for target, segment, rows in zip(self.targets, self.target_segments, self.rows)
            ],
        }
        save_log(self.app.settings.calibration_log_dir, f"dogrulama_{test_round.key}", log)
        self.state = self.RESULT
        self.phase_time = 0.0

    @staticmethod
    def _median_prediction(rows: List[list]) -> Optional[Point]:
        """Bir hedefteki tahminlerin medyanı (tek tek kare titremesini ayıklar)."""
        xs = sorted(r[3] for r in rows if r[3] is not None)
        ys = sorted(r[4] for r in rows if r[4] is not None)
        if not xs or not ys:
            return None
        return xs[len(xs) // 2], ys[len(ys) // 2]

    def tick_background(self, now: float) -> None:
        """Başka ekrandayken de sıradaki tur hazır olunca ses ve mesajla haber verir."""
        if self.app.calibration_id is None or self.app.calibration_id != self.calibration_id:
            return
        index = self._next_round()
        if index is None or index in self._announced or index == 0:
            return
        if self._seconds_until_ready(index) == 0:
            self._announced.add(index)
            self.app.sound.play()
            if self.app.current is not self:  # test ekranındaysa liste zaten "hazır" diyor
                self.app.show_toast(f"Doğruluk testi: \"{PROTOCOL[index].title}\" turu hazır (V)")

    # ------------------------------------------------------------------ çizim

    def draw(self, surface: pygame.Surface) -> None:
        """Duruma göre tur listesini, talimatı, hedefi veya sonucu çizer."""
        surface.fill(theme.BACKGROUND)
        if self.state == self.OVERVIEW:
            self._draw_overview(surface)
        elif self.state == self.BRIEF:
            self._draw_brief(surface)
        elif self.state == self.RUN:
            self._draw_run(surface)
        else:
            self._draw_result(surface)

    def _draw_overview(self, surface: pygame.Surface) -> None:
        """Protokoldeki turları, durumlarını ve ne yapılacağını listeler."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        draw_text_center(surface, "Doğruluk testi", fonts.title, theme.INK, (width // 2, int(height * 0.10)))
        elapsed = self._elapsed()
        draw_text_center(surface, f"Kalibrasyondan bu yana {int(elapsed // 60)}:{int(elapsed % 60):02d}",
                         fonts.body, theme.INK_SOFT, (width // 2, int(height * 0.10) + fonts.px(70)))

        next_index = self._next_round()
        left = int(width * 0.22)
        y = int(height * 0.28)
        for i, test_round in enumerate(PROTOCOL):
            result = self.results.get(test_round.key)
            if result:
                status = (f"tamamlandı  ·  ortalama {result['ortalama']:.0f} px  "
                          f"(yatay {result['yatay']:.0f}, dikey {result['dikey']:.0f})")
                color = theme.ACCENT
            elif i == next_index:
                wait = self._seconds_until_ready(i)
                status = "hazır  ·  Boşluk ile başlat" if wait == 0 else \
                    f"{int(wait // 60)}:{int(wait % 60):02d} sonra hazır"
                color = theme.INK if wait == 0 else theme.INK_SOFT
            else:
                status, color = "sırada", theme.INK_SOFT
            surface.blit(fonts.button.render(f"{i + 1}. {test_round.title}", True, theme.INK), (left, y))
            surface.blit(fonts.body.render(status, True, color), (left + int(width * 0.24), y))
            y += fonts.px(66)

        if self.app.mouse_mode:
            hint = "Fare modu açıkken test yapılamaz (T ile kapatın)."
        elif next_index is None:
            hint = "Bütün turlar bitti. Kayıtlar kalibrasyon_kayitlari klasöründe."
        else:
            hint = "Turlar arasında uygulamayı normal kullanabilirsiniz; tur hazır olunca ses çalar, V ile dönün."
        draw_text_center(surface, hint, fonts.small, theme.INK_SOFT, (width // 2, int(height * 0.80)))
        draw_text_center(surface, "Boşluk: turu başlat    M: menü    C: yeniden kalibre et (testi sıfırlar)",
                         fonts.small, theme.INK_SOFT, (width // 2, int(height * 0.80) + fonts.px(40)))

    def _draw_brief(self, surface: pygame.Surface) -> None:
        """Bölümün duruş talimatını ve başlamaya kalan süreyi gösterir."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        test_round = PROTOCOL[self.round_index]
        segment = self.target_segments[self.target_index]
        draw_text_center(surface, f"{self.round_index + 1}. tur: {test_round.title}", fonts.heading,
                         theme.INK, (width // 2, int(height * 0.38)))
        draw_text_center(surface, test_round.segments[segment].instruction, fonts.body_large,
                         theme.ACCENT, (width // 2, int(height * 0.50)))
        remaining = math.ceil(max(0.0, BRIEF_SECONDS - self.phase_time))
        draw_text_center(surface, f"Noktalar {remaining} sn sonra başlıyor. İmleç bu testte gizli.",
                         fonts.body, theme.INK_SOFT, (width // 2, int(height * 0.60)))

    def _draw_run(self, surface: pygame.Surface) -> None:
        """Hedef noktayı kalibrasyondaki gibi kayarak ve küçülerek çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        test_round = PROTOCOL[self.round_index]
        segment = self.target_segments[self.target_index]
        info = f"{test_round.title}  ·  Nokta {self.target_index + 1} / {len(self.targets)}"
        draw_text_center(surface, info, fonts.small, theme.INK_SOFT, (width // 2, fonts.px(30)))
        if len(test_round.segments) > 1:
            draw_text_center(surface, test_round.segments[segment].instruction, fonts.small,
                             theme.ACCENT, (width // 2, fonts.px(64)))

        target = self.targets[self.target_index]
        start = self.targets[self.target_index - 1] if self.target_index > 0 else target
        if self.phase_time < MOVE_SECONDS:
            t = 1 - (1 - self.phase_time / MOVE_SECONDS) ** 3
            position = (start[0] + (target[0] - start[0]) * t, start[1] + (target[1] - start[1]) * t)
        else:
            position = target
        record_start = MOVE_SECONDS + SETTLE_SECONDS
        if self.phase_time < record_start:
            outer = fonts.px(32)
        else:
            outer = int(fonts.px(32) - fonts.px(18) * min(1.0, (self.phase_time - record_start) / RECORD_SECONDS))
        center = (int(position[0]), int(position[1]))
        pygame.draw.circle(surface, theme.ACCENT_SOFT, center, outer)
        pygame.draw.circle(surface, theme.ACCENT, center, max(fonts.px(9), outer // 2))
        pygame.draw.circle(surface, theme.SURFACE, center, fonts.px(3))

    def _draw_result(self, surface: pygame.Surface) -> None:
        """Tur sonucunu: hedefler (halka), tahminler (nokta) ve özet hatayı gösterir."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        for target, predicted in zip(self.targets, self.last_predictions):
            if predicted is None:
                continue
            t = (int(target[0]), int(target[1]))
            p = (int(predicted[0]), int(predicted[1]))
            pygame.draw.line(surface, theme.BORDER, t, p, 2)
            pygame.draw.circle(surface, theme.INK, t, fonts.px(12), 2)
            pygame.draw.circle(surface, theme.ACCENT, p, fonts.px(8))
        result = self.last_result
        text = "Bu turda yeterli veri toplanamadı." if result is None else \
            (f"{PROTOCOL[self.round_index].title}: ortalama {result['ortalama']:.0f} px, "
             f"medyan {result['medyan']:.0f} px (yatay {result['yatay']:.0f}, dikey {result['dikey']:.0f})")
        draw_text_center(surface, text, fonts.body, theme.INK, (width // 2, fonts.px(40)))
        draw_text_center(surface, "Halka: hedef  ·  Nokta: tahmin  ·  Boşluk: devam", fonts.small,
                         theme.INK_SOFT, (width // 2, height - fonts.px(40)))
