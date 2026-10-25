"""Kalibrasyon ekranı: 3x3 = 9 noktayı sırayla gösterip iris verisi toplar.

Her nokta için:
1. Nokta önceki konumdan yenisine kayar (göz takip etsin diye).
2. Kısa bir bekleme: gözün noktaya oturması için ilk anlar kaydedilmez.
3. Kayıt: nokta küçülürken iris konumları toplanır.
Tüm noktalar bitince her noktanın örneklerinin medyanı alınır ve
GazeMapper ile polinom regresyon yapılır.
"""

import math
from typing import List, Optional, Tuple

import numpy as np
import pygame

from core.gaze_mapper import GazeMapper, leave_one_out_error
from screens.base import Point, Screen
from ui import theme
from ui.widgets import draw_text_center

MOVE_SECONDS = 0.7
SETTLE_SECONDS = 0.5
COLLECT_SECONDS = 1.3
MIN_SAMPLES_PER_POINT = 8
RESULT_SECONDS = 2.5
MARGIN_X = 0.08
MARGIN_Y = 0.10


def grid_points(width: int, height: int) -> List[Tuple[float, float]]:
    """Ekranda 3x3 kalibrasyon noktalarının koordinatlarını üretir."""
    xs = [width * MARGIN_X, width * 0.5, width * (1 - MARGIN_X)]
    ys = [height * MARGIN_Y, height * 0.5, height * (1 - MARGIN_Y)]
    return [(x, y) for y in ys for x in xs]


class CalibrationScreen(Screen):
    """9 noktalı kalibrasyonu yöneten ekran."""

    requires_gaze = False
    show_cursor = False

    def __init__(self, app) -> None:
        """Durum değişkenlerini oluşturur."""
        super().__init__(app)
        self.points: List[Tuple[float, float]] = []
        self.samples: List[List[np.ndarray]] = []
        self.index = 0
        self.phase_time = 0.0
        self.finished = False
        self.result_text = ""
        self.result_ok = False
        self._last_frame_id = -1

    def on_enter(self, **kwargs) -> None:
        """Kalibrasyonu baştan başlatır."""
        super().on_enter(**kwargs)
        width, height = self.app.screen_size
        self.points = grid_points(width, height)
        self.samples = [[] for _ in self.points]
        self.index = 0
        self.phase_time = 0.0
        self.finished = False
        self.result_text = ""
        self._last_frame_id = -1

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Zamanı ilerletir, kayıt aşamasındaysa iris örneklerini toplar."""
        if self.finished:
            self.phase_time += dt
            if self.phase_time >= RESULT_SECONDS:
                if self.result_ok:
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
        """Yeni bir kamera karesi geldiyse ve göz açıksa iris özelliğini kaydeder."""
        sample = self.app.eye_tracker.latest_sample()
        if sample is None or sample.frame_id == self._last_frame_id:
            return
        self._last_frame_id = sample.frame_id
        if sample.face_found and sample.eyes_open and sample.features is not None:
            self.samples[self.index].append(sample.features.copy())

    def _finish(self) -> None:
        """Toplanan verilerle eşlemeyi hesaplar ve sonucu hazırlar."""
        features, targets = [], []
        for point, point_samples in zip(self.points, self.samples):
            if len(point_samples) >= MIN_SAMPLES_PER_POINT:
                # Medyan, göz kırpma ve ani bakış kaymalarından etkilenmez.
                features.append(np.median(np.array(point_samples), axis=0))
                targets.append(point)

        ok = self.app.gaze_tracker.mapper.fit(features, targets)
        self.finished = True
        self.phase_time = 0.0
        self.result_ok = ok
        if not ok:
            self.result_text = "Kalibrasyon başarısız oldu, yeniden başlıyor..."
            return

        self.app.gaze_tracker.reset()
        error = leave_one_out_error(features, targets)
        if error is None:
            self.result_text = "Kalibrasyon tamamlandı."
            return
        if error < self.app.screen_size[0] * 0.06:
            quality = "iyi"
        elif error < self.app.screen_size[0] * 0.12:
            quality = "orta"
        else:
            quality = "zayıf (C ile tekrar deneyebilirsiniz)"
        self.result_text = f"Kalibrasyon tamamlandı. Tahmini sapma: {error:.0f} px, kalite: {quality}"

    def draw(self, surface: pygame.Surface) -> None:
        """Hedef noktayı, ilerleme yazısını veya sonucu çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        surface.fill(theme.BACKGROUND)

        if self.finished:
            color = theme.ACCENT if self.result_ok else theme.WARNING
            draw_text_center(surface, self.result_text, fonts.body_large, color, (width // 2, height // 2))
            return

        draw_text_center(surface, "Noktaya bakın, başınızı sabit tutun.", fonts.body,
                         theme.INK_SOFT, (width // 2, int(height * 0.30)))
        draw_text_center(surface, f"Nokta {self.index + 1} / {len(self.points)}", fonts.small,
                         theme.INK_SOFT, (width // 2, int(height * 0.30) + fonts.px(44)))
        self._draw_target(surface)

    def _draw_target(self, surface: pygame.Surface) -> None:
        """Hedef noktayı hareket, bekleme ve kayıt aşamasına göre çizer."""
        fonts = self.app.fonts
        target = self.points[self.index]
        start = self.points[self.index - 1] if self.index > 0 else target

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
