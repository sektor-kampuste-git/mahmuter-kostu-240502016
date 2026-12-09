"""Kalibrasyon ekranı: 9 eğitim noktası + baş hareketi bölümü + 4 kontrol noktası.

Sıra:
1. 3x3 ızgara (9 nokta): modeli eğitmek için. Her noktada nokta kayar, göz otursun diye
   beklenir, sonra nokta küçülürken örnek toplanır.
2. Baş hareketi (ortadaki nokta, 2 bölüm): kullanıcı noktadan gözünü ayırmadan başını önce
   sağa-sola, sonra yukarı-aşağı yavaşça çevirir. Hedef sabit olduğu için bu veri, baş
   dönünce gözün ne kadar ters döndüğünü modele öğretir. Bu bölüm olmadan model başın
   etkisini öğrenemiyordu ve kullanıcı başını çevirince imleç uçuyordu.
3. 4 kontrol noktası: ızgaranın arasında; modelin görmediği yerlerde hatayı ölçmek için.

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
from core.gaze_mapper import CalibrationPoint, CalibrationResult, fit_calibration, HEAD_MOTION_MIN_STD
from core.pose_monitor import reference_from_samples
from core.validation import CALIBRATION_EXTRA_COLUMNS, calibration_extra_row
from screens.base import Point, Screen
from ui import theme
from ui.widgets import draw_text_center

MOVE_SECONDS = 0.6
SETTLE_SECONDS = 0.45
COLLECT_SECONDS = 1.1
HEAD_MOTION_SECONDS = 5.0
MIN_SAMPLES_PER_POINT = 10
MIN_SAMPLES_HEAD_MOTION = 40
RESULT_SECONDS = 6.0
# Noktalar ekran kenarına yakın: köşedeki butonlar (Menü, sayfa çevirme) kalibre edilen
# alanın içinde kalsın, model oraları tahmin ederken alanın dışına taşmasın.
GRID_X = (0.05, 0.5, 0.95)
GRID_Y = (0.06, 0.5, 0.94)
CHECK_X = (0.29, 0.71)
CHECK_Y = (0.30, 0.70)

GRID, HEAD_LR, HEAD_UD, CHECK = "grid", "head_lr", "head_ud", "check"
HEAD_INSTRUCTIONS = {
    HEAD_LR: "Noktadan gözünüzü ayırmadan başınızı yavaşça sağa ve sola çevirin.",
    HEAD_UD: "Noktadan gözünüzü ayırmadan başınızı yavaşça yukarı ve aşağı eğin.",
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
        self._last_frame_id = -1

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

    def handle_event(self, event: pygame.event.Event) -> None:
        """Sonuç ekranında Boşluk ile beklemeden menüye geçilir."""
        if self.finished and event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE:
            self.phase_time = RESULT_SECONDS

    def _kind(self) -> str:
        """Şu anki noktanın türü (ızgara, baş hareketi, kontrol)."""
        return self.points[self.index][1]

    def _collect_seconds(self) -> float:
        """Bu noktada kaç saniye örnek toplanacağı."""
        return HEAD_MOTION_SECONDS if self._kind() in HEAD_INSTRUCTIONS else COLLECT_SECONDS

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

        # Yüz görünmüyorsa süreyi durdur; kullanıcı geri gelince devam eder.
        if not self.app.face_visible:
            return

        self.phase_time += dt
        if self.phase_time >= MOVE_SECONDS + SETTLE_SECONDS:
            self._collect_sample()

        if self.phase_time >= MOVE_SECONDS + SETTLE_SECONDS + self._collect_seconds():
            needed = MIN_SAMPLES_HEAD_MOTION if self._kind() in HEAD_INSTRUCTIONS else MIN_SAMPLES_PER_POINT
            if len(self.samples[self.index]) < needed:
                # Yeterli örnek yoksa (ör. göz kırpma) bu noktada biraz daha kal.
                self.phase_time = MOVE_SECONDS + SETTLE_SECONDS + self._collect_seconds() - 0.5
                return
            self.index += 1
            self.phase_time = 0.0
            if self.index >= len(self.points):
                self._finish()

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

    def _finish(self) -> None:
        """Modeli seçip eğitir, sonucu hazırlar ve kaydı dosyaya yazar."""
        points = [CalibrationPoint(target, np.array(samples), kind == CHECK, kind in HEAD_INSTRUCTIONS)
                  for (target, kind), samples in zip(self.points, self.samples)]
        settings = self.app.settings
        history = load_recent(settings.calibration_log_dir, self.app.screen_size,
                              settings.calibration_history)
        self.result = fit_calibration(points, history)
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
        self._draw_target(surface)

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
