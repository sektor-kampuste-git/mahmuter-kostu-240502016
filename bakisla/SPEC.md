# Okuma Asistanı: ne yapmalı, ne yapmamalı

Bu belge, Bakışla'nın yapay zekâ kullanan tek bölümü olan Okuma Asistanı içindir. Göz takibi ve diğer modlar
`docs/kod-aciklamasi.md` dosyasında anlatılır.

## Amaç
Okuyan kişi bir paragrafta takıldığında bunu bakışından anlamak ve ellerini kullanmadan, metne sadık, kısa ve
kaynağı belli bir açıklama göstermek.

## Kabul ölçütleri
- [x] K1. Model cevabı şemaya uyar; uymayan ya da kuralları çiğneyen cevap ekrana gelmez.
- [x] K2. Açıklamanın altında dayandığı paragraflar yazar; modele verilmeyen paragraf kaynak gösterilemez.
- [x] K3. Ekranda model adı, token, süre ve maliyet görünür; her çağrı `izler/` klasörüne metinsiz kaydedilir.
- [x] K4. Belgeye gizlenmiş bilinen talimat kalıpları modele gitmez ve kullanıcıya bildirilir.
- [x] K5. Sağlayıcı yalnızca `.env` ile değişir. İnternetteki model açıkça izin verilmeden kullanılmaz.
- [x] K9. Açıklama bölümü aynı kodla tarayıcıda da açılır (`web/app.py`).
- [x] K10. Tarayıcı sayfası herkese açık bir adreste yayındadır (https://jukcgxarabp9znzwwoxhxv.streamlit.app).
- [x] K6. Aynı kod en az bir bulut sağlayıcısıyla da ölçülür (Groq, 26/34).
- [ ] K7. Testler ve ölçüm GitHub Actions'ta yeşildir (testler CI'da geçti; model ölçümü anahtar eklenmediği için CI'da henüz koşmadı).
- [x] K8. Hakem model insan etiketleriyle karşılaştırılır (`tools/okuma_eval.py --etiketle`; uyum 17/22).

## Kapsam dışı
- Serbest sohbet, sınav ya da ödev cevabı yazma, öğrenciyi puanlama.
- Modele araç ya da yetki verme (dosya silme, mesaj gönderme gibi).
- Okuma verisini öğretmene ya da başka birine gönderme.
