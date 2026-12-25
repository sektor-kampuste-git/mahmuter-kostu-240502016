"""Dil modeliyle zorlanılan paragrafı açıklama.

Okuma Asistanı, zorlanılan paragrafı hazır bir metinle değil, o anda bir dil modeline düşündürerek
açıklar. Model varsayılan olarak bu bilgisayarda Ollama ile çalışır; metin internete gönderilmez.

Sağlayıcı kodda değil `.env` dosyasında seçilir:
    ollama   Bu bilgisayardaki Ollama (varsayılan)
    openai   OpenAI uyumlu herhangi bir servis (/chat/completions): OpenRouter, Groq, Gemini, LM Studio...
Güvenlik: internetteki bir adres yalnızca BAKISLA_LLM_ALLOW_REMOTE=1 yazılırsa ve https ise kullanılır.
Yazılmadıysa özellik kapanır; belge yanlışlıkla dışarı gitmez.

Akış:
1. Okuma takibi bir paragrafta zorlanıldığını anlayınca açıklama işi kuyruğa eklenir
   (kullanıcı butona bakmadan önce), böylece açıklama istendiğinde çoğu zaman hazırdır.
2. Model düşünür ve JSON biçiminde cevap verir. Cevap core/explanation.py'deki kurallarla denetlenir.
   Geçmezse nedeni modele yazılıp bir kez daha istenir; yine geçmezse cevap gösterilmez.
3. İşler tek tek çalışır (ekran kartı tek modeli bir kez yükler). Kullanıcının o an istediği
   iş kuyruğun başına alınır. Token, süre ve maliyet core/usage_log.py ile kaydedilir.

Ek HTTP kütüphanesi gerekmez: Python'un urllib modülü kullanılır.
"""

import json
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Type
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError

from core.explanation import Explanation, Request, json_part
from core.usage_log import UsageLog

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_TOKENS = 1500      # düşünme + cevap için üst sınır
ATTEMPTS = 2           # denetimden geçmeyen cevap için toplam deneme sayısı
NETWORK_ERRORS = (urllib.error.URLError, OSError, ValueError)


class InvalidAnswer(Exception):
    """Model cevap verdi ama cevap denetimden geçmedi."""


def is_local_url(url: str) -> bool:
    """Adres bu bilgisayarı mı gösteriyor? (belgeler dışarı gönderilmesin diye)"""
    try:
        return urlparse(url).hostname in LOCAL_HOSTS
    except ValueError:
        return False


@dataclass
class ExplanationJob:
    """Bir paragrafın açıklama işi. Alanlar arka plandaki iş parçacığı tarafından doldurulur."""

    key: tuple
    request: Request
    status: str = "sırada"      # sırada, düşünüyor, yazıyor, hazır, hata
    thinking: str = ""
    result: Optional[Explanation] = None   # yalnızca denetimden geçen cevap
    error: str = ""
    rejected: bool = False      # hata, denetimden geçemeyen cevap yüzünden mi
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    usd: float = 0.0
    started_at: float = 0.0
    finished_at: float = 0.0

    @property
    def explanation(self) -> str:
        """Denetimden geçmiş açıklama metni (yoksa boş)."""
        return self.result.aciklama if self.result else ""

    @property
    def hard_parts(self) -> List[str]:
        """Paragrafta altı çizilecek ifadeler."""
        return self.result.zor_kisimlar if self.result else []

    @property
    def done(self) -> bool:
        """İş bitti mi (başarıyla ya da hatayla)?"""
        return self.status in ("hazır", "hata")

    def elapsed(self) -> float:
        """İşin başlamasından bu yana (bittiyse toplam) geçen süre."""
        if not self.started_at:
            return 0.0
        return (self.finished_at or time.monotonic()) - self.started_at


class LanguageModel:
    """Modele bağlanan, açıklama işlerini sırayla çalıştıran yardımcı."""

    def __init__(self, url: str, model: str, think: str = "low", enabled: bool = True, provider: str = "ollama",
                 api_key: str = "", allow_remote: bool = False, log: Optional[UsageLog] = None,
                 daily_budget: float = 0.5) -> None:
        """url: servis adresi; think: düşünme düzeyi (low/medium/high/off); daily_budget: günlük USD sınırı."""
        self.url = url.rstrip("/")
        self.model = model
        self.think = think
        self.provider = provider
        self.log = log
        self.daily_budget = daily_budget
        self.max_tokens = MAX_TOKENS
        self._api_key = api_key
        self.local = is_local_url(url)
        self.enabled = enabled and (self.local or (allow_remote and url.startswith("https://")))
        self.status = "kontrol edilmedi"   # hazır, kapalı, model yok, kontrol ediliyor...
        self.problem = "" if enabled else "Dil modeli ayarlardan kapatılmış."
        if enabled and not self.enabled:
            self.problem = "Güvenlik: internetteki bir model için BAKISLA_LLM_ALLOW_REMOTE=1 ve https adresi gerekir."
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
        if self.provider != "ollama":  # uyumlu servislerde ön kontrol yok; sorun olursa ilk istekte görünür
            self.status, self.problem = "hazır", ""
            return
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
        """Servise JSON gövdeli POST isteği atar, cevap nesnesini döndürür."""
        # Bazı servisler (ör. Groq) urllib'in varsayılan kimliğini 403 ile engeller
        headers = {"Content-Type": "application/json", "User-Agent": "python-client/1.0"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        request = urllib.request.Request(f"{self.url}{path}", data=json.dumps(body).encode("utf-8"), headers=headers)
        return urllib.request.urlopen(request, timeout=timeout)

    # ------------------------------------------------------------------ işler

    def request(self, key: tuple, request: Request, urgent: bool = False) -> ExplanationJob:
        """Açıklama işi ekler (zaten varsa onu döndürür). urgent: kuyruğun başına al."""
        with self._lock:
            job = self.jobs.get(key)
            if job is None:
                job = ExplanationJob(key, request)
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
                self.run(self.jobs[key])

    def run(self, job: ExplanationJob) -> None:
        """Bir açıklama işini baştan sona çalıştırır; sonucu ya da anlaşılır bir hatayı işe yazar."""
        job.started_at = time.monotonic()
        job.status = "düşünüyor"
        try:
            job.result = self.ask("açıkla", job.request.messages, Explanation, job.request.context, job)
            job.status = "hazır"
        except InvalidAnswer:
            job.error = "Model güvenilir bir açıklama üretemedi."
            job.rejected = True
        except urllib.error.HTTPError as exc:
            job.error = {401: "Model anahtarı geçersiz.", 404: "Model bulunamadı.",
                         429: "Model çok yoğun ya da kota doldu; biraz sonra deneyin."}.get(
                             exc.code, f"Model servisi hata verdi ({exc.code}).")
        except PermissionError as exc:
            job.error = str(exc)
        except NETWORK_ERRORS:
            job.error = "Modele ulaşılamadı ya da cevap yarım kaldı."
            self.status = "kontrol edilmedi"
        job.finished_at = time.monotonic()
        if job.result is None:
            job.status = "hata"

    def ask(self, task: str, messages: List[dict], schema: Type[BaseModel], context: dict,
            job: ExplanationJob, think: str = "") -> BaseModel:
        """Şemaya uyan ve denetimden geçen cevabı döndürür; geçmeyen cevabın nedenini modele yazıp yeniden ister."""
        if self.log and self.log.spent_today() >= self.daily_budget:
            raise PermissionError("Bugünkü model bütçesi doldu.")
        history, outcome, started = list(messages), "ağ hatası", time.monotonic()
        send = self._ask_ollama if self.provider == "ollama" else self._ask_openai
        try:
            for job.attempts in range(1, ATTEMPTS + 1):
                answer = send(history, schema, think or self.think, job)
                try:
                    result = schema.model_validate_json(json_part(answer), context=context)
                    outcome = "tamam"
                    return result
                except ValidationError as exc:
                    outcome = "geçersiz cevap"
                    reasons = "; ".join(e["msg"].replace("Value error, ", "") for e in exc.errors())
                    history = messages + [{"role": "assistant", "content": answer or "-"},
                                          {"role": "user", "content": f"Cevabın kabul edilmedi: {reasons} Düzelt, yalnızca JSON yaz."}]
                    job.status = "düşünüyor"
            raise InvalidAnswer(reasons)
        finally:
            if self.log:
                job.usd = self.log.cost(self.model, job.input_tokens, job.output_tokens)
                self.log.write(islem=task, saglayici=self.provider, model=self.model, durum=outcome, deneme=job.attempts,
                               girdi_token=job.input_tokens, cikti_token=job.output_tokens,
                               sn=round(time.monotonic() - started, 1), usd=job.usd,
                               paragraflar=sorted(context.get("sources", {})))

    def _ask_ollama(self, messages: List[dict], schema: Type[BaseModel], think: str, job: ExplanationJob) -> str:
        """Ollama'nın kendi arayüzü: düşünme metni akış halinde gelir (her satır bir JSON parçası)."""
        body = {"model": self.model, "messages": messages, "stream": True, "keep_alive": "10m",
                "format": schema.model_json_schema(), "think": False if think == "off" else think,
                "options": {"temperature": 0, "num_predict": self.max_tokens}}
        answer = ""
        with self._post("/api/chat", body, timeout=180) as response:
            for line in response:
                chunk = json.loads(line) if line.strip() else {}
                message = chunk.get("message", {})
                job.thinking += message.get("thinking") or ""
                if message.get("content"):
                    job.status = "yazıyor"
                    answer += message["content"]
                if chunk.get("done"):
                    job.input_tokens += chunk.get("prompt_eval_count", 0)
                    job.output_tokens += chunk.get("eval_count", 0)
        return answer

    def _ask_openai(self, messages: List[dict], schema: Type[BaseModel], think: str, job: ExplanationJob) -> str:
        """OpenAI uyumlu servisler: cevap tek parça gelir."""
        body = {"model": self.model, "messages": messages, "temperature": 0, "max_tokens": self.max_tokens,
                # Şema servise bırakılmaz: Groq, sondaki "}" eksik kalınca cevabın tamamını 400 ile atıyordu.
                # Alanları istek tarif eder, uygunluğu aşağıdaki model_validate_json denetler.
                "response_format": {"type": "json_object"}}
        if think != "off":
            body["reasoning_effort"] = think
        with self._post("/chat/completions", body, timeout=180) as response:
            data = json.loads(response.read())
        usage = data.get("usage") or {}
        job.input_tokens += usage.get("prompt_tokens", 0)
        job.output_tokens += usage.get("completion_tokens", 0)
        choices = data.get("choices") or [{}]
        return (choices[0].get("message") or {}).get("content") or ""
