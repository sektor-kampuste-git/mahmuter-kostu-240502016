"""Tüm ekranların ortak temel sınıfları."""

from typing import TYPE_CHECKING, List, Optional, Tuple

import pygame

from ui import theme
from ui.widgets import GazeButton, draw_text_center

if TYPE_CHECKING:
    from app import App

Point = Tuple[float, float]


class Screen:
    """Bir ekranın uyması gereken arayüz. Her ekran bu sınıftan türetilir."""

    # Bu ekran bakış (veya fare modu) olmadan kullanılamıyorsa True.
    requires_gaze = True
    # Bakış imleci bu ekranda gösterilsin mi?
    show_cursor = True
    # Baş kalibrasyondaki duruştan uzaklaşınca uyarı gösterilsin mi? (doğruluk testi gibi
    # ekranlarda duruş bilerek değiştirildiği için kapatılır)
    show_pose_warning = True
    # "Yüzünüz algılanmıyor" şeridi gösterilsin mi? (göz molasında yüzün kaybolması beklenir)
    show_face_warning = True
    # Göz kapatarak seçme ve duraklatma bu ekranda çalışsın mı? (kalibrasyon, doğruluk testi ve
    # aşağıya, enstrümana bakılan Nota Çevirici'de kapalı)
    allow_eye_gestures = False

    def __init__(self, app: "App") -> None:
        """Uygulama nesnesini saklar ve boş buton listesi oluşturur."""
        self.app = app
        self.buttons: List[GazeButton] = []

    def add_buttons(self, *buttons: GazeButton) -> None:
        """Butonları ekrana ekler; kenara yakın olanların algılama alanını kenara uzatır."""
        reach = self.app.fonts.px(60)
        for button in buttons:
            button.extend_to_screen_edges(self.app.screen_size, reach)
            self.buttons.append(button)

    def on_enter(self, **kwargs) -> None:
        """Ekran açıldığında çağrılır. Butonlar, bakış çekilene kadar kilitlenir."""
        for button in self.buttons:
            button.timer.disarm()

    def on_exit(self) -> None:
        """Başka bir ekrana geçilirken veya uygulama kapanırken çağrılır."""

    def select_at(self, point: Point) -> bool:
        """Verilen noktadaki butonu bir sonraki güncellemede seçilecek duruma getirir."""
        for button in self.buttons:
            if button.visible and button.hit_rect.collidepoint(point):
                button.timer.complete()
                return True
        return False

    def on_eyes_closed(self) -> bool:
        """Kullanıcı gözlerini 2 saniye kapattığında çağrılır.

        Ekran bunu "hazırım, devam et" olarak kullandıysa True döner (sesli onay çalınır).
        """
        return False

    def handle_event(self, event: pygame.event.Event) -> None:
        """Genel kısayollar dışındaki klavye/fare olaylarını işler."""

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Her karede çağrılır. gaze None ise yüz yok demektir, seçim yapılmamalı."""

    def draw(self, surface: pygame.Surface) -> None:
        """Ekranı çizer."""

    def tick_background(self, now: float) -> None:
        """Ekran açık olmasa da her karede çağrılır (ör. arka planda çalışan zamanlayıcı)."""

    def max_progress(self) -> float:
        """Ekrandaki butonların en yüksek seçim ilerlemesi (imleç halkası için)."""
        return max((b.progress for b in self.buttons if b.visible), default=0.0)


class ModeScreen(Screen):
    """Modların ortak tabanı: sol üstte 'Menü' butonu ve üst başlık içerir.

    Her modun bir rengi vardır (mode_key, ui/theme.py MODE_COLORS): başlığın altındaki çizgi ve
    butonların vurgusu bu renkle çizilir; kullanıcı hangi modda olduğunu renginden de tanır.
    """

    title = ""
    mode_key = "tools"
    allow_eye_gestures = True

    def __init__(self, app: "App") -> None:
        """Menü butonunu sol üst köşeye yerleştirir."""
        super().__init__(app)
        fonts = app.fonts
        self.menu_button = GazeButton(
            pygame.Rect(fonts.px(24), fonts.px(24), fonts.px(230), fonts.px(110)),
            "Menü",
            dwell_seconds=app.settings.menu_dwell_seconds,
        )
        self.add_buttons(self.menu_button)

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Menü butonunu kontrol eder, sonra moda özel güncellemeyi çağırır."""
        if self.menu_button.update(gaze, dt, self.app.settings.dwell_seconds):
            self.app.go_to("menu")
            return
        self.update_mode(dt, gaze)

    def draw(self, surface: pygame.Surface) -> None:
        """Zemini, başlığı ve menü butonunu çizer, sonra moda özel çizimi yapar."""
        surface.fill(theme.BACKGROUND)
        fonts = self.app.fonts
        color = theme.MODE.get(self.mode_key, theme.ACCENT)
        for button in self.buttons:  # tema değişince de doğru renk kullanılsın diye her karede
            button.accent = color
        title_rect = draw_text_center(surface, self.title, fonts.heading, theme.INK,
                                      (surface.get_width() // 2, self.menu_button.rect.centery))
        if self.title:
            line = pygame.Rect(0, 0, fonts.px(60), fonts.px(4))
            line.midtop = (title_rect.centerx, title_rect.bottom + fonts.px(4))
            pygame.draw.rect(surface, color, line, border_radius=fonts.px(2))
        self.draw_mode(surface)
        self.menu_button.draw(surface, fonts)

    def update_mode(self, dt: float, gaze: Optional[Point]) -> None:
        """Alt sınıflar moda özel mantığı burada yazar."""

    def draw_mode(self, surface: pygame.Surface) -> None:
        """Alt sınıflar moda özel çizimi burada yapar."""
