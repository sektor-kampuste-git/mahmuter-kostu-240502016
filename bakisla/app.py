"""Uygulama çekirdeği: pencere, ana döngü, ekran geçişleri, klavye kısayolları ve tercihler."""

import ctypes
import sys
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import pygame

from config import BASE_DIR, Settings
from core.camera import Camera
from core.eye_gestures import BLINK, PAUSE, SELECT
from core.eye_health import EyeHealth
from core.eye_tracker import EyeTracker
from core.gaze_mapper import GazeMapper
from core.gaze_tracker import GazeTracker
from core.preferences import CURSOR_SCALE, TRACKING_ALPHA, load_preferences, save_preferences
from core.screen_geometry import screen_geometry
from core.smoothing import GazeSmoother
from core.speech import Speaker
from screens.base import Screen
from screens.calibration import CalibrationScreen
from screens.eye_break import EyeBreakScreen
from screens.intro import IntroScreen
from screens.menu import MenuScreen
from screens.quick_fix import QuickFixScreen
from screens.reading import ReadingScreen
from screens.recipe import RecipeScreen
from screens.settings import SettingsScreen
from screens.sheet_music import SheetMusicScreen
from screens.speech_board import SpeechBoardScreen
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
AUTO_FIX_SCREENS = ("menu", "recipe", "sheet", "reading", "speech", "settings")  # dönünce düzeltilen ekranlar
RESUME_SECONDS = 1.5         # duraklatmadan çıkmak için "Devam et"e bakma süresi
AUTO_FIX_COOLDOWN = 20.0     # iki otomatik düzeltme arasında en az bu kadar saniye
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
        desktop_width = pygame.display.get_desktop_sizes()[0][0]
        self.screen_geometry = screen_geometry(self.screen_size, desktop_width, settings.screen_width_cm)
        self.fonts = Fonts(self.screen_size[1])
        self.sound = Beeper()
        self.speaker = Speaker()
        self.eye_health = EyeHealth(settings.break_minutes)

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
        self._toast_seconds = TOAST_SECONDS
        self._screen_started = 0.0
        self._last_auto_fix = -AUTO_FIX_COOLDOWN
        self._break_announced = False
        self._selecting_by_closure = False
        # Duraklatma: bakış okunmaya devam eder ama hiçbir ekrana iletilmez.
        self.paused = False
        self.resume_button = self._build_resume_button()

        self.screens: Dict[str, Screen] = {
            "intro": IntroScreen(self),
            "calibration": CalibrationScreen(self),
            "menu": MenuScreen(self),
            "recipe": RecipeScreen(self),
            "sheet": SheetMusicScreen(self),
            "reading": ReadingScreen(self),
            "speech": SpeechBoardScreen(self),
            "validation": ValidationScreen(self),
            "settings": SettingsScreen(self),
            "quick_fix": QuickFixScreen(self),
            "eye_break": EyeBreakScreen(self),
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
        self.speaker.enabled = prefs.sound  # "Sesli okuma" yalnızca Tarif Asistanı içindir
        if not self.speaker.enabled:
            self.speaker.stop()
        if save:
            save_preferences(PREFERENCES_FILE, prefs)

    def run_tool(self, action: str) -> None:
        """Menü ve Ayarlar ekranındaki araç butonlarının işini yapar."""
        if action == "settings":
            self.go_to("settings")
        elif action == "quick_fix":
            self.start_quick_fix()
        elif action == "eye_break":
            self.start_break()
        elif action == "calibrate":
            self.start_calibration()
        elif action == "validation":
            if self.calibration_id is None:
                self.show_toast("Doğruluk testi için önce kalibrasyon yapılmalı.")
            else:
                self.go_to("validation")

    def start_quick_fix(self, auto: bool = False) -> None:
        """Hızlı düzelt ekranını açar; bitince kullanıcı kaldığı ekrana döner.

        auto=True: kullanıcı başını çevirip döndüğü için uygulama kendisi açtı.
        """
        if self.mouse_mode or not self.gaze_tracker.mapper.is_ready:
            self.show_toast("Hızlı düzelt için bakışla kullanım ve kalibrasyon gerekli.")
            return
        back = self.current_name if self.current_name not in ("quick_fix", "settings", "intro") else "menu"
        if auto and self.current_name == "settings":
            back = "settings"
        self.go_to("quick_fix", return_to=back, auto=auto)

    def _check_return(self) -> None:
        """Kullanıcı uzun süre ekrandan uzaklaşıp döndüyse otomatik hızlı düzelt açar."""
        if not self.gaze_tracker.consume_return():
            return
        now = time.monotonic()
        if (self.mouse_mode or self.paused or not self.prefs.auto_fix or self.current_name not in AUTO_FIX_SCREENS
                or now - self._last_auto_fix < AUTO_FIX_COOLDOWN):
            return
        self._last_auto_fix = now
        self.start_quick_fix(auto=True)

    def _on_gaze_selection(self, button: GazeButton) -> None:
        """Bakarak seçim olunca: kullanıcı büyük olasılıkla butonun ortasına bakıyordu, kaymayı düzelt."""
        if self._selecting_by_closure:
            return  # göz kapatarak seçimde son ham ölçümler kapak yüzünden bozuktur
        if self.mouse_mode or not self.prefs.learn_from_selection or not self.gaze_tracker.mapper.is_ready:
            return
        width, height = self.screen_size
        if button.rect.width * button.rect.height > LEARN_MAX_AREA * width * height:
            return  # büyük kutunun herhangi bir yerine bakılmış olabilir
        self.gaze_tracker.learn_from_selection(button.rect.center)

    # ------------------------------------------------------------------ göz kapatma ve duraklatma

    def _build_resume_button(self) -> GazeButton:
        """Duraklatma sırasında ekranın alt ortasında görünen "Devam et" butonunu oluşturur."""
        width, height = self.screen_size
        rect = pygame.Rect(0, 0, self.fonts.px(620), self.fonts.px(130))
        rect.midbottom = (width // 2, height - self.fonts.px(24))
        button = GazeButton(rect, "Duraklatıldı · devam etmek için bakın", dwell_seconds=RESUME_SECONDS)
        button.caption = "ya da gözlerinizi 2 sn kapatın / P tuşu"
        button.warning = True
        button.extend_to_screen_edges(self.screen_size, self.fonts.px(60))
        return button

    def toggle_pause(self) -> None:
        """Bakışla seçimi durdurur veya sürdürür; içerik ekranda kalır."""
        if not self.paused and not self.current.requires_gaze:
            return
        self.paused = not self.paused
        self.resume_button.timer.disarm()
        for button in self.current.buttons:
            button.timer.disarm()  # devam eder etmez bakılan yer seçilmesin

    def _handle_gestures(self) -> Optional[Tuple[float, float]]:
        """Göz hareketlerini işler. Göz kapatarak bir buton seçildiyse seçilen noktayı döndürür."""
        selected = None
        gesture = self.gaze_tracker.consume_gesture()
        while gesture is not None:
            mode = self.prefs.eye_gestures
            allowed = self.current.allow_eye_gestures and not self.mouse_mode
            if gesture.kind == BLINK:
                self.eye_health.add_blink()
            elif gesture.kind == PAUSE and self.current.on_eyes_closed():
                self.sound.play_cue()
            elif gesture.kind == PAUSE and allowed and mode != "kapalı":
                self.toggle_pause()
                self.sound.play_cue()
            elif (gesture.kind == SELECT and allowed and mode == "seç ve duraklat" and not self.paused
                  and gesture.point is not None and self.current.select_at(gesture.point)):
                self.sound.play_cue()
                selected = gesture.point
            gesture = self.gaze_tracker.consume_gesture()
        return selected

    def _update_screen(self, dt: float) -> None:
        """Bakışı (duraklatma ve göz hareketlerini hesaba katarak) aktif ekrana iletir."""
        selected = self._handle_gestures()
        gaze = self.gaze_point if self.face_visible else None
        if self.paused:
            if self.resume_button.update(gaze, dt, RESUME_SECONDS):
                self.toggle_pause()
            gaze = None
        elif selected is not None:
            gaze = selected
        self._selecting_by_closure = selected is not None
        self.current.update(dt, gaze)
        self._selecting_by_closure = False

    # ------------------------------------------------------------------ göz molası

    def start_break(self) -> None:
        """Göz molası ekranını açar; bitince kullanıcı kaldığı ekrana döner."""
        if self.current.requires_gaze and self.current_name not in ("quick_fix", "eye_break", "validation"):
            self._toast_text = ""  # mola hatırlatması ekranda kalmasın
            self.go_to("eye_break", return_to=self.current_name)

    def finish_break(self, return_to: str) -> None:
        """Mola bitti: süreyi sıfırlar, oturuş değiştiği için hızlı düzelt ile geri döner."""
        self.eye_health.finish_break()
        self._last_auto_fix = time.monotonic()
        if self.mouse_mode or not self.gaze_tracker.mapper.is_ready:
            self.go_to(return_to, keep=True)
        else:
            self.go_to("quick_fix", return_to=return_to, auto=True)

    def skip_break(self, return_to: str) -> None:
        """Kullanıcı molayı erteledi: beş dakika sonra yeniden hatırlatılır."""
        self.eye_health.since_break = min(self.eye_health.since_break, self.eye_health.break_after - 300.0)
        self.eye_health.since_break = max(0.0, self.eye_health.since_break)
        self.go_to(return_to, keep=True)

    def _update_eye_health(self, dt: float) -> None:
        """Ekrana bakma süresini ilerletir; mola zamanı gelince bir kez haber verir."""
        self.eye_health.update(dt, self.mouse_mode or self.gaze_tracker.looking)
        if not self.eye_health.break_due:
            self._break_announced = False
        elif not self._break_announced and self.prefs.break_reminder and self.current.allow_eye_gestures:
            # Nota çalarken, kalibrasyonda ve testte araya girilmez; menüye dönünce haber verilir.
            self._break_announced = True
            minutes = self.eye_health.since_break / 60.0
            self.show_toast(f"{minutes:.0f} dakikadır ekrana bakıyorsunuz. Göz molası: B tuşu ya da menü", 6.0)

    # ------------------------------------------------------------------ ekranlar

    @property
    def has_gaze_input(self) -> bool:
        """Bakışla seçim yapılabilir mi? (kalibrasyon yapıldıysa veya fare modundaysa)"""
        return self.mouse_mode or self.gaze_tracker.mapper.is_ready

    def go_to(self, name: str, **kwargs) -> None:
        """Verilen isimdeki ekrana geçer. Kalibrasyon yoksa açılış ekranına yönlendirir."""
        if self.screens[name].requires_gaze and not self.has_gaze_input:
            name = "intro"
        self.current.on_exit()
        self.paused = False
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

    def show_toast(self, text: str, seconds: float = TOAST_SECONDS) -> None:
        """Ekranın altında kısa süreli bilgi mesajı gösterir."""
        self._toast_text = text
        self._toast_seconds = seconds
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
                self._check_return()
                self._update_eye_health(dt)
                self._update_screen(dt)
                now = time.monotonic()
                for screen in self.screens.values():
                    screen.tick_background(now)
                self._draw()
        finally:
            self.current.on_exit()
            self.speaker.close()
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
        elif key == pygame.K_p:
            self.toggle_pause()
        elif key == pygame.K_b:
            self.start_break()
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
        if self.paused:
            self.resume_button.draw(self.surface, self.fonts)

        if (self.prefs.show_cursor and self.current.show_cursor and self.face_visible
                and self.gaze_point is not None):
            progress = self.resume_button.progress if self.paused else self.current.max_progress()
            draw_gaze_cursor(self.surface, self.gaze_point, self.fonts, progress,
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
        elif not self.face_visible and self.current.show_face_warning:
            draw_banner(self.surface, "Yüzünüz algılanmıyor. Seçimler durduruldu.", self.fonts)
        elif not self.paused:
            pose = self.gaze_tracker.pose_state
            if pose is not None and pose.warn and self.prefs.pose_warning and self.current.show_pose_warning:
                draw_pose_banner(self.surface, f"{pose.hint}  ·  R: hızlı düzelt", pose.offset, self.fonts)

    def _draw_toast(self) -> None:
        """Bilgi mesajını aşağıdan kayarak gelen, sonra solan bir şerit olarak çizer."""
        age = time.monotonic() - self._toast_started
        if age > self._toast_seconds or not self._toast_text:
            return
        width, height = self.screen_size
        rise = min(1.0, age / 0.2)                              # ilk 0.2 sn: aşağıdan kayarak gel
        fade = min(1.0, (self._toast_seconds - age) / 0.4)            # son 0.4 sn: sol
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
