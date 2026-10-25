"""Nota sayfalarını klasörden okur: PNG/JPG resimler veya bir PDF dosyası.

Kural:
- Klasörde PDF varsa (alfabetik olarak ilk) PDF kullanılır, her PDF sayfası bir nota sayfasıdır.
- PDF yoksa PNG/JPG resimler dosya adına göre sıralanıp sayfa olarak kullanılır.
  Sıralama "doğal" yapılır: sayfa2.png, sayfa10.png'den önce gelir.

Sayfalar, ekrana sığacak boyutta RGB piksel verisi (PageImage) olarak döndürülür.
Bu modül Pygame kullanmaz; ekrana çevirme işini ekran sınıfı yapar.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


@dataclass
class PageImage:
    """Ekrana çizilmeye hazır tek bir sayfa (RGB, satır satır baytlar)."""

    width: int
    height: int
    rgb: bytes


def natural_key(path: Path) -> list:
    """Dosya adındaki sayıları sayı olarak karşılaştıran sıralama anahtarı üretir."""
    parts = re.split(r"(\d+)", path.name.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def fit_size(width: int, height: int, max_w: int, max_h: int) -> Tuple[int, int]:
    """En-boy oranını koruyarak verilen alana sığan en büyük boyutu hesaplar."""
    scale = min(max_w / width, max_h / height)
    return max(1, int(width * scale)), max(1, int(height * scale))


class ImagePages:
    """Bir klasördeki resim dosyalarını sayfa olarak sunar."""

    def __init__(self, paths: List[Path], name: str) -> None:
        """Sıralanmış resim yollarını saklar."""
        self.paths = paths
        self.name = name

    def page_count(self) -> int:
        """Sayfa sayısı."""
        return len(self.paths)

    def render(self, index: int, max_w: int, max_h: int) -> PageImage:
        """Resmi okuyup alana sığacak şekilde küçültür."""
        # np.fromfile + imdecode: Türkçe karakterli dosya yollarında da çalışır.
        data = np.fromfile(str(self.paths[index]), dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"Resim okunamadı: {self.paths[index].name}")
        height, width = image.shape[:2]
        new_w, new_h = fit_size(width, height, max_w, max_h)
        image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        return PageImage(new_w, new_h, rgb.tobytes())

    def close(self) -> None:
        """Resim kaynağında kapatılacak bir şey yok."""


class PdfPages:
    """Bir PDF dosyasının sayfalarını resme çevirerek sunar (PyMuPDF ile)."""

    def __init__(self, path: Path) -> None:
        """PDF'i açar. PyMuPDF kurulu değilse ImportError fırlatır."""
        try:
            import pymupdf
        except ImportError:
            import fitz as pymupdf  # PyMuPDF'in eski sürümlerindeki modül adı
        self._pymupdf = pymupdf
        self._doc = pymupdf.open(str(path))
        self.name = path.stem

    def page_count(self) -> int:
        """PDF'deki sayfa sayısı."""
        return self._doc.page_count

    def render(self, index: int, max_w: int, max_h: int) -> PageImage:
        """PDF sayfasını alana sığacak çözünürlükte resme çevirir."""
        page = self._doc.load_page(index)
        zoom = min(max_w / page.rect.width, max_h / page.rect.height)
        pix = page.get_pixmap(matrix=self._pymupdf.Matrix(zoom, zoom), alpha=False)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)
        rgb = np.ascontiguousarray(rgb[:, : pix.width * 3])  # satır sonu boşluklarını at
        return PageImage(pix.width, pix.height, rgb.tobytes())

    def close(self) -> None:
        """PDF dosyasını kapatır."""
        self._doc.close()


def open_sheet_folder(folder: Path) -> Tuple[Optional[object], str]:
    """Klasördeki notaları açar. (sayfa kaynağı, hata mesajı) döndürür."""
    folder = Path(folder)
    if not folder.is_dir():
        return None, f"Nota klasörü bulunamadı: {folder}"

    files = sorted((p for p in folder.iterdir() if p.is_file()), key=natural_key)
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    images = [p for p in files if p.suffix.lower() in IMAGE_EXTENSIONS]

    if pdfs:
        try:
            source = PdfPages(pdfs[0])
        except ImportError:
            return None, "PDF açmak için PyMuPDF gerekli: pip install pymupdf"
        except Exception as exc:  # Bozuk veya şifreli PDF
            return None, f"PDF açılamadı ({pdfs[0].name}): {exc}"
        if source.page_count() == 0:
            source.close()
            return None, f"PDF dosyasında sayfa yok: {pdfs[0].name}"
        return source, ""

    if images:
        return ImagePages(images, folder.name.capitalize()), ""
    return None, "Nota klasöründe PNG, JPG veya PDF dosyası yok."
