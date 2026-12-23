"""Sesli okuma: Windows'ta kurulu Türkçe sesle (ör. Microsoft Tolga) metin okur.

İnternet ve ek paket gerekmez. Windows'un konuşma arayüzüne (SAPI) arka planda bir kez açılan
küçük bir PowerShell işlemi üzerinden erişilir: her cümle o işleme tek satır olarak gönderilir.
Metin Base64 ile kodlanır; böylece hem Türkçe karakterler bozulmaz hem de metnin içindeki hiçbir
şey komut olarak çalışamaz.

Türkçe ses yoksa ya da işletim sistemi Windows değilse uygulama sessizce, yazıyla devam eder.
"""

import base64
import subprocess
import sys
import threading
from typing import Optional

TURKISH = "41F"  # Windows dil kodu (tr-TR); bazı sesler bunu "041f" diye yazar

# Önce Windows 10/11 sesleri (OneCore), sonra eski masaüstü sesleri aranır.
_SCRIPT = f"""
$voice = New-Object -ComObject SAPI.SpVoice
$found = $false
foreach ($root in 'Speech_OneCore', 'Speech') {{
  $category = New-Object -ComObject SAPI.SpObjectTokenCategory
  try {{ $category.SetId('HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\' + $root + '\\Voices', $false) }} catch {{ continue }}
  foreach ($token in $category.EnumerateTokens()) {{
    if (-not $found -and $token.GetAttribute('Language').TrimStart('0') -eq '{TURKISH}') {{ $voice.Voice = $token; $found = $true }}
  }}
}}
if (-not $found) {{ [Console]::Out.WriteLine('YOK'); exit }}
[Console]::Out.WriteLine('HAZIR')
while ($null -ne ($line = [Console]::In.ReadLine())) {{
  $volume, $data = $line -split ' ', 2
  $voice.Volume = [int]$volume
  $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($data))
  [void]$voice.Speak($text, 19)
}}
"""
# 19 = 1 (arka planda oku) + 2 (önceki cümleyi kes) + 16 (metni XML olarak yorumlama)


class Speaker:
    """Metni sesli okur. Hazır değilse veya kapalıysa say() hiçbir şey yapmaz."""

    def __init__(self) -> None:
        """İşlem ilk kez gerektiğinde açılır (açılışı yavaşlatmasın diye)."""
        self.enabled = True
        self.volume = 100
        self.status = "kapalı"   # kapalı, hazırlanıyor, hazır, yok
        self._process: Optional[subprocess.Popen] = None
        self._waiting = ""       # hazırlanırken istenen son cümle

    def prepare(self) -> None:
        """Konuşma işlemini arka planda açar (zaten açıksa bir şey yapmaz)."""
        if self.status != "kapalı":
            return
        self.status = "hazırlanıyor"
        threading.Thread(target=self._start, name="speech", daemon=True).start()

    def _start(self) -> None:
        """PowerShell işlemini başlatıp Türkçe ses bulundu cevabını bekler."""
        if sys.platform != "win32":
            self.status = "yok"
            return
        try:
            self._process = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="ascii", errors="ignore", creationflags=subprocess.CREATE_NO_WINDOW)
            answer = self._process.stdout.readline().strip()
        except OSError:
            answer = ""
        self.status = "hazır" if answer == "HAZIR" else "yok"
        if self.status == "yok":
            print("[ses] Türkçe Windows sesi bulunamadı, sesli okuma kapalı.")
        elif self._waiting:
            self.say(self._waiting)

    def say(self, text: str) -> None:
        """Metni okur; o sırada okunan bir cümle varsa keser."""
        if not self.enabled or self.status == "yok":
            return
        if self.status != "hazır":
            self._waiting = text
            self.prepare()
            return
        self._send(text)

    def stop(self) -> None:
        """Okunan cümleyi susturur."""
        self._waiting = ""
        if self.status == "hazır":
            self._send("")

    def _send(self, text: str) -> None:
        """Ses düzeyini ve metni konuşma işlemine tek satır olarak yazar."""
        try:
            data = base64.b64encode(text.encode("utf-8")).decode("ascii")
            self._process.stdin.write(f"{self.volume} {data}\n")
            self._process.stdin.flush()
        except (OSError, ValueError):
            self.status = "yok"

    def close(self) -> None:
        """Uygulama kapanırken konuşma işlemini sonlandırır."""
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
