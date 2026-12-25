# Tarayıcı sayfasını yayınlama (ücretsiz)

`web/app.py`, Okuma Asistanı'nın tarayıcıda açılan sayfasıdır. Streamlit Community Cloud üzerinde ücretsiz çalışır.
Sunucuda Ollama olmadığı için internetteki bir model ve onun anahtarı gerekir.

Anahtar yalnızca aşağıdaki iki yere yazılır; koda, mesajlara ya da commit'e yazılmaz.

## 1. Sayfa
1. [share.streamlit.io](https://share.streamlit.io) adresine GitHub hesabıyla girilir.
2. Repo gizliyse izin verilir: sol üstte kullanıcı adı → **Settings** → **Linked accounts** → **Source control** altında
   **Connect here**. Açılan GitHub sayfasında `sektor-kampuste-git` için **Grant** (ya da **Request**), sonra **Authorize streamlit**.
   **Request** çıkarsa organizasyon sahibinin onayı gerekir.
3. Sağ üstte **Create app** → **Yup, I have an app**.
   Repo: `sektor-kampuste-git/mahmuter-kostu-240502016` · Dal: `main` · Dosya: `bakisla/web/app.py`
4. **Advanced settings:** Python 3.12. **Secrets** kutusuna `bakisla/web/.streamlit/secrets.toml` dosyasının içeriği:
   ```toml
   BAKISLA_LLM_API_KEY = "anahtar buraya"
   BAKISLA_LLM_PROVIDER = "openai"
   BAKISLA_LLM_ALLOW_REMOTE = "1"
   BAKISLA_LLM_URL = "https://api.groq.com/openai/v1"
   BAKISLA_LLM_MODEL = "openai/gpt-oss-20b"
   ```
   **Save** ile kaydedilir ve uygulama başlatılır.
5. Gizli repodan yayınlanan sayfa da gizli başlar: sayfanın sağ üstünde **Share** → **Make this app public**.
6. Adres gizli pencerede, giriş yapmadan denenir.

## 2. GitHub Actions'ta ölçüm
Repo → Settings → Secrets and variables → Actions:
- **Secrets:** `LLM_API_KEY`
- **Variables (isteğe bağlı):** `LLM_URL`, `LLM_MODEL`. Boşsa Groq ve `openai/gpt-oss-20b` kullanılır.

Sonra Actions → Bakışla → Run workflow. Bir koşu günlük 100 isteğin yaklaşık 60'ını harcar; canlı sayfa da aynı
sınırı kullandığı için sunumdan hemen önce başlatılmamalı.

## Bilinmesi gerekenler
- Groq'un ücretsiz hesabında sınır günde 100 istek, dakikada 8.000 token (25.12.2026, servisin cevabından okundu).
- Uzun süre kullanılmayan sayfa uykuya geçer; ilk açılışta uyandırma düğmesi çıkabilir. Sunumdan önce bir kez açılmalı.
- Bir oturumda 25 açıklama, bütün ziyaretçiler için günde 0,50 USD sınırı vardır. Sunucu yeniden başlarsa günlük sayaç
  sıfırlanır; asıl sınır servisin kendi panelinden konur.
- Yüklenen belge geçici dosyadan okunur ve hemen silinir. Açıklama istenen paragraf model servisine gider; sayfa bunu yazar.
