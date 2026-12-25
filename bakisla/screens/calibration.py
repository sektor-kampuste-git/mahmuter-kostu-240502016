"""Kalibrasyon ekranı: 9 eğitim noktası + baş hareketi bölümü + 4 kontrol noktası.

Sıra:
1. 3x3 ızgara (9 nokta): modeli eğitmek için. Her noktada nokta kayar, göz otursun diye
   beklenir, sonra nokta küçülürken örnek toplanır.
2. Baş hareketi (ortadaki nokta, 2 bölüm): kullanıcı noktadan gözünü ayırmadan başını önce
   sağa-sola, sonra yukarı-aşağı yavaşça çevirir. Hedef sabit olduğu için bu veri, baş
   dönünce gözün ne kadar ters döndüğünü modele öğretir. Bu bölüm olmadan model başın
   etkisini öğrenemiyordu ve kullanıcı başını çevirince imleç uçuyordu.
   Noktanın altında (dikeyde yanında) bir gösterge başın o anki yönünü gösterir. Baş bir uçtaki
   halkanın yakınında durdukça halka dolar, iki halka da dolunca bölüm biter. Baş 14°'yi geçerse
   uyarı çıkar: 15°'den fazla dönülen kareler eğitimde atılır (core/gaze_mapper.py) ve kayıtlarda
   kullanıcı başını ±40° çevirdiği için ölçümlerin beşte dördü boşa gitmişti.
3. 4 kontrol noktası: ızgaranın arasında; modelin görmediği yerlerde hatayı ölçmek için.

Her bölüm üç aşamadan geçer (BRIEF -> COUNTDOWN -> RUN): önce ne yapılacağı yazı ve canlandırmayla
anlatılır ve kullanıcı hazır olduğunu bildirene kadar beklenir (Boşluk ya da gözleri 2 sn kapatmak),
sonra noktanın yanında 3-2-1 sayılır, en son ölçüm başlar. A tuşu kalan anlatımları atlar.

İstenirse önceki kalibrasyonlar da eğitime katılır (BAKISLA_CALIBRATION_HISTORY, varsayılan 0);
ayrıntı core/gaze_mapper.py'de.
"""

import json
import math
import time
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import pygame

from core.calibration_store import load_recent
from core.gaze_mapper import CalibrationPoint, CalibrationResult, fit_calibration, HEAD_MOTION_MIN_STD, HEAD_MOTION_RANGE
from core.pose_monitor import reference_from_samples
from core.validation import CALIBRATION_EXTRA_COLUMNS, calibration_extra_row
from screens.base import Point, Screen
from screens.intro import READY_HINT
from ui import theme
from ui.demos import draw_head_demo, draw_points_demo
from ui.widgets import draw_ring, draw_text_center

MOVE_SECONDS = 0.6
SETTLE_SECONDS = 0.45
COLLECT_SECONDS = 1.1
HEAD_MOTION_SECONDS = 5.0       # baş bölümü en az bu kadar sürer (iki uca ulaşılsa da)
HEAD_MOTION_MAX_SECONDS = 20.0  # halkalar dolmasa da bu süreden sonra devam edilir
HEAD_GOAL_DEGREES = {"head_lr": 10.0, "head_ud": 8.0}  # göstergedeki uç işaretleri
HEAD_LIMIT_DEGREES = math.degrees(HEAD_MOTION_RANGE) - 1.0  # bundan fazlasında uyarı çıkar
HEAD_NEAR_GOAL = 0.6            # hedef açının bu katından sonrası halkayı doldurur
HEAD_SIDE_FRAMES = 8            # bir halkayı dolduran kare sayısı (~0.5 sn)
HEAD_GAUGE_DEGREES = 20.0       # göstergenin bir ucu kaç dereceye karşılık gelir
MIN_SAMPLES_PER_POINT = 10
MIN_SAMPLES_HEAD_MOTION = 40
RESULT_SECONDS = 6.0
# Noktalar ekran kenarına yakın: köşedeki butonlar (Menü, sayfa çevirme) kalibre edilen
# alanın içinde kalsın, model oraları tahmin ederken alanın dışına taşmasın.
GRID_X = (0.05, 0.5, 0.95)
GRID_Y = (0.06, 0.5, 0.94)
CHECK_X = (0.29, 0.71)
CHECK_Y = (0.30, 0.70)

COUNTDOWN_SECONDS = 3.0         # "hazırım"dan sonra gözün noktayı bulması için

GRID, HEAD_LR, HEAD_UD, CHECK = "grid", "head_lr", "head_ud", "check"
SECTIONS = (GRID, HEAD_LR, HEAD_UD, CHECK)
BRIEF, COUNTDOWN, RUN = "brief", "countdown", "run"
# Bölüm -> (başlık, yapılacaklar)
BRIEFINGS = {
    GRID: ("Noktayı gözünüzle izleyin", (
        "Ekranda sırayla 9 nokta belirecek.",
        "Her noktaya, yer değiştirene kadar bakın.",
        "Başınız sabit kalsın, yalnızca gözünüz hareket etsin.")),
    HEAD_LR: ("Başınızı sağa ve sola çevirin", (
        "Gözünüz hep ortadaki noktada kalsın.",
        "Başınızı yavaşça bir yana, sonra öbür yana çevirin.",
        "Az çevirin: kırmızıya geçmeden iki halkayı da doldurun.")),
    HEAD_UD: ("Başınızı kaldırın ve eğin", (
        "Gözünüz yine ortadaki noktada kalsın.",
        "Başınızı yavaşça yukarı kaldırın, sonra aşağı eğin.",
        "Az oynatın: kırmızıya geçmeden iki halkayı da doldurun.")),
    CHECK: ("Son adım: 4 kontrol noktası", (
        "Başınızı düz tutun, ilk adımdaki gibi yalnızca gözünüzle bakın.",
        "Programın ne kadar doğru tahmin ettiği bu noktalarla ölçülür.")),
}
HEAD_INSTRUCTIONS = {
    HEAD_LR: "Gözünüz noktada kalsın, başınızı yavaşça sağa ve sola çevirin.",
    HEAD_UD: "Gözünüz noktada kalsın, başınızı yavaşça kaldırıp eğin.",
}


def _relative(timestamp: Optional[float], reference: float) -> Optional[float]:
    """Saat değerini, kalibrasyon bitişine göre saniyeye çevirir (öncesi negatif)."""
    return None if timestamp is None else round(timestamp - reference, 3)


def calibration_points(width: int, height: int) -> List[Tuple[Tuple[float, float], str]]:
    """(nokta, tür) listesi: 3x3 ızgara, ortada 2 baş hareketi bölümü, sonra 4 kontrol noktası."""
    grid = [((width * x, height * y), GRID) for y in GRID_Y for x in GRID_X]
    center = (width * 0.5, height * 0.5)
    head = [(center, HEAD_LR), (center, HEAD_UD)]
    checks = [((width * x, height * y), CHECK) for y in CHECK_Y for x in CHECK_X]
    return grid + head + checks


class CalibrationScreen(Screen):
    """Kalibrasyonu yöneten ekran."""

    requires_gaze = False
    show_cursor = False

    def __init__(self, app) -> None:
        """Durum değişkenlerini oluşturur."""
        super().__init__(app)
        self.points: List[Tuple[Tuple[float, float], str]] = []
        self.samples: List[List[np.ndarray]] = []
        self.extras: List[List[list]] = []  # analiz için ek ölçümler (modele girmez)
        self.index = 0
        self.phase_time = 0.0
        self.finished = False
        self.result: Optional[CalibrationResult] = None
        self.result_text = ""
        self.result_note = ""
        self.stage = BRIEF
        self.stage_time = 0.0
        self.guided = True  # False: anlatımlar atlanır, yalnızca 3-2-1 sayılır
        self._last_frame_id = -1
        self._head_reference: Optional[np.ndarray] = None  # ızgaradaki ortanca baş açısı (yaw, pitch)
        self._head_offset = 0.0                            # baş bölümünde o anki sapma (derece, ekran yönünde)
        self._head_too_far = False                         # baş, ölçümün işe yaradığı sınırı geçti mi
        self._head_frames = {-1: 0, 1: 0}                  # iki uçta toplanan işe yarar kare sayısı

    def on_enter(self, **kwargs) -> None:
        """Kalibrasyonu baştan başlatır."""
        super().on_enter(**kwargs)
        width, height = self.app.screen_size
        self.points = calibration_points(width, height)
        self.samples = [[] for _ in self.points]
        self.extras = [[] for _ in self.points]
        self.index = 0
        self.phase_time = 0.0
        self.finished = False
        self.result = None
        self.result_text = ""
        self.result_note = ""
        self._last_frame_id = -1
        self._head_reference = None
        self._head_offset = 0.0
        self._head_too_far = False
        self._head_frames = {-1: 0, 1: 0}
        self.guided = True
        self._start_section()

    # ------------------------------------------------------------------ anlatım ve geri sayım

    def _start_section(self) -> None:
        """Yeni bölümün anlatımını (anlatımlar atlandıysa doğrudan geri sayımını) açar."""
        self._set_stage(BRIEF if self.guided else COUNTDOWN)

    def _set_stage(self, stage: str) -> None:
        """Bölümün aşamasını değiştirir."""
        self.stage = stage
        self.stage_time = 0.0
        if stage != BRIEF:
            self.phase_time = MOVE_SECONDS  # nokta kaymadan yerinde durur; göz onu geri sayımda bulur

    def _confirm(self) -> bool:
        """Kullanıcı hazır: anlatımdan geri sayıma geçer."""
        if self.finished or self.stage != BRIEF or not self.app.face_visible:
            return False
        self._set_stage(COUNTDOWN)
        return True

    def on_eyes_closed(self) -> bool:
        """Gözleri 2 saniye kapatmak "hazırım" demektir; elleri dolu olan da ilerleyebilsin."""
        return self._confirm()

    def handle_event(self, event: pygame.event.Event) -> None:
        """Boşluk: hazırım / sonuç ekranını geç. A: kalan anlatımları atla."""
        if event.type != pygame.KEYDOWN:
            return
        if event.key == pygame.K_SPACE:
            if self.finished:
                self.phase_time = RESULT_SECONDS
            else:
                self._confirm()
        elif event.key == pygame.K_a and not self.finished and self.stage == BRIEF:
            self.guided = False
            self._confirm()

    def _kind(self) -> str:
        """Şu anki noktanın türü (ızgara, baş hareketi, kontrol)."""
        return self.points[self.index][1]

    def _collect_seconds(self) -> float:
        """Bu noktada en az kaç saniye örnek toplanacağı."""
        return HEAD_MOTION_SECONDS if self._kind() in HEAD_INSTRUCTIONS else COLLECT_SECONDS

    def _collection_done(self) -> bool:
        """Bu noktadaki toplama bitti mi? Baş bölümünde iki halka da dolmuş olmalı (ya da süre doldu)."""
        collect_time = self.phase_time - MOVE_SECONDS - SETTLE_SECONDS
        if self._kind() not in HEAD_INSTRUCTIONS:
            return collect_time >= COLLECT_SECONDS
        if collect_time >= HEAD_MOTION_MAX_SECONDS:
            return True
        return collect_time >= HEAD_MOTION_SECONDS and self._head_done

    @property
    def _head_done(self) -> bool:
        """Baş bölümünde iki uçtan da yeterli ölçüm alındı mı?"""
        return min(self._head_frames.values()) >= HEAD_SIDE_FRAMES

    def _update_head_gauge(self) -> None:
        """Baş bölümünde başın ızgaradaki duruşa göre sapmasını (derece) günceller; fazla dönüşü işaretler.

        Ekran yönünde işaretlenir: baş ekranın sağına dönünce (yaw azalır) ve yukarı kalkınca
        (pitch artar) gösterge de o yöne gider.
        """
        kind = self._kind()
        if kind not in HEAD_INSTRUCTIONS:
            return
        if self._head_reference is None:
            rows = [row for (_, k), samples in zip(self.points, self.samples) if k == GRID for row in samples]
            if not rows:
                return
            self._head_reference = np.median(np.asarray(rows)[:, 2:4], axis=0)
            self._head_frames = {-1: 0, 1: 0}
        sample = self.app.eye_tracker.latest_sample()
        if sample is None or sample.head is None:
            return
        yaw, pitch = np.degrees(np.asarray(sample.head[:2]) - self._head_reference)
        self._head_offset = float(-yaw if kind == HEAD_LR else pitch)
        self._head_too_far = max(abs(yaw), abs(pitch)) > HEAD_LIMIT_DEGREES

    def _count_head_frame(self) -> None:
        """Kaydedilen kare bir ucun yakınında ve sınırın içindeyse o ucun halkasını doldurur."""
        near = HEAD_NEAR_GOAL * HEAD_GOAL_DEGREES[self._kind()]
        if not self._head_too_far and abs(self._head_offset) >= near:
            self._head_frames[1 if self._head_offset > 0 else -1] += 1

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Zamanı ilerletir, kayıt aşamasındaysa örnekleri toplar."""
        if self.finished:
            self.phase_time += dt
            if self.phase_time >= RESULT_SECONDS:
                if self.result is not None:
                    self.app.go_to("menu")
                else:
                    self.on_enter()
            return

        if self.stage == BRIEF:  # canlandırma sürer, kullanıcı hazır olana kadar ölçüm başlamaz
            self.stage_time += dt
            return

        # Yüz görünmüyorsa süreyi durdur; kullanıcı geri gelince devam eder.
        if not self.app.face_visible:
            return

        if self.stage == COUNTDOWN:
            self.stage_time += dt
            if self.stage_time >= COUNTDOWN_SECONDS:
                self._set_stage(RUN)
            return

        self.phase_time += dt
        self._update_head_gauge()
        if self.phase_time >= MOVE_SECONDS + SETTLE_SECONDS:
            self._collect_sample()

        if self._collection_done():
            needed = MIN_SAMPLES_HEAD_MOTION if self._kind() in HEAD_INSTRUCTIONS else MIN_SAMPLES_PER_POINT
            if len(self.samples[self.index]) < needed:
                # Yeterli örnek yoksa (ör. göz kırpma) bu noktada biraz daha kal.
                self.phase_time = MOVE_SECONDS + SETTLE_SECONDS + self._collect_seconds() - 0.5
                return
            finished_kind = self._kind()
            self.index += 1
            self.phase_time = 0.0
            self._head_reference = None
            if self.index >= len(self.points):
                self._finish()
            elif self._kind() != finished_kind:
                self._start_section()

    def _collect_sample(self) -> None:
        """Yeni bir kamera karesi geldiyse ve göz açıksa göz + baş bilgisini kaydeder."""
        sample = self.app.eye_tracker.latest_sample()
        if sample is None or sample.frame_id == self._last_frame_id:
            return
        self._last_frame_id = sample.frame_id
        if sample.face_found and sample.eyes_open and sample.model_input is not None:
            self.samples[self.index].append(sample.model_input.copy())
            # Zaman şimdilik saat değeri; kalibrasyon bitince bitişe göre saniyeye çevrilir.
            self.extras[self.index].append(calibration_extra_row(sample, sample.timestamp))
            if self._kind() in HEAD_INSTRUCTIONS:
                self._count_head_frame()

    def _finish(self) -> None:
        """Modeli seçip eğitir, sonucu hazırlar ve kaydı dosyaya yazar."""
        points = [CalibrationPoint(target, np.array(samples), kind == CHECK, kind in HEAD_INSTRUCTIONS)
                  for (target, kind), samples in zip(self.points, self.samples)]
        settings = self.app.settings
        history = load_recent(settings.calibration_log_dir, self.app.screen_size,
                              settings.calibration_history)
        geometry = self.app.screen_geometry if settings.geometric_model else None
        self.result = fit_calibration(points, history, geometry)
        self.finished = True
        self.phase_time = 0.0
        finished_at = time.monotonic()
        # Kimlik: bu kalibrasyonun ve ona bağlı doğrulama turlarının ortak adı.
        calibration_id = time.strftime("%Y%m%d_%H%M%S")

        if self.result is None:
            self.result_text = "Kalibrasyon başarısız oldu, yeniden başlıyor..."
        else:
            self.app.gaze_tracker.set_mapper(self.result.mapper)
            self.app.gaze_tracker.pose.set_reference(self._pose_reference())
            self.app.calibration_id = calibration_id
            self.app.calibration_finished_at = finished_at
            self.result_text = self._quality_text(self.result.error_px)
            self.result_note = self._model_note(self.result)
        self._save_log(points, calibration_id, finished_at)

    def _pose_reference(self):
        """Izgara noktaları sırasındaki ortalama baş duruşu: duruş uyarısının referansı.

        Baş hareketi bölümü bilerek farklı duruşlar içerdiği için dahil edilmez.
        """
        eye_column = CALIBRATION_EXTRA_COLUMNS.index("goz_arasi_px")
        rows, eyes = [], []
        for (_, kind), samples, extras in zip(self.points, self.samples, self.extras):
            if kind == GRID:
                rows.extend(samples)
                eyes.extend(row[eye_column] for row in extras)
        return reference_from_samples(rows, eyes)

    def _quality_text(self, error: Optional[float]) -> str:
        """Ölçülen hatayı kullanıcıya anlaşılır bir cümleye çevirir."""
        if error is None:
            return "Kalibrasyon tamamlandı."
        width = self.app.screen_size[0]
        if error < width * 0.06:
            quality = "iyi"
        elif error < width * 0.11:
            quality = "orta"
        else:
            quality = "zayıf, C ile tekrar deneyebilirsiniz"
        return f"Kalibrasyon tamamlandı. Ortalama sapma: {error:.0f} px ({quality})"

    @staticmethod
    def _model_note(result: CalibrationResult) -> str:
        """Modelin nelerden kurulduğunu kısa bir satırla anlatır."""
        note = f"Model: {result.mapper.name}"
        if result.history_sessions:
            note += f"  ·  önceki {result.history_sessions} kalibrasyon da kullanıldı"
        if result.head_motion_std_deg < np.degrees(HEAD_MOTION_MIN_STD):
            note += "  ·  baş hareketi yetersizdi, baş terimi kullanılmadı"
        return note

    def _save_log(self, points: List[CalibrationPoint], calibration_id: str, finished_at: float) -> None:
        """Ham kalibrasyon verisini sonradan incelemek için JSON olarak kaydeder.

        "ornekler" model girdisidir (8 sütun, eski biçimle aynı). "ek_ornekler" analiz için
        baş duruşu, uzaklık, parlaklık ve FPS bilgisini tutar; eski kayıtlarda bu alan yoktur.
        "bas_hareketi" baş hareketi bölümünün örneklerini işaretler; eski kayıtlarda yoktur.
        """
        folder: Optional[Path] = self.app.settings.calibration_log_dir
        if folder is None:
            return
        log = {
            "kimlik": calibration_id,
            "tarih": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ekran": list(self.app.screen_size),
            "secilen_model": self.result.mapper.name if self.result else None,
            "hata_px": self.result.error_px if self.result else None,
            "model_hatalari": self.result.model_errors if self.result else {},
            "gecmis_kalibrasyon_sayisi": self.result.history_sessions if self.result else 0,
            "bas_hareketi_std_derece": self.result.head_motion_std_deg if self.result else None,
            "ek_sutunlar": CALIBRATION_EXTRA_COLUMNS,
            "noktalar": [
                {"hedef": list(p.target), "kontrol": p.is_validation, "bas_hareketi": p.head_motion,
                 "ornekler": np.round(p.samples, 5).tolist(),
                 "ek_ornekler": [[_relative(row[0], finished_at)] + row[1:] for row in extra]}
                for p, extra in zip(points, self.extras)
            ],
        }
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"kalibrasyon_{calibration_id}.json"
            path.write_text(json.dumps(log, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            print(f"[kalibrasyon] Kayıt yazılamadı: {exc}")

    # ------------------------------------------------------------------ çizim

    def draw(self, surface: pygame.Surface) -> None:
        """Hedef noktayı, ilerleme yazısını veya sonucu çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        surface.fill(theme.BACKGROUND)

        if self.finished:
            self._draw_result(surface)
            return
        if self.stage == BRIEF:
            self._draw_briefing(surface)
            return

        kind = self._kind()
        if kind == CHECK:
            title = "Kontrol noktaları: doğruluk ölçülüyor"
            progress = f"Kontrol {self.index - 10} / 4"
        elif kind in HEAD_INSTRUCTIONS:
            title = HEAD_INSTRUCTIONS[kind]
            progress = f"Baş hareketi {1 if kind == HEAD_LR else 2} / 2"
        else:
            title = "Noktaya bakın, başınızı mümkün olduğunca sabit tutun."
            progress = f"Nokta {self.index + 1} / 9"
        center_y = int(height * 0.30)
        color = theme.ACCENT if kind in HEAD_INSTRUCTIONS else theme.INK_SOFT
        font = fonts.body_large if kind in HEAD_INSTRUCTIONS else fonts.body
        draw_text_center(surface, title, font, color, (width // 2, center_y))
        draw_text_center(surface, f"{progress}   ·   Göz kırpmanız sorun değil", fonts.small,
                         theme.INK_SOFT, (width // 2, center_y + fonts.px(50)))
        if self.stage == COUNTDOWN:
            self._draw_countdown(surface)
            return
        self._draw_target(surface)
        if kind in HEAD_INSTRUCTIONS and self.phase_time >= MOVE_SECONDS:
            self._draw_head_gauge(surface, kind)

    def _draw_briefing(self, surface: pygame.Surface) -> None:
        """Bölüm başlamadan önce: kaçıncı adım, ne yapılacak, canlandırma ve nasıl devam edileceği."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        kind = self._kind()
        title, lines = BRIEFINGS[kind]
        draw_text_center(surface, f"Adım {SECTIONS.index(kind) + 1} / {len(SECTIONS)}", fonts.body, theme.INK_SOFT,
                         (width // 2, int(height * 0.09)))
        draw_text_center(surface, title, fonts.title, theme.INK, (width // 2, int(height * 0.16)))

        area = pygame.Rect(0, 0, int(width * 0.6), int(height * 0.30))
        area.midtop = (width // 2, int(height * 0.24))
        if kind in HEAD_INSTRUCTIONS:
            draw_head_demo(surface, area, kind == HEAD_LR, self.stage_time, fonts)
        else:
            xs, ys = (GRID_X, GRID_Y) if kind == GRID else (CHECK_X, CHECK_Y)
            draw_points_demo(surface, area, [(x, y) for y in ys for x in xs], self.stage_time, fonts)

        text_width = max(fonts.body_large.size(line)[0] for line in lines)
        left = (width - text_width - fonts.px(60)) // 2
        y = int(height * 0.60)
        for number, line in enumerate(lines, start=1):
            surface.blit(fonts.body_large.render(f"{number}", True, theme.ACCENT), (left, y))
            surface.blit(fonts.body_large.render(line, True, theme.INK), (left + fonts.px(60), y))
            y += fonts.px(68)

        if self.app.face_visible:
            text, color = READY_HINT, theme.ACCENT
        else:
            text, color = "Yüzünüz görünmüyor. Kameranın karşısına geçin.", theme.WARNING
        draw_text_center(surface, text, fonts.button, color, (width // 2, int(height * 0.88)))
        draw_text_center(surface, "A: anlatımları atla    Q: çıkış", fonts.small, theme.INK_SOFT,
                         (width // 2, int(height * 0.88) + fonts.px(48)))

    def _draw_countdown(self, surface: pygame.Surface) -> None:
        """İlk noktayı ve yanında 3-2-1 sayacını çizer; göz ölçüm başlamadan noktayı bulur."""
        fonts = self.app.fonts
        x, y = self.points[self.index][0]
        remaining = max(0.0, COUNTDOWN_SECONDS - self.stage_time)
        self._draw_target(surface)
        draw_ring(surface, (x, y), fonts.px(54), fonts.px(6), remaining / COUNTDOWN_SECONDS, theme.ACCENT)
        side = 1 if x <= surface.get_width() / 2 else -1  # sayı ekranın içine doğru yazılır
        label = "Buraya bakın" if self.app.face_visible else "Yüzünüz görünmüyor"
        image = fonts.heading.render(f"{label}  {math.ceil(remaining)}", True, theme.INK)
        rect = image.get_rect(midleft=(int(x + fonts.px(80)), int(y)))
        if side < 0:
            rect.midright = (int(x - fonts.px(80)), int(y))
        surface.blit(image, rect)

    def _draw_result(self, surface: pygame.Surface) -> None:
        """Sonuç cümlesini ve kontrol noktalarında hedef/tahmin karşılaştırmasını çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        ok = self.result is not None
        color = theme.ACCENT if ok else theme.WARNING
        draw_text_center(surface, self.result_text, fonts.body_large, color, (width // 2, height // 2))
        if not ok:
            return

        for target, predicted in self.result.checks:
            target_i = (int(target[0]), int(target[1]))
            predicted_i = (int(predicted[0]), int(predicted[1]))
            pygame.draw.line(surface, theme.BORDER, target_i, predicted_i, 2)
            pygame.draw.circle(surface, theme.INK, target_i, fonts.px(14), 2)
            pygame.draw.circle(surface, theme.ACCENT, predicted_i, fonts.px(9))

        lines = ["Halka: bakmanız istenen yer   ·   Dolu nokta: programın tahmini",
                 self.result_note,
                 "Boşluk: devam   ·   V: doğruluk testi"]
        y = height // 2 + fonts.px(64)
        for line in lines:
            draw_text_center(surface, line, fonts.small, theme.INK_SOFT, (width // 2, y))
            y += fonts.px(34)

    def _draw_head_gauge(self, surface: pygame.Surface, kind: str) -> None:
        """Baş bölümünde başın yönünü gösteren çizgi: iki uçta dolan halkalar, dışında kırmızı bölge.

        Sağa-sola bölümünde çizgi noktanın altında yataydır, yukarı-aşağı bölümünde noktanın
        sağında dikeydir. Baş kırmızı bölgeye geçince ne yapılacağı yazılır.
        """
        fonts = self.app.fonts
        cx, cy = (int(v) for v in self.points[self.index][0])
        horizontal = kind == HEAD_LR
        half = fonts.px(260 if horizontal else 115)  # dikey çizgi talimat yazısına değmesin
        goal = HEAD_GOAL_DEGREES[kind] / HEAD_GAUGE_DEGREES * half
        offset = float(np.clip(self._head_offset / HEAD_GAUGE_DEGREES, -1.0, 1.0)) * half

        def at(t: float) -> Tuple[int, int]:
            """Çizgi üzerindeki konum (t: merkezden piksel, ekran yönünde)."""
            return (cx + int(t), cy + fonts.px(110)) if horizontal else (cx + fonts.px(130), cy - int(t))

        limit = HEAD_LIMIT_DEGREES / HEAD_GAUGE_DEGREES * half
        pygame.draw.line(surface, theme.BORDER, at(-limit), at(limit), fonts.px(4))
        for side in (-1, 1):
            pygame.draw.line(surface, theme.WARNING, at(side * limit), at(side * half), fonts.px(6))
            filled = min(1.0, self._head_frames[side] / HEAD_SIDE_FRAMES)
            pygame.draw.circle(surface, theme.ACCENT if filled >= 1 else theme.SURFACE, at(side * goal), fonts.px(16))
            draw_ring(surface, at(side * goal), fonts.px(18), fonts.px(5), filled, theme.ACCENT, theme.ACCENT_SOFT)
        pygame.draw.circle(surface, theme.WARNING if self._head_too_far else theme.INK, at(offset),
                           fonts.px(14 if self._head_too_far else 9))
        text_at = (cx, cy + fonts.px(175) if horizontal else cy + half + fonts.px(50))
        if self._head_done:
            draw_text_center(surface, "Tamam, noktaya bakmaya devam edin", fonts.body, theme.ACCENT, text_at)
        elif self._head_too_far:
            draw_text_center(surface, "Fazla oldu, başınızı biraz geri getirin", fonts.heading, theme.WARNING, text_at)

    def _draw_target(self, surface: pygame.Surface) -> None:
        """Hedef noktayı hareket, bekleme ve kayıt aşamasına göre çizer."""
        fonts = self.app.fonts
        target = self.points[self.index][0]
        start = self.points[self.index - 1][0] if self.index > 0 else target

        if self.phase_time < MOVE_SECONDS:
            # Yumuşak geçiş: başta hızlı, sonda yavaş.
            t = self.phase_time / MOVE_SECONDS
            t = 1 - (1 - t) ** 3
            position = (start[0] + (target[0] - start[0]) * t, start[1] + (target[1] - start[1]) * t)
        else:
            position = target

        collect_start = MOVE_SECONDS + SETTLE_SECONDS
        if self.phase_time < collect_start:
            outer = fonts.px(36)
        else:
            t = min(1.0, (self.phase_time - collect_start) / self._collect_seconds())
            outer = int(fonts.px(36) - fonts.px(22) * t)

        # Hafif nabız efekti, gözün odaklanmasını kolaylaştırır.
        pulse = 1 + 0.06 * math.sin(self.phase_time * 10)
        center = (int(position[0]), int(position[1]))
        pygame.draw.circle(surface, theme.ACCENT_SOFT, center, int(outer * pulse))
        pygame.draw.circle(surface, theme.ACCENT, center, max(fonts.px(10), outer // 2))
        pygame.draw.circle(surface, theme.SURFACE, center, fonts.px(3))
