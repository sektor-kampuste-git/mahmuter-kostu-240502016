"""Yerel dil modeliyle (Ollama) zorlanılan paragrafı açıklama.

Okuma Asistanı, kullanıcının zorlandığı paragrafı hazır bir metinle değil, o anda yerel bir
dil modeline düşündürerek açıklar. Model bu bilgisayarda Ollama ile çalışır; metin hiçbir
şekilde internete gönderilmez. Güvenlik için model adresi yalnızca bu bilgisayar
(localhost / 127.0.0.1 / ::1) olabilir; başka bir adres verilirse özellik kapanır.

Akış:
1. Okuma takibi bir paragrafta zorlanıldığını anlayınca açıklama işi kuyruğa eklenir
   (kullanıcı butona bakmadan önce). Böylece kullanıcı açıklamayı istediğinde model
   büyük ihtimalle düşünmeyi bitirmiş olur.
2. Model önce düşünür (akıl yürüten modellerde "thinking" metni), sonra şu biçimde yazar:
       ZOR KISIMLAR: ifade 1; ifade 2
       AÇIKLAMA: ...
   "Zor kısımlar" paragrafta vurgulanır, açıklama ekranda canlı olarak akar.
3. İşler tek tek çalışır (ekran kartı tek modeli bir kez yükler). Kullanıcının o an istediği
   iş kuyruğun başına alınır.

Ollama ile konuşmak için ek kütüphane gerekmez: Python'un urllib modülüyle HTTP isteği atılır,
cevap satır satır JSON olarak (akış halinde) okunur.
"""

import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
CONTEXT_CHARS = 700    # önceki/sonraki paragraftan modele verilecek en fazla karakter
MAX_TOKENS = 1500      # düşünme + cevap için üst sınır

SYSTEM_PROMPT = (
    "Sen sabırlı bir ders asistanısın. Öğrenci bir metni okurken bir paragrafta zorlandı. "
    "Önce öğrencinin nerede takılmış olabileceğini düşün: bilmediği terimler, uzun ve iç içe cümleler, "
    "önceki paragraftan gelen ve bilinmesi gereken bilgi. Sonra cevabını tam olarak şu iki satır "
    "biçiminde yaz:\n"
    "ZOR KISIMLAR: <paragraftan aynen alınmış en fazla 4 kısa ifade, noktalı virgülle ayrılmış>\n"
    "AÇIKLAMA: <Türkçe açıklama>\n"
    "Açıklama kuralları: en fazla 120 kelime; kısa ve sade cümleler; zor terimleri günlük dille anlat; "
    "işe yararsa günlük hayattan bir benzetme kullan; metinde olmayan bilgi uydurma; başlık, madde "
    "işareti veya markdown kullanma."
)


def is_local_url(url: str) -> bool:
    """Adres bu bilgisayarı mı gösteriyor? (belgeler dışarı gönderilmesin diye)"""
    try:
        return urlparse(url).hostname in LOCAL_HOSTS
    except ValueError:
        return False


def _clip(text: str, limit: int = CONTEXT_CHARS) -> str:
    """Metni yaklaşık sınırda, kelime ortasından bölmeden kısaltır."""
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def build_messages(title: str, paragraph: str, previous: str = "", following: str = "",
                   reading_note: str = "", level: int = 0, earlier_answer: str = "") -> List[dict]:
    """Modele gidecek mesajları hazırlar.

    level 0: normal açıklama. level 1: öğrenci ilk açıklamayı da zor buldu, çok daha basit anlat.
    reading_note: okuma takibinden gelen bilgi (ör. "beklenenden 2.4 kat uzun baktı, 3 kez geri döndü").
    """
    parts = [f"Belge: {title}"]
    if previous:
        parts.append(f"Önceki paragraf:\n{_clip(previous)}")
    parts.append(f"Öğrencinin zorlandığı paragraf:\n{paragraph}")
    if following:
        parts.append(f"Sonraki paragraf:\n{_clip(following)}")
    if reading_note:
        parts.append(f"Okuma verisi: {reading_note}")
    if level > 0 and earlier_answer:
        parts.append(f"Daha önce yaptığın açıklama:\n{earlier_answer}\n\nÖğrenci bu açıklamayı da zor buldu. "
                     "Bu kez çok daha basit anlat: konuyu hiç bilmeyen birine anlatır gibi, "
                     "tek bir somut benzetme kullan, teknik terimleri gerekmedikçe kullanma.")
    else:
        parts.append("Bu paragrafı öğrenciye açıkla.")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "\n\n".join(parts)}]


def parse_answer(text: str) -> Tuple[List[str], str]:
    """Model cevabından (zor kısımlar, açıklama) çıkarır. Biçime uyulmadıysa hepsi açıklama sayılır."""
    hard: List[str] = []
    match = re.search(r"ZOR\s*KISIMLAR\s*:\s*(.*)", text, flags=re.IGNORECASE)
    if match:
        hard = [h.strip(" \"'“”.,") for h in re.split(r"[;,]", match.group(1).split("\n")[0])]
        hard = [h for h in hard if 1 < len(h) <= 60][:4]
    explanation = re.split(r"A[ÇC]IKLAMA\s*:\s*", text, maxsplit=1, flags=re.IGNORECASE)
    if len(explanation) == 2:
        return hard, explanation[1].strip()
    if match:  # açıklama satırı henüz gelmedi (akış sürüyor)
        return hard, ""
    return hard, text.strip()


@dataclass
class ExplanationJob:
    """Bir paragrafın açıklama işi. Alanlar arka plandaki iş parçacığı tarafından doldurulur."""

    key: tuple
    messages: List[dict]
    status: str = "sırada"      # sırada, düşünüyor, yazıyor, hazır, hata
    thinking: str = ""
    answer: str = ""
    error: str = ""
    started_at: float = 0.0
    thinking_seconds: float = 0.0
    finished_at: float = 0.0
    hard_parts: List[str] = field(default_factory=list)

    @property
    def explanation(self) -> str:
        """Şu ana kadar gelen açıklama metni (zor kısımlar satırı hariç)."""
        return parse_answer(self.answer)[1]

    @property
    def done(self) -> bool:
        """İş bitti mi (başarıyla ya da hatayla)?"""
        return self.status in ("hazır", "hata")

    def elapsed(self) -> float:
        """İşin başlamasından bu yana (bittiyse toplam) geçen süre."""
        if not self.started_at:
            return 0.0
        return (self.finished_at or time.monotonic()) - self.started_at


class LocalLLM:
    """Ollama'ya bağlanan, açıklama işlerini sırayla çalıştıran yardımcı."""

    def __init__(self, url: str, model: str, think: str = "medium", enabled: bool = True) -> None:
        """url: Ollama adresi; model: model adı; think: düşünme düzeyi (low/medium/high/off)."""
        self.url = url.rstrip("/")
        self.model = model
        self.think = think
        self.enabled = enabled and is_local_url(url)
        self.status = "kontrol edilmedi"   # hazır, kapalı, model yok, kontrol ediliyor...
        self.problem = "" if enabled else "Yerel model ayarlardan kapatılmış."
        if enabled and not is_local_url(url):
            self.problem = "Güvenlik: model adresi yalnızca bu bilgisayar (localhost) olabilir."
        self.jobs: Dict[tuple, ExplanationJob] = {}
        self._queue: Deque[tuple] = deque()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._worker: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ hazırlık

    @property
    def ready(self) -> bool:
        """Model kullanılabilir durumda mı?"""
        return self.enabled and self.status == "hazır"

    def check_in_background(self) -> None:
        """Ollama çalışıyor mu, model yüklü mü kontrol eder; hazırsa modeli belleğe alır (arka planda)."""
        if not self.enabled or self.status in ("kontrol ediliyor", "hazır"):
            return
        self.status = "kontrol ediliyor"
        threading.Thread(target=self._check, name="llm-check", daemon=True).start()

    def _check(self) -> None:
        """Model listesini sorar; model varsa boş bir istekle belleğe yükler (ilk açıklama hızlansın)."""
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=3) as response:
                names = [m.get("name", "") for m in json.loads(response.read()).get("models", [])]
        except (urllib.error.URLError, OSError, ValueError):
            self.status = "kapalı"
            self.problem = "Yerel model çalışmıyor. Ollama'yı başlatın (ollama serve)."
            return
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        if wanted not in names:
            self.status = "model yok"
            self.problem = f"Model yüklü değil: komut satırında 'ollama pull {self.model}' çalıştırın."
            return
        try:  # modeli belleğe almak için boş istek (10 dakika bellekte kalsın)
            self._post("/api/generate", {"model": self.model, "prompt": "", "keep_alive": "10m"}, timeout=180).read()
        except (urllib.error.URLError, OSError):
            pass
        self.status = "hazır"
        self.problem = ""

    def _post(self, path: str, body: dict, timeout: float):
        """Ollama'ya JSON gövdeli POST isteği atar, cevap nesnesini döndürür."""
        request = urllib.request.Request(f"{self.url}{path}", data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        return urllib.request.urlopen(request, timeout=timeout)

    # ------------------------------------------------------------------ işler

    def request(self, key: tuple, messages: List[dict], urgent: bool = False) -> ExplanationJob:
        """Açıklama işi ekler (zaten varsa onu döndürür). urgent: kuyruğun başına al."""
        with self._lock:
            job = self.jobs.get(key)
            if job is None:
                job = ExplanationJob(key, messages)
                self.jobs[key] = job
                self._queue.append(key)
            if urgent and key in self._queue:
                self._queue.remove(key)
                self._queue.appendleft(key)
        self._ensure_worker()
        self._wake.set()
        return job

    def _ensure_worker(self) -> None:
        """Arka plan iş parçacığını (yoksa) başlatır."""
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._work, name="llm-worker", daemon=True)
            self._worker.start()

    def _work(self) -> None:
        """Kuyruktaki işleri sırayla çalıştırır."""
        while True:
            self._wake.wait(timeout=1.0)
            with self._lock:
                key = self._queue.popleft() if self._queue else None
                if key is None:
                    self._wake.clear()
            if key is not None:
                self._run(self.jobs[key])

    def _run(self, job: ExplanationJob) -> None:
        """Bir işi akış halinde çalıştırır: düşünme ve cevap metni geldikçe işe eklenir."""
        job.started_at = time.monotonic()
        job.status = "düşünüyor"
        body = {"model": self.model, "messages": job.messages, "stream": True, "keep_alive": "10m",
                "options": {"temperature": 0.3, "num_predict": MAX_TOKENS}}
        if self.think != "off":
            body["think"] = self.think
        try:
            self._stream(job, body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if "think" in detail.lower() and "think" in body:
                body.pop("think")  # model düşünmeyi desteklemiyor: düşünmeden tekrar dene
                try:
                    self._stream(job, body)
                except (urllib.error.URLError, OSError, ValueError) as again:
                    self._fail(job, f"Model cevap vermedi: {again}")
            else:
                self._fail(job, f"Model hata verdi: {detail[:200]}")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            self._fail(job, f"Model cevap vermedi: {exc}")

    def _stream(self, job: ExplanationJob, body: dict) -> None:
        """Cevabı satır satır okur. Her satır bir JSON parçasıdır."""
        with self._post("/api/chat", body, timeout=180) as response:
            for line in response:
                if not line.strip():
                    continue
                chunk = json.loads(line)
                message = chunk.get("message", {})
                if message.get("thinking"):
                    job.thinking += message["thinking"]
                if message.get("content"):
                    if job.status == "düşünüyor":
                        job.thinking_seconds = time.monotonic() - job.started_at
                        job.status = "yazıyor"
                    job.answer += message["content"]
                    job.hard_parts = parse_answer(job.answer)[0]
                if chunk.get("done"):
                    break
        job.finished_at = time.monotonic()
        if not job.thinking_seconds:
            job.thinking_seconds = job.finished_at - job.started_at
        job.status = "hazır" if job.explanation else "hata"
        if not job.explanation:
            job.error = "Model boş bir açıklama döndürdü."

    def _fail(self, job: ExplanationJob, message: str) -> None:
        """İşi hatalı olarak bitirir ve modelin durumunu yeniden kontrol edilecek hale getirir."""
        job.error = message
        job.status = "hata"
        job.finished_at = time.monotonic()
        self.status = "kontrol edilmedi"
