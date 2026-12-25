"""Belgede, zorlanılan paragrafla ilgili diğer paragrafları bulma (BM25).

Okuma Asistanı modele belgenin tamamını değil, yalnızca zorlanılan paragrafı ve onunla en çok
ortak kelimesi olan birkaç paragrafı verir. Böylece "yukarıda anlatılan karıncık" gibi bir
gönderme, tanımın bulunduğu paragrafla birlikte açıklanır; istek de kısa kalır.

BM25 klasik bir arama puanıdır: az paragrafta geçen kelime daha değerlidir, uzun paragraf
avantaj kazanmaz. Türkçe ekler yüzünden kelimelerin ilk 5 harfi karşılaştırılır
("karıncıklar" ve "karıncıktan" aynı sayılır). Ek kütüphane gerekmez.
"""

import math
import re
from collections import Counter
from typing import List

STEM = 5            # kelimenin karşılaştırılan ilk harf sayısı
K1, B = 1.5, 0.75   # BM25'in alışılmış katsayıları
STOP = {"ve", "ile", "bir", "bu", "da", "de", "için", "olan", "olarak", "daha", "en", "gibi", "ise", "çok", "her", "ya", "ne"}


def lower_tr(text: str) -> str:
    """Türkçe küçük harf: Python'ın lower() işlevi 'I' harfini 'i' yapar, Türkçede 'ı' olmalı."""
    return text.replace("I", "ı").replace("İ", "i").lower()


def stems(text: str) -> List[str]:
    """Metindeki anlamlı kelimelerin kökleri (ilk 5 harf)."""
    return [w[:STEM] for w in re.findall(r"\w+", lower_tr(text)) if w not in STOP and len(w) > 1]


def related_paragraphs(paragraphs: List[str], index: int, count: int = 3) -> List[int]:
    """Verilen paragrafla en ilgili diğer paragrafların sıra numaraları, metindeki sırayla."""
    documents = [Counter(stems(p)) for p in paragraphs]
    average = sum(sum(d.values()) for d in documents) / max(1, len(documents)) or 1.0
    scores = {}
    for i, document in enumerate(documents):
        if i == index:
            continue
        length = K1 * (1 - B + B * sum(document.values()) / average)
        score = 0.0
        for word in documents[index]:
            if document[word]:
                found_in = sum(1 for d in documents if d[word])
                weight = math.log(1 + (len(documents) - found_in + 0.5) / (found_in + 0.5))
                score += weight * document[word] * (K1 + 1) / (document[word] + length)
        if score > 0:
            scores[i] = score
    return sorted(sorted(scores, key=scores.get, reverse=True)[:count])
