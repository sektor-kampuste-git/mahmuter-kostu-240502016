# Kullanım senaryosu: Bakışla Okuma Asistanı

## 1. Problem
- **Kim:** Zor bir metni okurken takılan öğrenci; özellikle ellerini kullanamayan ya da o an kullanmak istemeyen biri.
- **Bugün:** Takılan kişi okumayı bırakır, telefona ya da başka bir pencereye geçip arar ve kaldığı yeri kaybeder.
- **Ölçülmeyen:** Bunun kaç dakika kaybettirdiği. Pilotta ölçülecek ilk sayı budur.

## 2. Çözüm
Kamera hangi paragrafa ne kadar bakıldığını ölçer → paragrafa beklenenden çok uzun bakılır ya da üç kez dönülürse model
o paragrafı arka planda hazırlar → kullanıcı butona bakarsa açıklama açılır.

- **Model nerede yok:** Göz takibi, takılmayı anlama, ilgili paragrafı bulma (BM25) ve cevabın denetimi kodla yapılır.
- **Neden model var:** Kullanıcının kendi belgesinde önceden yazılmış sade anlatım olamaz.

## 3. Veri
- Örnek metinler: `data/dersler.json` ve `data/belgeler/ornek_dolasim_sistemi.txt`; bu proje için yazıldı.
- Kullanıcının belgesi kendi bilgisayarında kalır, repoya girmez.
- Kamera görüntüsü yalnızca bellekte işlenir, kaydedilmez. Kalibrasyonda yalnızca sayılar saklanır ve kapatılabilir.

## 4. Maliyet ve getiri
- Maliyet hesabı `README.md`, "Maliyet" bölümündedir.
- **Getiri hesabı yapılmadı.** Kazanılan süre ölçülmeden yazılacak bir geri ödeme süresi uydurma olurdu.

## 5. Risk, yönetişim ve hukuk
- **EU AI Act:** Yüksek riskli olmadığı değerlendirildi. Ek III'ün eğitim başlığı öğrenci kabulü, öğrenme çıktısının
  değerlendirilmesi, düzey belirleme ve sınav gözetimini kapsar. Bakışla not vermez, karar almaz ve okuma verisini kimseye
  göndermez. Kullanıcı yapay zekâ çıktısı okuduğu için şeffaflık (madde 50) esas alındı; ekranda uyarı var.
- **Dikkat edilecek sınır:** Tüzük, okulda ve işyerinde biyometrik veriden *duygu* çıkarımını yasaklar (madde 5). Bakışla
  duygu tahmin etmez; "zorlandı" kararı yalnızca süre ve geri dönüş sayısıdır. Bir okul bu veriyi öğrenci izlemek için
  kullanmak isterse sınıflandırma yeniden yapılmalıdır. Bu bir hukuki görüş değildir.
- **Tarihler:** Digital Omnibus (AB 2026/1744) Ek III yükümlülüklerini 2 Aralık 2027'ye erteledi.
  [Kaynak](https://www.cuatrecasas.com/en/global/intellectual-property/art/digital-omnibus-ai-has-been-published)
- **KVKK:** Yüz görüntüsü kimlik tanımak için kullanılmaz ve saklanmaz. Varsayılan ayarda metin bilgisayardan çıkmaz.
  İnternetteki model `BAKISLA_LLM_ALLOW_REMOTE=1` ile açılırsa zorlanılan paragraf ve ilgili en fazla üç paragraf
  sağlayıcıya gider; seçim ekranı bunu yazar. Uygulama metindeki kişisel veriyi maskelemez.
- **Tarayıcı sayfası:** Sunucuda yerel model olmadığı için paragraf her zaman model servisine gider. Sayfa bunu üstte
  yazar, yüklenen belgeyi saklamaz.
- **İnsan kararı:** Açıklama kendiliğinden açılmaz, kullanıcı isterse açılır. Asıl metin hep üstte durur. Modelin
  çalıştırabildiği hiçbir işlem yoktur.
- **Injection:** Talimat kalıbı taşıyan bölüm çıkarılır, metin etiket içinde veri olarak verilir, cevap kodla denetlenir.
  Kalıba uymayan ifadeler kaçabilir; ölçümü `evals/sonuc.json` dosyasındadır.

## 6. Sahiplik ve durdurma
- Ürün ve teknik sahip: Mahmut Er.
- **Pilot planı (yapılmadı):** Beş öğrenciyle aynı metni asistanla ve asistansız okutup süreyi ve anlama sorularını karşılaştırmak.
- **Durdurma:** Metinle çelişen bir açıklama bildirilirse vaka ölçüme eklenir. `BAKISLA_LLM_ENABLED=0` modeli kapatır,
  uygulamanın geri kalanı çalışmaya devam eder.
