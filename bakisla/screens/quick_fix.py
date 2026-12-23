"""Hızlı düzelt: ekranın ortasındaki noktaya 1 saniye bakarak kaymayı sıfırlama.

Kullanıcı başını çevirip geri döndüğünde ya da biraz farklı oturduğunda imleç bütün ekranda
aynı yöne kayabilir. Yeniden kalibrasyon (~40 sn) yerine bu ekran 2 saniyede biter:
    1. Ortada bir nokta belirir; göz otursun diye 0.8 sn beklenir.
    2. 1 sn boyunca modelin ham tahminleri toplanır.
    3. Tahminlerin medyanı ile noktanın gerçek yeri arasındaki fark, kayma düzeltmesi
       (core/drift.py) olarak kaydedilir ve kullanıcı kaldığı ekrana döner.

Kullanıcı başını çevirip (yüz 1.5 sn'den uzun görünmeyince) geri döndüğünde bu ekran
otomatik de açılır (Ayarlar > Dönünce düzelt). Kayıtlarda farklı bir oturuşta hata
~310 px'e çıkarken tek noktalık bu düzeltme ~200 px'e indiriyordu.

Not: Bu yalnızca sabit kaymayı düzeltir. Duruş çok değiştiyse (duruş uyarısı çıkıyorsa)
önce kalibrasyondaki duruşa dönmek ya da yeniden kalibre etmek daha iyi sonuç verir.
"""

import math
from typing import Optional

import pygame

from screens.base import Point, Screen
from ui import theme
from ui.widgets import draw_ring, draw_text_center

SETTLE_SECONDS = 0.8
COLLECT_SECONDS = 1.0
RESULT_SECONDS = 1.6
AUTO_RESULT_SECONDS = 1.0  # otomatik açıldığında sonuç daha kısa gösterilir
MIN_SAMPLES = 8


class QuickFixScreen(Screen):
    """Tek noktayla kayma düzeltme ekranı."""

    show_cursor = False
    show_pose_warning = False

    def __init__(self, app) -> None:
        """Durum değişkenlerini hazırlar."""
        super().__init__(app)
        self.return_to = "menu"
        self.phase_time = 0.0
        self.result_text = ""
        self.auto = False

    def on_enter(self, **kwargs) -> None:
        """Düzeltmeyi baştan başlatır; bitince dönülecek ekranı saklar."""
        super().on_enter(**kwargs)
        self.return_to = kwargs.get("return_to", "menu")
        self.auto = bool(kwargs.get("auto", False))
        self.phase_time = 0.0
        self.result_text = ""

    def update(self, dt: float, gaze: Optional[Point]) -> None:
        """Bekleme, toplama ve sonuç aşamalarını ilerletir."""
        if not self.app.face_visible:
            return  # yüz yokken süre durur
        self.phase_time += dt
        if not self.result_text and self.phase_time >= SETTLE_SECONDS + COLLECT_SECONDS:
            raw = self.app.gaze_tracker.recent_raw(COLLECT_SECONDS)
            if len(raw) < MIN_SAMPLES:
                self.phase_time = SETTLE_SECONDS + COLLECT_SECONDS - 0.3  # göz kırpma vb.: biraz daha topla
                return
            width, height = self.app.screen_size
            amount = self.app.gaze_tracker.drift.anchor(raw, (width / 2, height / 2))
            self.app.gaze_tracker.reset()
            self.result_text = f"Düzeltildi: imleç {amount:.0f} piksel kaydırıldı"
            self.phase_time = SETTLE_SECONDS + COLLECT_SECONDS
        elif self.result_text and self.phase_time >= SETTLE_SECONDS + COLLECT_SECONDS + self._result_seconds():
            self.app.go_to(self.return_to, keep=True)

    def _result_seconds(self) -> float:
        """Sonucun ekranda kalma süresi."""
        return AUTO_RESULT_SECONDS if self.auto else RESULT_SECONDS

    def draw(self, surface: pygame.Surface) -> None:
        """Ortadaki hedefi, ilerlemeyi ve sonucu çizer."""
        fonts = self.app.fonts
        width, height = surface.get_size()
        center = (width // 2, height // 2)
        surface.fill(theme.BACKGROUND)
        if self.result_text:
            draw_text_center(surface, self.result_text, fonts.body_large, theme.ACCENT,
                             (center[0], center[1] - fonts.px(130)))
        else:
            title = "Tekrar hoş geldiniz: ortadaki noktaya bakın" if self.auto else "Ortadaki noktaya bakın"
            note = ("İmleç kaymasın diye 2 saniyelik düzeltme (Ayarlar'dan kapatılabilir)" if self.auto
                    else "Başınızı rahat bırakın; 2 saniye sürer.")
            draw_text_center(surface, title, fonts.body_large, theme.INK, (center[0], center[1] - fonts.px(170)))
            draw_text_center(surface, note, fonts.body, theme.INK_SOFT, (center[0], center[1] - fonts.px(115)))
        pulse = 1 + 0.08 * math.sin(self.phase_time * 8)
        pygame.draw.circle(surface, theme.ACCENT_SOFT, center, int(fonts.px(30) * pulse))
        pygame.draw.circle(surface, theme.ACCENT, center, fonts.px(12))
        pygame.draw.circle(surface, theme.SURFACE, center, fonts.px(3))
        progress = min(1.0, max(0.0, (self.phase_time - SETTLE_SECONDS) / COLLECT_SECONDS))
        draw_ring(surface, center, fonts.px(48), fonts.px(6), progress, theme.ACCENT, theme.BORDER)
