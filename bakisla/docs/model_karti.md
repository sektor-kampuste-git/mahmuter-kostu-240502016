# Model kartı: Bakışla Okuma Asistanı

| Alan | Değer |
|---|---|
| Sahip | Mahmut Er |
| Tarih | 25 Aralık 2026 |
| **Amaç** | Türkçe bir metinde zorlanılan paragrafı sade dille açıklamak. Tıbbi, hukuki ya da sınav değerlendirmesi amaçlı **değildir**. |
| **Temel model** | OpenAI `gpt-oss-20b` (Apache 2.0, açık ağırlıklı), düşünme düzeyi `low`, Ollama ile bu bilgisayarda. Model eğitilmedi. |
| **Prompt ve kurallar** | `core/explanation.py`; sürümü commit geçmişidir |
| **Girdi** | Zorlanılan paragraf, belgedeki en ilgili en fazla 3 paragraf, bakış süresi ve geri dönüş sayısı |
| **Çıktı** | `Explanation`: zor kısımlar, açıklama, kaynak paragraflar |
| **Değerlendirme** | `evals/sonuc.json` (34 vaka); özeti README'de |
| **Güvenlik önlemleri** | Talimat kalıbı ayıklama, etiketleme, sayı, kaynak, bağlantı, uzunluk ve ters anlam denetimi, araç yok, geçmeyen cevap gösterilmez |
| **İzleme** | `izler/GÜN.jsonl`: durum, deneme, token, süre, USD, paragraf numaraları. Metin yok. |
| **Maliyet tavanı** | Günde 0,50 USD (`BAKISLA_LLM_DAILY_BUDGET_USD`), cevap başına 1.500 token, en fazla 2 deneme |
| **İnsan gözetimi** | Kullanıcı istemeden açılmaz; asıl metin açıklamanın üstünde durur |
| **Bilinen sınırlar** | README, "Bilinen sınırlamalar" |

| Sürüm | Tarih | Ne değişti |
|---|---|---|
| 1 | 9.12.2026 | Yerel modelle serbest metin açıklama |
| 2 | 25.12.2026 | Denetimli JSON cevap, kaynak paragraf, belge içi arama, talimat ayıklama, kayıt, ölçüm seti, ikinci sağlayıcı arayüzü |
