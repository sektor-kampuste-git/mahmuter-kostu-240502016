"""Okuma Asistanı'nın tarayıcıda açılan sayfası (Streamlit).

Masaüstü uygulamasıyla aynı kodu kullanır: metni core/documents.py böler, isteği ve denetimi
core/explanation.py, model bağlantısını core/llm.py yapar. Tek fark seçimdir: masaüstünde
zorlanılan paragrafı kamera anlar, burada kullanıcı paragrafın altındaki düğmeye tıklar.

    streamlit run web/app.py
"""

import html
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

import streamlit as st

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

st.set_page_config(page_title="Bakışla · Okuma Asistanı", page_icon="👁️", layout="centered")
try:  # Streamlit Cloud'daki gizli ayarlar, .env ile aynı adlarla ortam değişkenine geçer
    for name, value in st.secrets.items():
        if name.startswith("BAKISLA_"):
            os.environ[name] = str(value)
except FileNotFoundError:
    pass  # bilgisayarda secrets.toml yok; .env ya da varsayılanlar kullanılır

from config import load_settings  # noqa: E402
from core.documents import load_document  # noqa: E402
from core.explanation import build_request  # noqa: E402
from core.lessons import Lesson, load_lessons  # noqa: E402
from core.llm import ExplanationJob, LanguageModel  # noqa: E402
from core.usage_log import UsageLog  # noqa: E402

SESSION_LIMIT = 25      # bir oturumda en fazla model isteği
UPLOAD = "Kendi belgem"


@st.cache_resource
def get_model() -> LanguageModel:
    """Model bağlantısı (bütün ziyaretçiler için tek; günlük bütçe de ortaktır)."""
    s = load_settings()
    return LanguageModel(s.llm_url, s.llm_model, s.llm_think, s.llm_enabled, provider=s.llm_provider,
                         api_key=s.llm_api_key, allow_remote=s.llm_allow_remote, daily_budget=s.llm_daily_budget,
                         log=UsageLog(s.log_dir, s.data_dir / "fiyatlar.json"))


@st.cache_resource
def ready_texts() -> Dict[str, Lesson]:
    """Uygulamayla gelen metinler."""
    lessons = load_lessons(BASE / "data" / "dersler.json")[0]
    lessons.append(load_document(BASE / "data" / "belgeler" / "ornek_dolasim_sistemi.txt")[0])
    return {lesson.title: lesson for lesson in lessons}


@st.cache_resource
def shared_answers() -> Dict[tuple, ExplanationJob]:
    """Hazır metinlerin açıklamaları ortaktır; aynı paragraf ikinci kez modele sorulmaz."""
    return {}


def read_upload(name: str, data: bytes) -> Lesson:
    """Yüklenen belgeyi geçici dosyadan okur; dosya hemen silinir."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ("belge" + Path(name).suffix.lower())
        path.write_bytes(data)
        lesson, error = load_document(path)
    if error:
        st.error("Belge okunamadı. Bozuk, şifreli ya da taranmış (görüntüden oluşan) bir dosya olabilir.")
        st.stop()
    return lesson


def explain(lesson: Lesson, index: int, level: int, answers: Dict[tuple, ExplanationJob]) -> None:
    """Paragrafın açıklamasını modelden ister ve saklar. Hata saklanmaz, kullanıcı yeniden deneyebilir."""
    key = (lesson.title, index, level)
    if key in answers:
        return
    if st.session_state.calls >= SESSION_LIMIT:
        st.warning(f"Bu oturumda {SESSION_LIMIT} açıklama hakkınız doldu.")
        return
    first = answers.get((lesson.title, index, 0))
    job = ExplanationJob(key, build_request(lesson.title, [p.text for p in lesson.paragraphs], index, level=level,
                                            earlier=first.explanation if first else ""))
    with st.spinner("Açıklama yazılıyor ve denetleniyor..."):
        get_model().run(job)
    st.session_state.calls += 1
    if job.result is None:
        st.error(f"{job.error} Biraz sonra yeniden deneyin.")
        return
    answers[key] = job


def highlight(text: str, phrases: List[str]) -> str:
    """Zor ifadeleri işaretler. Metin önce kaçışlanır; belgeden HTML çalıştırılamaz."""
    safe = html.escape(text)
    pattern = "|".join(re.escape(html.escape(p)) for p in sorted(phrases, key=len, reverse=True))
    return re.sub(f"({pattern})", r"<mark>\1</mark>", safe, flags=re.IGNORECASE) if pattern else safe


def show_answer(job: ExplanationJob, level: int) -> None:
    """Açıklamayı kaynağı, ölçümü ve uyarısıyla gösterir."""
    with st.container(border=True):
        st.caption("Daha da basit anlatım" if level else "Daha basit anlatım")
        st.html(f"<p>{html.escape(job.explanation)}</p>")
        places = ", ".join(f"{n}." for n in job.result.kaynaklar)
        st.caption(f"Kaynak: {places} paragraf · {get_model().model} · {job.input_tokens} + {job.output_tokens} token · "
                   f"{job.elapsed():.0f} sn · {job.usd:.6f} USD")
        if job.request.removed:
            st.warning("Belgede yapay zekâya yazılmış bir talimat bulundu ve dikkate alınmadı.")
        st.caption("Yapay zekâ yazdı, yanılabilir; esas olan yukarıdaki metindir.")


state = st.session_state
state.setdefault("calls", 0)
state.setdefault("answers", {})

st.title("Bakışla · Okuma Asistanı")
st.write("Takıldığınız paragrafı, metne bağlı kalarak daha sade anlatır.")
model = get_model()
if not model.enabled:
    st.error("Dil modeli şu anda kapalı. Metinleri okuyabilirsiniz, açıklama yapılamaz.")
elif not model.local:
    st.caption("Açıklama istediğiniz paragraf ve onunla ilgili en fazla üç paragraf internetteki model servisine "
               "gönderilir. Kişisel bilgi içeren belge yüklemeyin.")

choice = st.selectbox("Metin", [*ready_texts(), UPLOAD])
answers = shared_answers()
lesson: Optional[Lesson] = ready_texts().get(choice)
if lesson is None:
    answers = state.answers
    upload = st.file_uploader("TXT, MD ya da PDF (en fazla 3 MB)", type=["txt", "md", "pdf"])
    if upload is None:
        st.info("Bir dosya seçin. Belge saklanmaz.")
        st.stop()
    if state.get("file") != upload.file_id:  # yeni belge: önceki belgenin açıklamaları silinir
        state.file = upload.file_id
        answers.clear()
    lesson = read_upload(upload.name, upload.getvalue())
    st.caption(lesson.subtitle)  # belge uzunsa yalnızca ilk paragrafların alındığını da yazar

for index, paragraph in enumerate(lesson.paragraphs):
    st.divider()
    first = answers.get((lesson.title, index, 0)) if (choice, index) in state.setdefault("opened", set()) else None
    st.html(f"<p>{highlight(paragraph.text, first.hard_parts if first else [])}</p>")
    if first is None:
        if st.button("Daha basit anlat", key=f"a-{choice}-{index}", disabled=not model.enabled):
            explain(lesson, index, 0, answers)
            if (lesson.title, index, 0) in answers:
                state.opened.add((choice, index))
                st.rerun()
        continue
    show_answer(first, 0)
    second = answers.get((lesson.title, index, 1))
    if second is not None and (choice, index, 1) in state.opened:
        show_answer(second, 1)
    elif st.button("Daha da basit", key=f"b-{choice}-{index}"):
        explain(lesson, index, 1, answers)
        if (lesson.title, index, 1) in answers:
            state.opened.add((choice, index, 1))
            st.rerun()

st.divider()
st.caption("Bu sayfa, bakışla kullanılan Bakışla masaüstü uygulamasının okuma bölümüdür. Masaüstünde takıldığınız "
           "paragrafı kamera anlar; burada kamera kullanılmaz, paragrafı siz seçersiniz.")
