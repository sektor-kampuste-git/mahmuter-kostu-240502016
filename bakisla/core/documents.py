"""Kullanıcının yüklediği belgeyi (TXT, MD, PDF) okuma ekranına uygun paragraflara böler.

Okuma Asistanı paragraf düzeyinde çalışır: webcam ile bakış ancak paragraf ayırt edecek kadar
hassastır. Bu yüzden belgedeki paragraflar ekrana ve göz takibine uygun boyuta getirilir:
    - çok kısa parçalar (başlık, tek satır) bir sonraki paragrafla birleştirilir,
    - çok uzun paragraflar cümle sınırlarından bölünür.

Sonuç, dersler.json'daki derslerle aynı biçimdedir (core.lessons.Lesson), böylece okuma
ekranı ders ile kullanıcı belgesini ayırt etmeden gösterir. Belgelerde hazır "basit anlatım"
yoktur; açıklamayı yerel dil modeli o anda üretir (core/llm.py).
"""

import re
from pathlib import Path
from typing import List, Optional, Tuple

from core.lessons import Lesson, Paragraph

SUPPORTED = {".txt", ".md", ".pdf"}
MIN_WORDS = 15     # bundan kısa parçalar sonrakiyle birleştirilir
MAX_WORDS = 90     # bundan uzun paragraflar cümle sınırından bölünür
MAX_PARAGRAPHS = 80
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÇĞİÖŞÜ0-9\"“(])")


def list_documents(folder: Optional[Path]) -> List[Path]:
    """Klasördeki desteklenen belgeleri, en yeni değiştirilen önce olacak şekilde listeler."""
    if folder is None or not folder.is_dir():
        return []
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED
             and not p.stem.lower().startswith("readme")]  # klasörün açıklama dosyası belge değildir
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def unique_target(folder: Path, name: str) -> Path:
    """Klasörde aynı adda başka bir dosya varsa üzerine yazmamak için adın sonuna sayı ekler."""
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    number = 1
    while target.exists():
        target = folder / f"{stem}_{number}{suffix}"
        number += 1
    return target


def _read_text_file(path: Path) -> str:
    """Metin dosyasını okur; UTF-8 değilse Türkçe Windows kodlamasını dener."""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _blocks_from_text(text: str, markdown: bool) -> List[str]:
    """Düz metni boş satırlardan bloklara ayırır; Markdown işaretlerini temizler."""
    text = text.replace("\r\n", "\n")
    if markdown:
        text = re.sub(r"^\s{0,3}(#{1,6}|[-*+]|\d+\.)\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"[*_`]{1,3}", "", text)
    blocks = re.split(r"\n\s*\n", text)
    if len(blocks) == 1:  # hiç boş satır yoksa her satır ayrı blok sayılır
        blocks = text.split("\n")
    return blocks


def _repeat_key(text: str) -> str:
    """Tekrar eden üst/alt bilgiyi tanımak için bloğu sadeleştirir (sayılar ve boşluklar atılır)."""
    return re.sub(r"[\d\s]+", "", text.lower())


def _blocks_from_pdf(path: Path) -> Tuple[List[str], int, str]:
    """PDF'in metin bloklarını sayfa sırasıyla döndürür (PyMuPDF). (bloklar, sayfa sayısı, başlık)

    Her sayfada tekrar eden üst/alt bilgiler (okul adı, ders kodu, sayfa numarası) metne
    karışmasın diye, sayfaların en az %30'unda aynen geçen bloklar atılır.
    """
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf  # PyMuPDF'in eski sürümlerindeki modül adı
    pages_blocks: List[List[str]] = []
    with pymupdf.open(str(path)) as doc:
        title = (doc.metadata or {}).get("title") or ""
        for page in doc:
            # Her blok: (x0, y0, x1, y1, metin, blok_no, tür); tür 0 = metin
            texts = [b[4] for b in sorted(page.get_text("blocks"), key=lambda b: (b[1], b[0])) if b[6] == 0]
            pages_blocks.append([t for t in texts if not re.fullmatch(r"\s*\d{1,4}\s*", t)])
    page_count = len(pages_blocks)

    counts: dict = {}
    for texts in pages_blocks:
        for key in {_repeat_key(t) for t in texts}:
            counts[key] = counts.get(key, 0) + 1
    limit = max(3, int(page_count * 0.3))
    blocks = [t for texts in pages_blocks for t in texts if counts[_repeat_key(t)] < limit]
    return blocks, page_count, title


def _clean(block: str) -> str:
    """Satır sonu tirelerini birleştirir, boşlukları tek boşluğa indirir."""
    block = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", block)
    return re.sub(r"\s+", " ", block).strip()


def _split_long(text: str) -> List[str]:
    """Uzun bir paragrafı cümle sınırlarından, her parça en fazla MAX_WORDS kelime olacak şekilde böler."""
    if len(text.split()) <= MAX_WORDS:
        return [text]
    parts, current = [], []
    for sentence in SENTENCE_END.split(text):
        words = sentence.split()
        if current and len(current) + len(words) > MAX_WORDS:
            parts.append(" ".join(current))
            current = []
        current.extend(words)
        while len(current) > MAX_WORDS * 1.5:  # tek cümle çok uzunsa kelimeden böl
            parts.append(" ".join(current[:MAX_WORDS]))
            current = current[MAX_WORDS:]
    if current:
        parts.append(" ".join(current))
    return parts


def blocks_to_paragraphs(blocks: List[str]) -> List[str]:
    """Bloklardan okumaya uygun boyutta paragraflar üretir."""
    paragraphs: List[str] = []
    pending = ""
    for raw in blocks:
        text = _clean(raw)
        if not text:
            continue
        text = f"{pending} {text}".strip() if pending else text
        if len(text.split()) < MIN_WORDS:
            pending = text  # başlık veya kısa satır: sonrakine ekle
            continue
        pending = ""
        paragraphs.extend(_split_long(text))
    if pending:
        if paragraphs and len(pending.split()) < MIN_WORDS:
            paragraphs[-1] = f"{paragraphs[-1]} {pending}"
        else:
            paragraphs.append(pending)
    return paragraphs


def load_document(path: Path) -> Tuple[Optional[Lesson], str]:
    """Belgeyi okuyup Lesson'a çevirir. (ders, hata mesajı) döndürür; hata yoksa mesaj boştur."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED:
        return None, f"Desteklenmeyen dosya türü: {path.suffix or path.name} (TXT, MD veya PDF olmalı)"
    pdf_title = ""
    try:
        if suffix == ".pdf":
            blocks, pages, pdf_title = _blocks_from_pdf(path)
            subtitle = f"PDF · {pages} sayfa"
        else:
            blocks = _blocks_from_text(_read_text_file(path), markdown=suffix == ".md")
            subtitle = "Metin dosyası"
    except ImportError:
        return None, "PDF okumak için PyMuPDF gerekli: pip install pymupdf"
    except Exception as exc:  # bozuk, şifreli veya okunamayan dosya
        return None, f"Belge açılamadı ({path.name}): {exc}"

    title, blocks = _take_title(blocks, pdf_title if suffix == ".pdf" else "", path)
    texts = blocks_to_paragraphs(blocks)
    if not texts:
        return None, f"Belgede okunabilir metin bulunamadı: {path.name} (taranmış bir PDF olabilir)"
    if len(texts) > MAX_PARAGRAPHS:
        subtitle += f" · ilk {MAX_PARAGRAPHS} paragraf"
        texts = texts[:MAX_PARAGRAPHS]
    return Lesson(title=title, subtitle=subtitle, paragraphs=[Paragraph(t) for t in texts]), ""


def display_name(path: Path) -> str:
    """Dosya adını okunur bir başlığa çevirir (ör. ornek_dolasim_sistemi -> Ornek dolasim sistemi)."""
    name = re.sub(r"[_\-]+", " ", path.stem).strip()
    return name[:1].upper() + name[1:] if name else path.name


def _take_title(blocks: List[str], metadata_title: str, path: Path) -> Tuple[str, List[str]]:
    """Belgenin başlığını bulur: PDF bilgisi, yoksa kısa ilk satır, o da yoksa dosya adı.

    Kısa ilk satır başlık olarak alınırsa metinden çıkarılır; yoksa ilk paragrafın başına yapışırdı.
    """
    if metadata_title.strip():
        return metadata_title.strip(), blocks
    for i, block in enumerate(blocks):
        text = _clean(block)
        if not text:
            continue
        if len(text.split()) <= 8 and not text.endswith((".", ":", ";", ",")):
            return text, blocks[:i] + blocks[i + 1:]
        break
    return display_name(path), blocks
