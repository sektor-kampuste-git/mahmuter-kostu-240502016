"""Uygulama çekirdeği: pencere, ana döngü, ekran geçişleri ve klavye kısayolları."""

import ctypes
import sys
import time
from typing import Dict, Optional, Tuple

import pygame

from config import Settings
from core.camera import Camera
from core.eye_tracker import EyeTracker
from core.gaze_mapper import GazeMapper
from core.gaze_tracker import GazeTracker
from core.smoothing import GazeSmoother
from screens.base import Screen
from screens.calibration import CalibrationScreen
from screens.intro import IntroScreen
from screens.menu import MenuScreen
from screens.placeholder import PlaceholderScreen
from screens.recipe import RecipeScreen
from screens.sheet_music import SheetMusicScreen
from ui import theme
from ui.sound import Beeper
from ui.theme import Fonts
from ui.widgets import draw_banner, draw_gaze_cursor, draw_text_center

FPS = 60
DWELL_STEP = 0.25
TOAST_SECONDS = 1.5


def enable_dpi_awareness() -> None:
    """Windows'ta ekran ölçeklendirmesi (%125, %150) varken tam çözünürlüğü kullanır."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


class App:
    """Bütün parçaları bir araya getiren ana uygulama sınıfı."""

    def __init__(self, settings: Settings) -> None:
        """Pencereyi açar, göz takibini başlatır ve ekranları oluşturur."""
        self.settings = settings
        enable_dpi_awareness()
        # Uyarı sesi için 16 bit, tek kanal ses ayarı (pygame.init'ten önce verilmeli).
        pygame.mixer.pre_init(44100, -16, 1, 512)
        pygame.init()
        pygame.display.set_caption("Bakışla")
        if settings.fullscreen:
            self.surface = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.surface = pygame.display.set_mode((settings.window_width, settings.window_height))
        self.screen_size: Tuple[int, int] = self.surface.get_size()
        self.fonts = Fonts(self.screen_size[1])
        self.sound = Beeper()

        camera = Camera(settings.camera_index, settings.camera_width, settings.camera_height)
        self.eye_tracker = EyeTracker(camera, settings.model_path)
        self.gaze_tracker = GazeTracker(self.eye_tracker, GazeMapper(),
                                        GazeSmoother(alpha=settings.smoothing), self.screen_size)
        self.eye_tracker.start()

        self.running = True
        self.mouse_mode = False
        self.face_visible = False
        self.gaze_point: Optional[Tuple[float, float]] = None
        self._toast_text = ""
        self._toast_until = 0.0

        self.screens: Dict[str, Screen] = {
            "intro": IntroScreen(self),
            "calibration": CalibrationScreen(self),
            "menu": MenuScreen(self),
            "recipe": RecipeScreen(self),
            "sheet": SheetMusicScreen(self),
            "reading": PlaceholderScreen(self, "Okuma Asistanı"),
        }
        self.current: Screen = self.screens["intro"]
        self.current.on_enter()

    @property
    def has_gaze_input(self) -> bool:
        """Bakışla seçim yapılabilir mi? (kalibrasyon yapıldıysa veya fare modundaysa)"""
        return self.mouse_mode or self.gaze_tracker.mapper.is_ready

    def go_to(self, name: str, **kwargs) -> None:
        """Verilen isimdeki ekrana geçer. Kalibrasyon yoksa açılış ekranına yönlendirir."""
        screen = self.screens[name]
        if screen.requires_gaze and not self.has_gaze_input:
            screen = self.screens["intro"]
        self.current = screen
        self.current.on_enter(**kwargs)

    def start_calibration(self) -> None:
        """Eski kalibrasyonu silip kalibrasyon ekranını açar."""
        if self.eye_tracker.status != EyeTracker.RUNNING:
            self.show_toast("Kamera çalışmadığı için kalibrasyon yapılamıyor.")
            return
        self.mouse_mode = False
        self.gaze_tracker.mapper.reset()
        self.gaze_tracker.reset()
        self.go_to("calibration")

    def show_toast(self, text: str) -> None:
        """Ekranın altında kısa süreli bilgi mesajı gösterir."""
        self._toast_text = text
        self._toast_until = time.monotonic() + TOAST_SECONDS

    def run(self) -> None:
        """Ana döngü: olayları işle, bakışı güncelle, ekranı çiz."""
        clock = pygame.time.Clock()
        try:
            while self.running:
                # Çok uzun kareler (ör. pencere sürüklenince) seçimi bir anda doldurmasın.
                dt = min(clock.tick(FPS) / 1000.0, 0.1)
                for event in pygame.event.get():
                    self._handle_event(event)
                self._update_gaze()
                self.current.update(dt, self.gaze_point if self.face_visible else None)
                now = time.monotonic()
                for screen in self.screens.values():
                    screen.tick_background(now)
                self._draw()
        finally:
            self.eye_tracker.stop()
            pygame.quit()

    def _handle_event(self, event: pygame.event.Event) -> None:
        """Genel kısayolları işler, diğer olayları aktif ekrana iletir."""
        if event.type == pygame.QUIT:
            self.running = False
            return
        if event.type != pygame.KEYDOWN:
            self.current.handle_event(event)
            return

        key = event.key
        if key in (pygame.K_q, pygame.K_ESCAPE):
            self.running = False
        elif key == pygame.K_c:
            self.start_calibration()
        elif key == pygame.K_m:
            if self.has_gaze_input:
                self.go_to("menu")
            else:
                self.show_toast("Önce kalibrasyon yapılmalı.")
        elif key == pygame.K_t:
            self._toggle_mouse_mode()
        elif key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.settings.change_dwell(DWELL_STEP)
            self.show_toast(f"Seçim süresi: {self.settings.dwell_seconds:.2f} sn")
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.settings.change_dwell(-DWELL_STEP)
            self.show_toast(f"Seçim süresi: {self.settings.dwell_seconds:.2f} sn")
        else:
            self.current.handle_event(event)

    def _toggle_mouse_mode(self) -> None:
        """Test için fareyi bakış yerine kullanmayı açar/kapatır."""
        self.mouse_mode = not self.mouse_mode
        if self.mouse_mode:
            self.show_toast("Fare modu açık: imleç bakış yerine geçer.")
            if not self.current.requires_gaze:
                self.go_to("menu")
        else:
            self.show_toast("Fare modu kapandı.")
            if not self.gaze_tracker.mapper.is_ready:
                self.go_to("intro")

    def _update_gaze(self) -> None:
        """Bu karedeki bakış noktasını ve yüz durumunu belirler."""
        state = self.gaze_tracker.update()
        if self.mouse_mode:
            self.gaze_point = pygame.mouse.get_pos()
            self.face_visible = True
        else:
            self.gaze_point = state.point
            self.face_visible = state.face_visible

    def _draw(self) -> None:
        """Aktif ekranı ve üstüne uyarı, imleç, bilgi mesajlarını çizer."""
        self.current.draw(self.surface)

        if self.current.requires_gaze and not self.mouse_mode:
            if self.eye_tracker.status in (EyeTracker.CAMERA_ERROR, EyeTracker.MODEL_ERROR):
                draw_banner(self.surface, self.eye_tracker.error_message, self.fonts)
            elif not self.face_visible:
                draw_banner(self.surface, "Yüzünüz algılanmıyor. Seçimler durduruldu.", self.fonts)

        if self.current.show_cursor and self.face_visible and self.gaze_point is not None:
            draw_gaze_cursor(self.surface, self.gaze_point, self.fonts, self.current.max_progress())

        width, height = self.screen_size
        if self.mouse_mode:
            label = self.fonts.small.render("Fare modu", True, theme.WARNING)
            self.surface.blit(label, label.get_rect(bottomright=(width - self.fonts.px(20), height - self.fonts.px(16))))
        if time.monotonic() < self._toast_until:
            draw_text_center(self.surface, self._toast_text, self.fonts.body, theme.INK,
                             (width // 2, height - self.fonts.px(60)))

        pygame.display.flip()
