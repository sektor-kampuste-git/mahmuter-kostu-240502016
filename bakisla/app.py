"""Uygulama çekirdeği: pencere, ana döngü, ekran geçişleri, klavye kısayolları ve tercihler."""

import ctypes
import sys
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import pygame

from config import BASE_DIR, Settings
from core.camera import Camera
from core.eye_tracker import EyeTracker
from core.gaze_mapper import GazeMapper
from core.gaze_tracker import GazeTracker
from core.preferences import CURSOR_SCALE, TRACKING_ALPHA, load_preferences, save_preferences
from core.smoothing import GazeSmoother
from screens.base import Screen
from screens.calibration import CalibrationScreen
from screens.intro import IntroScreen
from screens.menu import MenuScreen
from screens.quick_fix import QuickFixScreen
from screens.reading import ReadingScreen
from screens.recipe import RecipeScreen
from screens.settings import SettingsScreen
from screens.sheet_music import SheetMusicScreen
from screens.validation import ValidationScreen
from ui import theme
from ui.sound import Beeper
from ui.theme import Fonts
from ui.widgets import GazeButton, draw_banner, draw_gaze_cursor, draw_pose_banner

FPS = 60
DWELL_STEP = 0.25
TOAST_SECONDS = 2.0
FADE_SECONDS = 0.25          # ekran değişince yeni ekran bu sürede belirir
LEARN_MAX_AREA = 0.06        # ekranın %6'sından büyük butonlardan kayma öğrenilmez
PREFERENCES_FILE = BASE_DIR / "kullanici_ayarlari.json"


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
        """Pencereyi açar, tercihleri yükler, göz takibini başlatır ve ekranları oluşturur."""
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

        self.prefs = load_preferences(PREFERENCES_FILE, default_dwell=settings.dwell_seconds)
        self.apply_preferences()
        # Bir buton bakarak seçilince kayma düzeltmesi bundan öğrenir (core/drift.py).
        GazeButton.selection_listener = self._on_gaze_selection

        self.running = True
        self.mouse_mode = False
        self.face_visible = False
        self.gaze_point: Optional[Tuple[float, float]] = None
        # Son başarılı kalibrasyonun kimliği ve bitiş anı (doğrulama turları buna bağlanır).
        self.calibration_id: Optional[str] = None
        self.calibration_finished_at = 0.0
        self._toast_text = ""
        self._toast_started = -100.0
        self._screen_started = 0.0

        self.screens: Dict[str, Screen] = {
            "intro": IntroScreen(self),
            "calibration": CalibrationScreen(self),
            "menu": MenuScreen(self),
            "recipe": RecipeScreen(self),
            "sheet": SheetMusicScreen(self),
            "reading": ReadingScreen(self),
            "validation": ValidationScreen(self),
            "settings": SettingsScreen(self),
            "quick_fix": QuickFixScreen(self),
        }
        self.current: Screen = self.screens["intro"]
        self.current_name = "intro"
        self.current.on_enter()

    # ------------------------------------------------------------------ tercihler ve araçlar

    def apply_preferences(self, save: bool = False) -> None:
        """Tercihleri uygulamaya yansıtır (tema, seçim süresi, imleç hareketi, ses)."""
        prefs = self.prefs
        theme.apply_theme(prefs.theme)
        self.settings.dwell_seconds = prefs.dwell_seconds
        self.gaze_tracker.smoother.alpha = TRACKING_ALPHA.get(prefs.tracking, self.settings.smoothing)
        self.sound.enabled = prefs.sound
        if save:
            save_preferences(PREFERENCES_FILE, prefs)

    def run_tool(self, action: str) -> None:
        """Menü ve Ayarlar ekranındaki araç butonlarının işini yapar."""
        if action == "settings":
            self.go_to("settings")
        elif action == "quick_fix":
            self.start_quick_fix()
        elif action == "calibrate":
            self.start_calibration()
        elif action == "validation":
            if self.calibration_id is None:
                self.show_toast("Doğruluk testi için önce kalibrasyon yapılmalı.")
            else:
                self.go_to("validation")

    def start_quick_fix(self) -> None:
        """Hızlı düzelt ekranını açar; bitince kullanıcı kaldığı ekrana döner."""
        if self.mouse_mode or not self.gaze_tracker.mapper.is_ready:
            self.show_toast("Hızlı düzelt için bakışla kullanım ve kalibrasyon gerekli.")
            return
        back = self.current_name if self.current_name not in ("quick_fix", "settings", "intro") else "menu"
        self.go_to("quick_fix", return_to=back)

    def _on_gaze_selection(self, button: GazeButton) -> None:
        """Bakarak seçim olunca: kullanıcı büyük olasılıkla butonun ortasına bakıyordu, kaymayı düzelt."""
        if self.mouse_mode or not self.prefs.learn_from_selection or not self.gaze_tracker.mapper.is_ready:
            return
        width, height = self.screen_size
        if button.rect.width * button.rect.height > LEARN_MAX_AREA * width * height:
            return  # büyük kutunun herhangi bir yerine bakılmış olabilir
        self.gaze_tracker.learn_from_selection(button.rect.center)

    # ------------------------------------------------------------------ ekranlar

    @property
    def has_gaze_input(self) -> bool:
        """Bakışla seçim yapılabilir mi? (kalibrasyon yapıldıysa veya fare modundaysa)"""
        return self.mouse_mode or self.gaze_tracker.mapper.is_ready

    def go_to(self, name: str, **kwargs) -> None:
        """Verilen isimdeki ekrana geçer. Kalibrasyon yoksa açılış ekranına yönlendirir."""
        if self.screens[name].requires_gaze and not self.has_gaze_input:
            name = "intro"
        self.current = self.screens[name]
        self.current_name = name
        self._screen_started = time.monotonic()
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
        self._toast_started = time.monotonic()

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
        if event.type == pygame.DROPFILE:
            self._open_dropped_file(Path(event.file))
            return
        if event.type != pygame.KEYDOWN:
            self.current.handle_event(event)
            return

        key = event.key
        if key in (pygame.K_q, pygame.K_ESCAPE):
            self.running = False
        elif key == pygame.K_c:
            self.start_calibration()
        elif key == pygame.K_r:
            self.start_quick_fix()
        elif key == pygame.K_m:
            if self.has_gaze_input:
                self.go_to("menu")
            else:
                self.show_toast("Önce kalibrasyon yapılmalı.")
        elif key == pygame.K_t:
            self._toggle_mouse_mode()
        elif key == pygame.K_v:
            self.run_tool("validation")
        elif key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS, pygame.K_MINUS, pygame.K_KP_MINUS):
            step = -DWELL_STEP if key in (pygame.K_MINUS, pygame.K_KP_MINUS) else DWELL_STEP
            self.settings.change_dwell(step)
            self.prefs.dwell_seconds = self.settings.dwell_seconds
            self.apply_preferences(save=True)
            self.show_toast(f"Seçim süresi: {self.settings.dwell_seconds:g} sn")
        else:
            self.current.handle_event(event)

    def _open_dropped_file(self, path: Path) -> None:
        """Pencereye bırakılan belgeyi Okuma Asistanı'nda açar."""
        error = self.screens["reading"].open_path(path)
        if error:
            self.show_toast(error)
            return
        if not self.has_gaze_input:
            self.show_toast("Belge yüklendi. Okumaya başlamak için önce kalibrasyon yapın.")
        self.go_to("reading", keep=True)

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

    # ------------------------------------------------------------------ çizim

    def _draw(self) -> None:
        """Aktif ekranı ve üstüne uyarı, imleç, bilgi mesajı ve geçiş efektini çizer."""
        self.current.draw(self.surface)
        self._draw_warnings()

        if (self.prefs.show_cursor and self.current.show_cursor and self.face_visible
                and self.gaze_point is not None):
            draw_gaze_cursor(self.surface, self.gaze_point, self.fonts, self.current.max_progress(),
                             scale=CURSOR_SCALE.get(self.prefs.cursor_size, 1.0))

        width, height = self.screen_size
        if self.mouse_mode:
            label = self.fonts.small.render("Fare modu", True, theme.WARNING)
            self.surface.blit(label, label.get_rect(bottomright=(width - self.fonts.px(20), height - self.fonts.px(16))))
        self._draw_toast()
        self._draw_fade()
        pygame.display.flip()

    def _draw_warnings(self) -> None:
        """Kamera hatası, yüz kaybı ve duruş uyarısını (gerekiyorsa) çizer."""
        if not self.current.requires_gaze or self.mouse_mode:
            return
        if self.eye_tracker.status in (EyeTracker.CAMERA_ERROR, EyeTracker.MODEL_ERROR):
            draw_banner(self.surface, self.eye_tracker.error_message, self.fonts)
        elif not self.face_visible:
            draw_banner(self.surface, "Yüzünüz algılanmıyor. Seçimler durduruldu.", self.fonts)
        else:
            pose = self.gaze_tracker.pose_state
            if pose is not None and pose.warn and self.prefs.pose_warning and self.current.show_pose_warning:
                draw_pose_banner(self.surface, f"{pose.hint}  ·  R: hızlı düzelt", pose.offset, self.fonts)

    def _draw_toast(self) -> None:
        """Bilgi mesajını aşağıdan kayarak gelen, sonra solan bir şerit olarak çizer."""
        age = time.monotonic() - self._toast_started
        if age > TOAST_SECONDS or not self._toast_text:
            return
        width, height = self.screen_size
        rise = min(1.0, age / 0.2)                              # ilk 0.2 sn: aşağıdan kayarak gel
        fade = min(1.0, (TOAST_SECONDS - age) / 0.4)            # son 0.4 sn: sol
        image = self.fonts.body.render(self._toast_text, True, theme.INK)
        box = image.get_rect().inflate(self.fonts.px(48), self.fonts.px(22))
        box.midbottom = (width // 2, height - self.fonts.px(30) + int((1 - rise) * self.fonts.px(40)))
        layer = pygame.Surface(box.size, pygame.SRCALPHA)
        pygame.draw.rect(layer, (*theme.SURFACE, 235), layer.get_rect(), border_radius=self.fonts.px(14))
        pygame.draw.rect(layer, (*theme.BORDER, 255), layer.get_rect(), width=2, border_radius=self.fonts.px(14))
        layer.blit(image, image.get_rect(center=layer.get_rect().center))
        layer.set_alpha(int(255 * fade))
        self.surface.blit(layer, box)

    def _draw_fade(self) -> None:
        """Ekran değişince yeni ekranı zemin renginden yumuşakça belirtir."""
        progress = (time.monotonic() - self._screen_started) / FADE_SECONDS
        if progress >= 1.0:
            return
        veil = pygame.Surface(self.screen_size)
        veil.fill(theme.BACKGROUND)
        veil.set_alpha(int(255 * (1.0 - progress)))
        self.surface.blit(veil, (0, 0))
