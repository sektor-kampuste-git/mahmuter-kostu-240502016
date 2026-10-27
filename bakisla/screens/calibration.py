"""Kalibrasyon ekranı: 9 eğitim noktası + 4 kontrol noktası.

Her nokta için:
1. Nokta önceki konumdan yenisine kayar (göz takip etsin diye).
2. Kısa bir bekleme: gözün noktaya oturması için ilk anlar kaydedilmez.
3. Kayıt: nokta küçülürken iris ve baş bilgisi toplanır.

İlk 9 nokta (3x3 ızgara) modeli eğitmek içindir. Son 4 nokta ızgaranın arasındadır
ve modeli sınamak için kullanılır: model bu noktaları hiç görmeden tahmin eder,
böylece gerçek hatayı ölçeriz. En iyi model seçildikten sonra 13 noktanın
hepsiyle yeniden eğitilir.
"""

import json
import math
import time
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import pygame

from core.gaze_mapper import CalibrationPoint, CalibrationResult, fit_calibration
from screens.base import Point, Screen
from ui import theme
from ui.widgets import draw_text_center

MOVE_SECONDS = 0.6
SETTLE_SECONDS = 0.45
COLLECT_SECONDS = 1.1
MIN_SAMPLES_PER_POINT = 10
RESULT_SECONDS = 5.0
# Noktalar ekran kenarına yakın: köşedeki butonlar (Menü, sayfa çevirme) kalibre edilen
# alanın içinde kalsın, model oraları tahmin ederken alanın dışına taşmasın.
GRID_X = (0.05, 0.5, 0.95)
GRID_Y = (0.06, 0.5, 0.94)
CHECK_X = (0.29, 0.71)
CHECK_Y = (0.30, 0.70)


def calibration_points(width: int, height: int) -> List[Tuple[Tuple[float, float], bool]]:
    """(nokta, kontrol noktası mı) listesi üretir: önce 3x3 ızgara, sonra 4 kontrol noktası."""
    grid = [((width * x, height * y), False) for y in GRID_Y for x in GRID_X]
    checks = [((width * x, height * y), True) for y in CHECK_Y for x in CHECK_X]
    return grid + checks


class CalibrationScreen(Screen):
    """Kalibrasyonu yöneten ekran."""

    requires_gaze = False
    show_cursor = False

    def __init__(self, app) -> None:
        """Durum değişkenlerini oluşturur."""
        super().__init__(app)
        self.points: List[Tuple[Tuple[float, float], bool]] = []
        self.samples: List[List[np.ndarray]] = []
        self.index = 0
        self.phase_time = 0.0
        self.finished = False
        self.result: Optional[CalibrationResult] = None
        self.result_text = ""
        self._last_frame_id = -1

    def on_enter(self, **kwargs) -> None:
        """Kalibrasyonu baştan başlatır."""
        super().on_enter(**kwargs)
        width, height = self.app.screen_size
        self.points = calibration_points(width, height)
        self.samples = [[] for _ in self.points]
        self.index = 0
        self.phase_time = 0.0
        self.finished = False
        self.result = None
        self.result_text = ""
        self._last_frame_id = -1

    def handle_event(self, event: pygame.event.Event) -> None:
        """Sonuç ekranında Boşluk ile beklemeden menüye geçilir."""
        if self.finished and event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE:
            self.phase_time = RESULT_SECONDS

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

        if self.phase_time >= MOVE_SECONDS + SETTLE_SECONDS + COLLECT_SECONDS:
            if len(self.samples[self.index]) < MIN_SAMPLES_PER_POINT:
                # Yeterli örnek yoksa (ör. göz kırpma) bu noktada biraz daha kal.
                self.phase_time = MOVE_SECONDS + SETTLE_SECONDS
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

    def _finish(self) -> None:
        """Modeli seçip eğitir, sonucu hazırlar ve kaydı dosyaya yazar."""
        points = [CalibrationPoint(target, np.array(samples), is_check)
                  for (target, is_check), samples in zip(self.points, self.samples)]
        self.result = fit_calibration(points)
        self.finished = True
        self.phase_time = 0.0

        if self.result is None:
            self.result_text = "Kalibrasyon başarısız oldu, yeniden başlıyor..."
        else:
            self.app.gaze_tracker.set_mapper(self.result.mapper)
            self.result_text = self._quality_text(self.result.error_px)
        self._save_log(points)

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

    def _save_log(self, points: List[CalibrationPoint]) -> None:
        """Ham kalibrasyon verisini sonradan incelemek için JSON olarak kaydeder."""
        folder: Optional[Path] = self.app.settings.calibration_log_dir
        if folder is None:
            return
        log = {
            "tarih": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ekran": list(self.app.screen_size),
            "secilen_model": self.result.mapper.name if self.result else None,
            "hata_px": self.result.error_px if self.result else None,
            "model_hatalari": self.result.model_errors if self.result else {},
            "noktalar": [
                {"hedef": list(p.target), "kontrol": p.is_validation,
                 "ornekler": np.round(p.samples, 5).tolist()}
                for p in points
            ],
        }
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / time.strftime("kalibrasyon_%Y%m%d_%H%M%S.json")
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

        is_check = self.points[self.index][1]
        if is_check:
            title = "Kontrol noktaları: doğruluk ölçülüyor"
            progress = f"Kontrol {self.index - 8} / 4"
        else:
            title = "Noktaya bakın, başınızı mümkün olduğunca sabit tutun."
            progress = f"Nokta {self.index + 1} / 9"
        center_y = int(height * 0.30)
        draw_text_center(surface, title, fonts.body, theme.INK_SOFT, (width // 2, center_y))
        draw_text_center(surface, f"{progress}   ·   Göz kırpmanız sorun değil", fonts.small,
                         theme.INK_SOFT, (width // 2, center_y + fonts.px(44)))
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
                 f"Seçilen model: {self.result.mapper.name}   ·   Boşluk: devam"]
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
            t = min(1.0, (self.phase_time - collect_start) / COLLECT_SECONDS)
            outer = int(fonts.px(36) - fonts.px(22) * t)

        # Hafif nabız efekti, gözün odaklanmasını kolaylaştırır.
        pulse = 1 + 0.06 * math.sin(self.phase_time * 10)
        center = (int(position[0]), int(position[1]))
        pygame.draw.circle(surface, theme.ACCENT_SOFT, center, int(outer * pulse))
        pygame.draw.circle(surface, theme.ACCENT, center, max(fonts.px(10), outer // 2))
        pygame.draw.circle(surface, theme.SURFACE, center, fonts.px(3))
