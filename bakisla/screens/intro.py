"""Açılış ekranı: kamera önizlemesi, kısa talimatlar ve kalibrasyona geçiş."""

import math
from typing import Optional

import pygame

from core.eye_tracker import EyeTracker
from screens.base import Point, Screen
from ui import theme
from ui.widgets import draw_text_center, wrap_text

COUNTDOWN_SECONDS = 3.0

INSTRUCTIONS = [
    "Ekrandan yaklaşık 50-70 cm uzakta, kameranın tam karşısında oturun.",
    "Yüzünüz önden aydınlansın; arkanızda pencere veya parlak lamba olmasın.",
    "Kalibrasyonda beliren her noktaya başınızı oynatmadan, sadece gözünüzle bakın.",
]


class IntroScreen(Screen):
    """Yüz görününce geri sayım yapıp kalibrasyonu kendiliğinden başlatır."""

    requires_gaze = False
    show_cursor = False

    def __init__(self, app) -> None:
        """Geri sayım sayacını hazırlar."""
        super().__init__(app)
        self._face_time = 0.0

    def on_enter(self, **kwargs) -> None:
        """Ekran açılınca geri sayımı sıfırlar."""
        super().on_enter(**kwargs)
        self._face_time = 0.0

    def handle_event(self, event: pygame.event.Event) -> None:
        """Boşluk tuşu geri sayımı beklemeden kalibrasyonu başlatır."""
        if event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE:
            if self.app.eye_tracker.status == EyeTracker.RUNNING:
                self.app.start_calibration()

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Yüz kesintisiz görünüyorsa geri sayımı ilerletir."""
        tracker_ok = self.app.eye_tracker.status == EyeTracker.RUNNING
        if tracker_ok and self.app.face_visible:
            self._face_time += dt
            if self._face_time >= COUNTDOWN_SECONDS:
                self.app.start_calibration()
        else:
            self._face_time = 0.0

    def draw(self, surface: pygame.Surface) -> None:
        """Başlık, kamera önizlemesi, talimatlar ve durum yazısını çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        surface.fill(theme.BACKGROUND)

        draw_text_center(surface, "Bakışla", fonts.title, theme.INK, (width // 2, int(height * 0.12)))
        draw_text_center(surface, "Ellerinizi kullanmadan, sadece bakarak kontrol edin.",
                         fonts.body, theme.INK_SOFT, (width // 2, int(height * 0.12) + fonts.px(70)))

        preview_rect = self._draw_preview(surface)
        self._draw_instructions(surface, preview_rect)
        self._draw_status(surface)

    def _draw_preview(self, surface: pygame.Surface) -> pygame.Rect:
        """Kamera önizlemesini sol tarafa çizer; görüntü yoksa boş çerçeve çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        box = pygame.Rect(0, 0, int(width * 0.36), int(width * 0.27))
        box.midleft = (int(width * 0.08), int(height * 0.5))

        preview = self.app.eye_tracker.latest_preview()
        if preview is not None:
            image = pygame.image.frombuffer(preview.tobytes(), (preview.shape[1], preview.shape[0]), "RGB")
            image = pygame.transform.smoothscale(image, box.size)
            surface.blit(image, box)
        else:
            pygame.draw.rect(surface, theme.SURFACE, box)
            draw_text_center(surface, "Kamera bekleniyor...", fonts.body, theme.INK_SOFT, box.center)
        pygame.draw.rect(surface, theme.BORDER, box, width=2)
        return box

    def _draw_instructions(self, surface: pygame.Surface, preview_rect: pygame.Rect) -> None:
        """Numaralı kullanım talimatlarını önizlemenin sağına yazar."""
        fonts = self.app.fonts
        left = preview_rect.right + fonts.px(80)
        max_width = surface.get_width() - left - fonts.px(120)
        y = preview_rect.top
        for number, text in enumerate(INSTRUCTIONS, start=1):
            number_img = fonts.heading.render(f"{number}", True, theme.ACCENT)
            surface.blit(number_img, (left, y - fonts.px(6)))
            for line in wrap_text(text, fonts.body, max_width - fonts.px(60)):
                surface.blit(fonts.body.render(line, True, theme.INK), (left + fonts.px(60), y))
                y += fonts.body.get_linesize()
            y += fonts.px(36)

    def _draw_status(self, surface: pygame.Surface) -> None:
        """Alt kısma kamera/yüz durumunu ve geri sayımı yazar."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        tracker = self.app.eye_tracker
        center = (width // 2, int(height * 0.86))

        if tracker.status in (EyeTracker.CAMERA_ERROR, EyeTracker.MODEL_ERROR):
            draw_text_center(surface, tracker.error_message, fonts.body, theme.WARNING, center)
            hint = "Kamerayı kontrol edip programı yeniden başlatın.  T: fare ile dene   Q: çıkış"
            draw_text_center(surface, hint, fonts.small, theme.INK_SOFT, (center[0], center[1] + fonts.px(48)))
            return

        if tracker.status == EyeTracker.STARTING:
            text, color = "Kamera ve model hazırlanıyor...", theme.INK_SOFT
        elif not self.app.face_visible:
            text, color = "Yüzünüz görünmüyor. Kameranın karşısına geçin.", theme.WARNING
        else:
            remaining = math.ceil(max(0.0, COUNTDOWN_SECONDS - self._face_time))
            text, color = f"Yüzünüz algılandı. Kalibrasyon {remaining} sn içinde başlıyor.", theme.ACCENT
        draw_text_center(surface, text, fonts.body, color, center)
        hint = "Boşluk: hemen başla    T: fare modu (test)    Q: çıkış"
        draw_text_center(surface, hint, fonts.small, theme.INK_SOFT, (center[0], center[1] + fonts.px(48)))
