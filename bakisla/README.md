# Bakışla

Normal bir laptop kamerasıyla ekranda nereye baktığınızı tahmin eden ve
ellerinizi kullanamadığınız anlarda sadece bakarak işlem yapmanızı sağlayan
bir masaüstü uygulaması. Her şey bilgisayarda çalışır; internet, bulut servisi
veya ücretli bir API kullanılmaz. Okuma Asistanı'ndaki açıklamaları da bilgisayarda
çalışan yerel bir dil modeli (Ollama) üretir.

Kullanım senaryoları:

| Mod | Kimin için | Durum |
|---|---|---|
| Tarif Asistanı | Yemek yaparken elleri hamurlu/ıslak olanlar | Hazır |
| Nota Çevirici | Enstrüman çalarken sayfa çeviremeyen müzisyenler | Hazır |
| Okuma Asistanı | Ders metninde zorlandığı yeri fark ettirmek isteyen öğrenciler | Hazır |
| Konuşma Panosu | Konuşamayan ya da o an sesini kullanamayan kişiler | Hazır |

## Geliştirme aşamaları

- [x] **Aşama 1:** Ortak altyapı (kamera, iris takibi, 9 noktalı kalibrasyon, yumuşatma, bakarak seçim) ve ana menü
- [x] **Aşama 2:** Tarif Asistanı
- [x] **Aşama 3:** Nota Sayfası Çevirici
- [x] **Aşama 4:** Okuma Asistanı
- [x] **Aşama 5:** Benzer projelerden öğrenilenler: akan sayfa, kaldığın yer, göz kapatma hareketleri,
  göz molası, sesli tarif, porsiyon hesabı ([ayrıntı](#benzer-projelerden-öğrenilenler))
- [x] **Aşama 6:** Konuşma Panosu

## Klasör yapısı

```
bakisla/
├── main.py               Giriş noktası: ayarları yükler, uygulamayı başlatır
├── app.py                Ana döngü, ekran geçişleri, klavye kısayolları
├── config.py             Ayarlar (.env / ortam değişkenleri)
├── requirements.txt
├── .env.example          Örnek ayar dosyası
├── core/                 Arayüzden bağımsız mantık
│   ├── camera.py         Webcam açma / kare okuma (OpenCV)
│   ├── eye_tracker.py    MediaPipe ile yüz noktaları ve iris konumu (ayrı thread)
│   ├── gaze_mapper.py    İris + baş dönüşü + göz kapağı -> ekran koordinatı (polinom regresyon)
│   ├── screen_geometry.py  Ekranın cm boyutu ve kameranın yeri (deneysel ışın modeli için)
│   ├── gaze_tracker.py   Bakış takibi: eşleme + kayma düzeltme + yumuşatma + yüz kaybı kontrolü
│   ├── drift.py          Kayma düzeltme (hızlı düzelt, seçimlerden öğrenme)
│   ├── pose_monitor.py   Duruş izleme: baş kalibrasyondaki yerden ne kadar uzaklaştı
│   ├── preferences.py    Ayarlar ekranındaki tercihleri kaydetme/okuma
│   ├── smoothing.py      Titreme azaltma (medyan + üstel ortalama)
│   ├── dwell.py          Bakarak seçim zamanlayıcısı
│   ├── eye_gestures.py   Yarı kapalı göz karelerini ayıklama, göz kapatma hareketleri
│   ├── eye_health.py     Ekrana bakma süresi, göz kırpma sıklığı, mola zamanı
│   ├── speech.py         Türkçe Windows sesiyle sesli okuma
│   ├── phrases.py        Konuşma Panosu'nun konu ve cümlelerini okuma
│   ├── recipes.py        Tarif dosyasını okuma ve doğrulama
│   ├── countdown.py      Mutfak zamanlayıcıları (aynı anda en fazla 3)
│   ├── portions.py       Malzeme miktarlarını porsiyona göre çarpma
│   ├── half_page.py      Akan sayfa: notanın okunmayan yarısını yenileme
│   ├── sheet_pages.py    Nota sayfalarını resim/PDF'ten okuma
│   ├── lessons.py        Ders metnini okuma ve doğrulama
│   ├── reading_tracker.py  Paragraf bazında bakış süresi ve geri dönüş sayımı
│   ├── bookmarks.py      Metinlerde kalınan yeri hatırlama
│   ├── documents.py      Kullanıcı belgesini (TXT, MD, PDF) okuma ve paragraflara bölme
│   ├── llm.py            Dil modeline bağlanma (Ollama ya da OpenAI uyumlu servis), iş kuyruğu
│   ├── explanation.py    Açıklamanın şeması, denetim kuralları ve modele giden istek
│   ├── search.py         Belgede ilgili paragrafları bulma (BM25)
│   ├── usage_log.py      Token, süre ve maliyet kaydı
│   └── validation.py     Doğruluk testi: protokol, rastgele hedefler, kayıt biçimi
├── ui/                   Çizimle ilgili parçalar
│   ├── theme.py          Renkler ve yazı tipleri
│   ├── widgets.py        Bakarak seçilen buton, ilerleme halkası, imleç, uyarı, duruş göstergesi
│   ├── icons.py          Menüdeki çizgi ikonlar (tencere, nota, kitap, dişli...)
│   ├── demos.py          Kalibrasyon anlatımındaki canlandırmalar
│   └── sound.py          Zamanlayıcı bitince çalan uyarı sesi
├── screens/              Her ekran ayrı dosyada
│   ├── base.py           Ortak Screen ve ModeScreen ("Menü" butonu) sınıfları
│   ├── intro.py          Açılış: kamera önizlemesi ve oturuş talimatları
│   ├── calibration.py    Adım adım anlatımlı kalibrasyon: 9 nokta + baş hareketi + 4 kontrol noktası
│   ├── menu.py           Ana menü
│   ├── recipe.py         Mod 1: Tarif Asistanı
│   ├── sheet_music.py    Mod 2: Nota Sayfası Çevirici
│   ├── reading.py        Mod 3: Okuma Asistanı ve özet ekranı
│   ├── speech_board.py   Mod 4: Konuşma Panosu
│   ├── validation.py     Doğruluk testi ekranı (V)
│   ├── settings.py       Ayarlar ekranı (bakarak değiştirilen tercihler)
│   ├── eye_break.py      Göz molası: ekrana bakılmadığı sürece ilerleyen 20 saniye (B)
│   └── quick_fix.py      Hızlı düzelt: bir noktaya bakarak kaymayı sıfırlama (R)
├── data/
│   ├── tarifler.json     Örnek tarifler (Mercimek Çorbası, Menemen)
│   ├── dersler.json      Örnek ders metni (Fotosentez, 5 paragraf)
│   ├── cumleler.json     Konuşma Panosu'nun hazır cümleleri (6 konu, 36 cümle)
│   ├── belgeler/         Okuma Asistanı'na yüklenen belgeler (örnek: Dolaşım Sistemi)
│   └── notalar/          Örnek nota sayfaları (3 sayfa PNG)
├── web/                  Okuma Asistanı'nın tarayıcıda açılan sayfası (Streamlit)
├── tools/
│   ├── okuma_eval.py         Okuma Asistanı'nın ölçümü (34 vaka)
│   ├── ornek_nota_uret.py    Örnek nota sayfalarını üreten araç
│   └── kalibrasyon_analiz.py Kalibrasyon ve doğruluk testi kayıtlarını analiz eder
├── evals/                Ölçüm vakaları ve üç ölçümün sonuçları
├── tests/                Çekirdek mantığın birim testleri
├── models/
│   └── face_landmarker.task   MediaPipe'ın hazır yüz/iris modeli
└── docs/
    └── kod-aciklamasi.md      Her bölümün sunum için açıklaması
```

## Kurulum (Windows)

1. **Python'u kurun.** [python.org](https://www.python.org/downloads/windows/) adresinden
   Python 3.12'yi indirin. Kurulumun ilk ekranında **"Add python.exe to PATH"** kutusunu işaretleyin.
   (MediaPipe henüz her yeni Python sürümünü desteklemeyebiliyor; 3.10, 3.11 veya 3.12 kullanın.)
2. **Projeyi indirin.** GitHub'da `Code > Download ZIP` ile indirip bir klasöre çıkarın
   ya da `git clone` kullanın.
3. **Komut satırını açın.** `bakisla` klasörüne girin, adres çubuğuna `powershell` yazıp Enter'a basın.
4. **Sanal ortam oluşturun:**
   ```powershell
   py -3.12 -m venv .venv
   ```
5. **Kütüphaneleri kurun** (ilk seferde birkaç dakika sürebilir):
   ```powershell
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
6. **Çalıştırın:**
   ```powershell
   .venv\Scripts\python main.py
   ```

Uygulama tam ekran açılır. Pencerede çalıştırmak isterseniz `.env.example` dosyasını
`.env` adıyla kopyalayıp `BAKISLA_FULLSCREEN=0` yapın.

Yüz modeli (`models/face_landmarker.task`) repoda hazır geldiği için kurulumdan sonra
internet bağlantısı gerekmez.

### Okuma Asistanı için yerel dil modeli (isteğe bağlı)

Okuma Asistanı, zorlandığınız paragrafı bilgisayarınızda çalışan bir dil modeline o anda
düşündürerek açıklar. Model kurulu değilse uygulama yine çalışır; sadece hazır açıklaması olan
derslerde o açıklamalar gösterilir.

1. [ollama.com](https://ollama.com/download) adresinden Ollama'yı kurun (ücretsiz, açık kaynak).
2. Modeli bir kez indirin (~13 GB; indirmeden sonra internet gerekmez):
   ```powershell
   ollama pull gpt-oss:20b
   ```
3. Ollama arka planda çalışıyor olmalı (kurulumdan sonra kendiliğinden başlar; başlamadıysa
   `ollama serve`). Uygulama modeli kendisi bulur ve belleğe alır.

Test edilen donanım: Intel i7-13650HX, 48 GB RAM, RTX 4050 (6 GB). Model 6 GB'a sığmadığı için
bir kısmı işlemcide çalışır; süreler "Değerlendirme" bölümündedir. Daha zayıf bir bilgisayarda
`.env` içinde `BAKISLA_LLM_MODEL` ile daha küçük bir model seçilebilir (düşünmeyen modeller
için `BAKISLA_LLM_THINK=off`).

## Kullanım

1. Açılışta kamera görüntünüz ve göz noktalarınız görünür. Yerinizi ayarlayın; hazır olunca
   Boşluk'a basın ya da ses duyana kadar (2 saniye) gözlerinizi kapatın. Siz söylemeden hiçbir şey başlamaz.
2. Kalibrasyon 4 adımdır. **Her adımdan önce** ne yapacağınız yazıyla ve küçük bir canlandırmayla
   anlatılır; hazır olduğunuzu yine aynı şekilde bildirirsiniz, noktanın yanında 3-2-1 sayılır ve adım başlar:
   1. **Noktayı gözünüzle izleyin:** 9 nokta sırayla çıkar, başınız sabit kalır.
   2. **Başınızı sağa ve sola çevirin:** gözünüz ortadaki noktada kalır.
   3. **Başınızı kaldırın ve eğin:** gözünüz yine noktadadır.
   4. **4 kontrol noktası:** programın ne kadar doğru tahmin ettiği ölçülür.

   Baş hareketinde noktanın yanındaki çizgi başınızın yönünü gösterir; iki halka da dolunca adım biter.
   Az çevirmek yeter (~10°); çizginin kırmızı ucuna geçerseniz "Fazla oldu" uyarısı çıkar, biraz geri gelin. Bu adımlar, başınızı çevirdiğinizde imlecin kaymamasını sağlar. Ölçüm toplam 40-45 saniye
   sürer, göz kırpmanız sorun değil. Anlatımları zaten biliyorsanız `A` ile atlayabilirsiniz.

   ![Kalibrasyonun ikinci adımının anlatımı](docs/ekran_kalibrasyon_anlatimi.png)
3. Sonuç ekranında ortalama sapma ve kontrol noktalarında nereye bakıldığı (halka) ile
   programın tahmini (dolu nokta) gösterilir. Boşluk ile beklemeden devam edebilirsiniz.
4. Ardından ana menü açılır. Yeşil daire baktığınız yeri gösterir.
   Bir kutuya bakmaya devam ettikçe halka dolar, dolunca seçim yapılır.
5. Modlarda sol üstteki **Menü** butonuna 2 saniye bakarak ana menüye dönersiniz.
6. Ana menünün alt sırasında **Ayarlar**, **Göz molası**, **Hızlı düzelt** ve
   **Yeniden kalibre et** butonları vardır.

| Tuş | İşlev |
|---|---|
| `C` | Yeniden kalibre et |
| `M` | Ana menüye dön |
| `Q` / `Esc` | Çıkış |
| `+` / `-` | Seçim süresini 0.25 sn artır / azalt |
| `R` | Hızlı düzelt: ortadaki noktaya 1 saniye bakarak kaymayı sıfırla |
| `P` | Bakışla seçimi duraklat / sürdür |
| `B` | Göz molası |
| `T` | Fare modu: bakış yerine fare imleci kullanılır (kamerasız test için) |
| `V` | Doğruluk testi (kalibrasyondan sonra; aşağıya bakın) |
| `Boşluk` | Açılışta ve kalibrasyon anlatımlarında "hazırım" |
| `A` | Kalibrasyonda kalan anlatımları atla |

### Gözleri kapatarak kontrol

Uzun süre bir yere bakmak (ör. tarifi düşünmek) istemeden seçim yapabilir. Bunun için:

- **2 saniye kapatmak** bakışla seçimi duraklatır; kısa bir ses duyunca gözünüzü açabilirsiniz.
  İçerik ekranda kalır, hiçbir buton dolmaz. Devam etmek için alttaki kutuya bakın ya da yine 2 saniye kapatın.
- **0,6-1,5 saniye kapatmak** baktığınız butonu hemen seçer. Bu varsayılan olarak kapalıdır;
  Ayarlar > Göz kapatma > "seç ve duraklat" ile açılır.

Normal göz kırpma (0,5 saniyeden kısa) hiçbir şey yapmaz. Başınız aşağı eğikken ve Nota Çevirici'de
bu hareketler çalışmaz, çünkü tezgâha ya da enstrümana bakan göz kameraya kapalı görünür.

### Göz molası

20 dakika ekrana bakınca (yalnızca gerçekten bakılan süre sayılır) uygulama mola önerir.
Mola ekranındaki 20 saniye **yalnızca siz ekrana bakmıyorken** ilerler: başınızı çevirip uzağa bakın
ya da gözlerinizi kapatın, bitince ses çalar. Kendiliğinden 20 saniye uzaklaştıysanız mola yapmış
sayılırsınız. Süre `.env` içinde `BAKISLA_BREAK_MINUTES` ile değişir.

## Doğruluk testi (V)

Kalibrasyonun zamanla ve duruş değişince ne kadar bozulduğunu ölçer. Kalibrasyondan hemen
sonra `V` tuşuna basın ve ekrandaki listeyi takip edin:

1. **Hemen:** Boşluk ile başlatın, 10 noktaya bakın (yaklaşık 25 saniye).
2. **2. dakika:** Kalibrasyondan 2 dakika sonra ses çalar. `V` ile dönüp Boşluk ile başlatın.
3. **5. dakika:** Aynı şekilde 5. dakikada.
4. **Öne / arkaya eğilerek:** İlk 5 noktada hafifçe öne eğilin, sonra arkaya yaslanın.
5. **Sağa / sola kayarak:** İlk 5 noktada sandalyede hafifçe sola, sonra sağa kayın.

Turlar arasında uygulamayı normal kullanabilirsiniz. Bu testte imleç gizlidir; noktalara bakın,
imleci aramayın. Sonuçlar `kalibrasyon_kayitlari/` klasörüne yazılır ve şu komutla incelenir:

```powershell
.venv\Scripts\python tools\kalibrasyon_analiz.py
```

## Mod 1: Tarif Asistanı

1. Menüden **Tarif Asistanı** kutusuna bakın, sonra yapmak istediğiniz tarifin kutusuna bakın.
2. İlk sayfada malzemeler listelenir. Sağ alttaki **Sonraki** butonuna bakarak adımlara geçin,
   sol alttaki **Önceki** ile geri dönün. Malzeme sayfasında sol alt buton **Tarifler** listesine döndürür.
3. Süresi olan adımlarda sağ üstte **Zamanlayıcı** çıkar. Ona bakınca geri sayım başlar.
   Geri sayım siz başka adımlara, hatta ana menüye geçseniz de devam eder. Aynı anda en fazla
   3 zamanlayıcı çalışabilir (çorba kaynarken pilav demlensin); diğerleri kutunun altında görünür.
   İptal etmek için kutuya 3 saniye bakın (yanlışlıkla iptal olmasın diye daha uzun).
4. Süre dolunca üç kısa bip sesi çalar ve kutu kırmızıya döner. Kapatmak için kutuya bakın.
   Kimse kapatmazsa ses bir dakika boyunca 3 saniyede bir tekrarlanır.
5. Malzeme sayfasında alttaki **porsiyon** kutusuna her bakışta miktarlar 1½ kat, 2 kat, yarım ve
   özgün tarif arasında değişir ("2 yemek kaşığı" -> "3 yemek kaşığı"). Adım metnindeki sayılar
   değiştirilmez; adımda ölçü geçiyorsa altta hatırlatma çıkar.
6. Her adım Türkçe sesle okunur; mutfakta göz çoğu zaman ekranda değil tezgâhtadır. Windows'ta kurulu
   Türkçe ses kullanılır, internet gerekmez. Ses yoksa uygulama yazıyla devam eder (Ses eklemek için:
   Windows Ayarlar > Saat ve dil > Konuşma). Kapatmak için Ayarlar > Sesli okuma.

Okunan metin hep ekranın ortasındadır, butonlar köşelerdedir. Böylece adımı okurken
bakış butonlara kaymaz. Bir butonla seçim yaptıktan sonra gözünüzü butondan ayırmadan
aynı buton tekrar seçilmez; yani "Sonraki"ye bakmaya devam ederseniz adımlar art arda atlanmaz.

### Kendi tarifinizi eklemek

`data/tarifler.json` dosyasına yeni bir kayıt ekleyin. `sure_dakika` isteğe bağlıdır,
ondalık da olabilir (`0.5` = 30 saniye):

```json
{
  "ad": "Haşlanmış Yumurta",
  "porsiyon": "1 kişilik",
  "malzemeler": ["2 adet yumurta", "Su"],
  "adimlar": [
    {"metin": "Yumurtaları tencereye koyup üzerini geçecek kadar su ekleyin."},
    {"metin": "Su kaynayınca rafadan için bekleyin.", "sure_dakika": 4}
  ]
}
```

Adı veya adımı olmayan kayıtlar atlanır. Dosya bozuksa program kapanmaz, ekranda hata mesajı gösterir.

## Mod 2: Nota Sayfası Çevirici

1. Menüden **Nota Çevirici** kutusuna bakın. `data/notalar/` klasöründeki notalar açılır.
2. Sayfa, ekranın yüksekliğine sığacak şekilde ortada gösterilir.
3. Sağ alt köşedeki **Sonraki** bölgesine 2 saniye bakınca sayfa ilerler,
   sol alt köşedeki **Önceki** bölgesine bakınca geri döner.
4. Sayfa çevrilince yeni sayfa yana kayarak gelir ve sağ üstteki sayfa numarası
   bir saniye yeşil yanar; böylece çevirmenin gerçekleştiği göz ucuyla bile fark edilir.

**Yanlış çevirmeyi önlemek için:** Müzisyen son satırları okurken bakışı sayfanın alt ortasındadır.
Çevirme bölgeleri ise sayfanın dışında, ekranın en köşesinde ve küçüktür. Bu modda bekleme süresi
de genel ayardan bağımsız olarak 2 saniyedir (`BAKISLA_SHEET_DWELL_SECONDS`).
İlk sayfada "Önceki", son sayfada "Sonraki" bölgesi kapanır.

Klavye veya Bluetooth sayfa çevirme pedalı ile de kullanılabilir: `→` / `PageDown` / `Boşluk` sonraki,
`←` / `PageUp` önceki sayfa.

### Akan sayfa: hiç buton kullanmadan çevirme

![Akan sayfa: üstte 2. sayfa, altta okunmakta olan 1. sayfa](docs/ekran_akan_sayfa.png)

Soldaki **Akan sayfa** kutusuyla açılır. Siz sayfanın alt yarısını okurken üst yarı bir sonraki
sayfanın üstüyle değişir; gözünüz yukarı dönünce alt yarı da yenilenir. **Okuduğunuz yarı hiçbir zaman
değişmez.** Bölme çizgisi iki dizek arasındaki boşluğa yerleştirilir. Notadan gözünüzü ayırınca
(enstrümana, seyirciye) hiçbir şey değişmez. Başa dönüş (röpriz) olan parçalarda **Önceki** kutusu
sayfanın tamamını geri getirir.

### Kendi notalarınızı eklemek

`data/notalar/` klasörüne şunlardan birini koyun:
- **PDF:** Klasörde PDF varsa o kullanılır (birden fazlaysa alfabetik olarak ilki).
- **Resimler (PNG/JPG):** PDF yoksa resimler dosya adına göre sıralanır. Sıralama sayıları doğru
  anlar: `sayfa2.png`, `sayfa10.png`'den önce gelir.

Notalar başka bir klasördeyse `.env` içinde `BAKISLA_SHEET_DIR` ile yolunu verebilirsiniz.
Repodaki örnek sayfalar telif sorunu olmasın diye `tools/ornek_nota_uret.py` ile çizilmiş
Do majör alıştırmalarıdır.

## Mod 3: Okuma Asistanı

1. Menüden **Okuma Asistanı** kutusuna bakın. Seçim ekranında hazır dersler ve
   `data/belgeler/` klasöründeki belgeler listelenir; okumak istediğinize bakın.
   **Kendi metninizi okumak için** TXT, MD veya PDF dosyasını uygulama penceresine sürükleyip
   bırakın: belge hemen açılır ve bir sonraki sefer listede görünür.
2. Paragraflar alt alta, aralarında geniş boşlukla gösterilir. Metin ekrana sığmazsa
   sayfalara bölünür; sağ alttaki **Sonraki** ile ilerlenir, son sayfada buton **Okumayı bitir** olur.
3. Program her paragraf için şunları ölçer:
   - **Bakış süresi:** bakışın o paragrafta kaldığı toplam süre.
   - **Geri dönüş:** daha aşağıdaki bir paragraftan bu paragrafa geri dönülme sayısı.
4. Okunduğu düşünülen paragrafın solunda yeşil bir çizgi görünür; takibin çalıştığını buradan görebilirsiniz.
5. Bir paragrafta zorlandığınız anlaşılırsa yanında **Daha basit anlatayım mı?** butonu çıkar:
   - paragrafa beklenen okuma süresinin 2 katından uzun bakıldıysa, veya
   - paragrafa 3 veya daha fazla kez geri dönüldüyse.

   Zorlandığınız anlaşıldığı anda yerel dil modeli o paragrafı **arka planda düşünmeye başlar**;
   butonun altında "model düşünüyor..." ve sonra "açıklama hazır" yazar. Butona bakınca
   açıklama görünümü açılır:
   - Üstte paragraf durur; modelin zor bulunabilecek bulduğu kısımların altı çizilir.
   - Altta modelin açıklaması durur. Açıklama önce kodla denetlenir, geçerse gösterilir; üstünde dayandığı
     paragraflar, token, süre ve maliyet yazar.
   - **D** tuşu modelin düşüncesini gösterir (sunumda modelin nasıl düşündüğünü göstermek için).
   - **Daha da basit** (sol alt) aynı paragrafı daha kısa ve daha basit cümlelerle yeniden anlattırır.
   - **Metne dön** (sağ alt) okumaya geri döndürür.

   Model çalışmıyorsa ve ders için hazır bir basit anlatım varsa o gösterilir.
6. Okuma bitince özet ekranı her paragraf için bakış süresini çubuk olarak gösterir.
   Dikey çizgi beklenen okuma süresidir; zorlanılan paragraflar kırmızı çizilir.

**Kaldığınız yer:** Ekrandan uzaklaşıp döndüğünüzde en son okuduğunuz paragraf birkaç saniye
"Burada kalmıştınız" diye işaretlenir. Metni kapatıp sonra açarsanız aynı yerden devam edersiniz
(yalnızca başlık ve paragraf numarası `okuma_yerleri.json` dosyasında tutulur, repoya gitmez).

![Burada kalmıştınız işareti ve okuma odağı](docs/ekran_kaldiginiz_yer.png)

**Okuma odağı** (Ayarlar'dan açılır): okunmayan paragraflar soluklaşır, göz satır atlamasın diye.

**Beklenen okuma süresi** kelime sayısından hesaplanır: dakikada 180 kelime varsayılır
(`BAKISLA_READING_WPM`). 45 kelimelik bir paragraf için beklenen süre 15 saniye,
yardımın çıkacağı süre 30 saniyedir. Çok kısa paragraflarda yardım 8 saniyeden önce çıkmaz.

### Tarayıcı sayfası

Okuma Asistanı'nın açıklama bölümü tarayıcıda da açılır. Aynı `core/` kodunu kullanır; kamera yoktur, paragrafı siz seçersiniz.

```powershell
py -3.12 -m venv .venv-web
.venv-web\Scripts\python -m pip install -r web/requirements.txt
.venv-web\Scripts\python -m streamlit run web/app.py
```

Yayınlama adımları: [docs/yayinlama.md](docs/yayinlama.md)

### Kendi metninizi eklemek

En kolayı belgeyi pencereye bırakmak ya da `data/belgeler/` klasörüne koymaktır. Belge,
ekrana ve göz takibine uygun boyutta paragraflara otomatik bölünür (çok kısa satırlar
birleştirilir, uzun paragraflar cümle sınırından bölünür, PDF'te her sayfada tekrar eden
üst/alt bilgiler atılır). Taranmış (görüntüden oluşan) PDF'lerde metin olmadığı için okunamaz.

Hazır bir ders yazmak isterseniz `data/dersler.json` dosyasına ekleyin. `basit` alanı, yerel
model çalışmadığında gösterilecek yedek açıklamadır:

```json
{
  "baslik": "Hücre Zarı",
  "aciklama": "Biyoloji · 9. sınıf",
  "paragraflar": [
    {"metin": "Hücre zarı, seçici geçirgen bir yapıdır...", "basit": "Hücre zarı bir kapı gibidir..."}
  ]
}
```

## Mod 4: Konuşma Panosu

Konuşamayan ya da o an sesini kullanamayan biri, baktığı cümleyi bilgisayara söyletir.

![Konuşma Panosu: İhtiyaçlar konusu](docs/ekran_konusma_panosu.png)

1. Menüden **Konuşma Panosu** kutusuna, sonra bir konuya bakın (İhtiyaçlar, Sağlık, Konuşma, Duygular, Sohbet, Ev).
2. Bir cümleye bakın: Türkçe sesle söylenir ve üstte büyük yazıyla kalır; karşınızdaki duymadıysa okuyabilir.
3. **Evet** ve **Hayır** her sayfada açıktır. Karışmasınlar diye ekranın birbirinden en uzak iki köşesindedirler.
4. **Dikkat çek** (sağ üst, 2 saniye) önce zil çalar, sonra "Bakar mısınız?" der.
5. **Tekrar söyle** son cümleyi yineler, **Konular** listeye döndürür.

Dinlenmek için gözlerinizi 2 saniye kapatın ya da `P` tuşuna basın; pano duraklar.
Türkçe Windows sesi yoksa ya da Ayarlar > Ses kapalıysa cümleler yalnızca yazıyla gösterilir.

> Konuşma Panosu bir ders projesidir, tıbbi cihaz değildir. Acil durumda tek iletişim yolu olarak kullanılmamalıdır.

### Kendi cümlelerinizi eklemek

`data/cumleler.json` dosyasını aynı klasöre `cumlelerim.json` adıyla kopyalayıp değiştirin. Bu dosya
varsa hazır cümlelerin yerine o kullanılır ve repoya gitmez; isim, hastalık gibi kişisel bilgiler sizde kalır.

```json
{
  "konular": [
    {
      "ad": "Ailem",
      "cumleler": [
        {"kisa": "Çay", "cumle": "Birlikte çay içelim mi?"},
        "Biraz dinlenmek istiyorum."
      ]
    }
  ]
}
```

En fazla 6 konu ve konu başına 6 cümle gösterilir; daha küçük kutuları webcam'le tutturmak zor olurdu.
Dosyada hata varsa hazır cümleler açılır ve hatanın nedeni ekranda yazar.

## Başınızı çevirip geri döndüğünüzde

Mutfakta ya da çalarken ekrandan başınızı çevirmeniz normaldir. Uygulama bunu şöyle karşılar:

1. Yüz kameradan çıkınca üstte uyarı belirir ve yüz geri gelene kadar hiçbir seçim yapılmaz.
2. Yüz geri gelince ilk 0,35 saniye bakış noktası kullanılmaz; yüz yeniden bulunurken ilk kareler
   sıçrayabilir ve imleç bir an yanlış bir butona düşebilir.
3. Başınız kalibrasyondaki yerden belirgin uzaklaştıysa (2 cm kayma, 8° dönme ya da %12 yaklaşma)
   üstte bir **duruş göstergesi** çıkar: halka kalibrasyondaki yerinizi, nokta şu anki başınızı
   gösterir ve "Biraz sağa kayın" gibi bir yön yazar. Noktayı halkaya getirince uyarı kaybolur.
4. Yüzünüz 1,5 saniyeden uzun kaybolup geri geldiyse **Dönünce düzelt** kendiliğinden açılır
   ("Tekrar hoş geldiniz"): ortadaki noktaya 1 saniye bakarsınız, imleç yeni oturuşunuza göre
   ayarlanır ve kaldığınız ekrana dönersiniz. Kayıtlarda farklı bir oturuşta hata ~310 px'e
   çıkıyor, bu düzeltme onu ~200 px'e indiriyordu. Ayarlar'dan kapatılabilir.
5. Hâlâ küçük bir kayma varsa **Hızlı düzelt** (`R` ya da menüdeki buton) aynı düzeltmeyi elle yapar.
   Yeniden kalibrasyondan çok daha kısadır.
6. **Kendini düzelt** açıkken her bakarak seçimde küçük kaymalar kendiliğinden düzeltilir (kullanıcı
   butonun ortasına bakıyordu varsayımıyla, sınırlı ve yavaşça).

## Ayarlar ekranı

Menüdeki **Ayarlar** butonuyla açılır; her tercih büyük bir karttır, karta bakınca değer bir
sonrakine geçer. İki sayfa vardır: **Bakış** ve **Modlar ve görünüm** (sağ üstten geçilir). Seçimler `kullanici_ayarlari.json` dosyasına kaydedilir (repoya gitmez) ve bir
sonraki açılışta hatırlanır.

| Tercih | Seçenekler |
|---|---|
| Seçim süresi | 1 – 3 saniye |
| İmleç hareketi | sakin / dengeli / hızlı |
| Bakış imleci | göster / gizle |
| İmleç boyutu | küçük / orta / büyük |
| Tema | açık / koyu |
| Ses | açık / kapalı |
| Duruş uyarısı | açık / kapalı |
| Kendini düzelt | açık / kapalı |
| Dönünce düzelt | açık / kapalı |
| Göz kapatma | kapalı / duraklat / seç ve duraklat |
| Sesli okuma (Tarif Asistanı) | açık / kapalı |
| Göz molası hatırlatması | açık / kapalı |
| Akan sayfa | açık / kapalı |
| Okuma odağı | açık / kapalı |

## Ayarlar

Ayarlar ortam değişkenlerinden okunur. En kolay yol `.env.example` dosyasını
`.env` olarak kopyalayıp düzenlemektir. `.env` dosyası `.gitignore` içinde olduğu için repoya gitmez.

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `BAKISLA_CAMERA_INDEX` | `0` | Kamera numarası |
| `BAKISLA_DWELL_SECONDS` | `1.5` | Bakarak seçim süresi (sn) |
| `BAKISLA_MENU_DWELL_SECONDS` | `2.0` | "Menü" butonu için süre (sn) |
| `BAKISLA_SHEET_DWELL_SECONDS` | `2.0` | Nota Çevirici'de sayfa çevirme süresi (sn) |
| `BAKISLA_SHEET_DIR` | `data/notalar` | Notaların okunduğu klasör |
| `BAKISLA_READING_WPM` | `180` | Okuma Asistanı'nda dakikada okunan kelime varsayımı |
| `BAKISLA_BREAK_MINUTES` | `20` | Kaç dakika ekrana bakınca göz molası önerilsin |
| `BAKISLA_DOCS_DIR` | `data/belgeler` | Okuma Asistanı belgelerinin klasörü |
| `BAKISLA_LLM_ENABLED` | `1` | `0` yapılırsa yerel dil modeli kullanılmaz |
| `BAKISLA_LLM_MODEL` | `gpt-oss:20b` | Ollama'daki model adı |
| `BAKISLA_LLM_THINK` | `low` | Düşünme düzeyi: `low`, `medium`, `high`, `off` |
| `BAKISLA_LLM_URL` | `http://127.0.0.1:11434` | Model servisinin adresi |
| `BAKISLA_LLM_PROVIDER` | `ollama` | `ollama` ya da `openai` (OpenAI uyumlu herhangi bir servis) |
| `BAKISLA_LLM_ALLOW_REMOTE` | `0` | `1` yapılmadıkça internetteki bir model kullanılmaz |
| `BAKISLA_LLM_API_KEY` | boş | İnternetteki servisin anahtarı; yalnızca `.env` dosyasına yazılır |
| `BAKISLA_LLM_DAILY_BUDGET_USD` | `0.50` | Günlük harcama sınırı |
| `BAKISLA_SMOOTHING` | `0.25` | Yumuşatma katsayısı; küçük değer daha sakin imleç |
| `BAKISLA_FULLSCREEN` | `1` | `0` yapılırsa pencere modunda açılır |
| `BAKISLA_CALIBRATION_HISTORY` | `0` | Yeni kalibrasyona katılacak önceki kalibrasyon sayısı (deneysel) |
| `BAKISLA_GEOMETRIC_MODEL` | `0` | Deneysel ışın modeli (yatay bakışı uzaklık ve yana kaymayla hesaplar); kayıtlarda net kazanç görülmedi |
| `BAKISLA_SCREEN_WIDTH_CM` | `0` | Işın modeli için ekran genişliği (cm); `0` = Windows'tan oku |
| `BAKISLA_SAVE_CALIBRATION` | `1` | Kalibrasyonun ham sayılarını `kalibrasyon_kayitlari/` klasörüne yazar (görüntü yazılmaz) |

Hatalı bir değer girilirse program çökmez; konsola uyarı yazıp varsayılanı kullanır.
Ayarlar ekranından kaydedilen tercihler (`kullanici_ayarlari.json`) `.env`'deki seçim süresinin önüne geçer.

## Nasıl çalışıyor? (kısaca)

```
Kamera karesi ──> MediaPipe FaceLandmarker ──> 478 yüz noktası
                                                  │
                     göz köşeleri + iris merkezi ─┘
                                                  │
       irisin göz içindeki göreli konumu (x, y) + baş duruşu
                                                  │
              kalibrasyonla öğrenilen 2. derece polinom
                                                  │
                        ekran koordinatı ──> yumuşatma ──> bakış noktası
                                                                │
                                         butonda bekleme süresi doldu mu? ──> seçim
```

Ayrıntılı anlatım: [docs/kod-aciklamasi.md](docs/kod-aciklamasi.md)

## Testler

Çekirdek mantık (göz hareketleri, akan sayfa, porsiyon, zamanlayıcılar, okuma takibi) kamerasız test edilir:

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .
```

## Benzer projelerden öğrenilenler

| Kaynak | Orada ne var | Bakışla'da nasıl |
|---|---|---|
| [Automated Page Turner for Musicians](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7861241/) (Tabone, Bonnici, Cristina, 2020) ve [forScore yarım sayfa çevirme](https://forscore.co/?p=769) | Sayfanın bakılmayan yarısını yenilemek | Akan sayfa; bölme çizgisi ayrıca dizeklerin arasına yerleştirilir |
| [Gazemarks](https://oro.open.ac.uk/22672) (Kern, Marshall, Schmidt, 2010) | Dikkati dağılan kullanıcıya son baktığı yeri göstermek | Okuma Asistanı'nda "Burada kalmıştınız" |
| [OptiKey](https://github.com/OptiKey/OptiKey) | Bakışla yazma, uyku tuşu, sesli okuma | Duraklatma ve tarif adımlarını sesli okuma |
| [EyeSense](https://github.com/8ernity/EyeSense), [eye-tracker](https://github.com/shaal/eye-tracker) | Göz kırparak tıklama | Göz kapatarak seçme; doğal kırpmayla karışmasın diye en az 0,6 saniye |
| [Look to Speak](https://experiments.withgoogle.com/looktospeak) (Google) | Telefonda sola, sağa ya da yukarı bakarak listeden cümle seçip söyletme | Konuşma Panosu; ekranda bakılan yer bilindiği için cümle tek bakışla seçilir |
| 20-20-20 önerisi | Saate bakan hatırlatıcılar | Yalnızca ekrana bakılan süreyi sayan, bakınca duran mola |

Bu projelerden kod alınmadı; fikirler Bakışla'nın yapısına göre baştan yazıldı.

## Doğruluğu artırmak için ipuçları

- **Işık:** Işık kaynağı önünüzde olsun. Arkanızda pencere varsa yüzünüz karanlık
  kalır ve iris zor bulunur. Gece masa lambasını ekranın arkasına değil yanına/önüne koyun.
- **Mesafe:** Ekrandan 50-70 cm uzakta oturun. Çok yakında kafa hareketi büyük hata yaratır,
  çok uzakta gözler kamerada birkaç piksele düşer.
- **Kamera hizası:** Kamera gözünüze yakın yükseklikte olsun. Laptop'u kitap gibi bir şeyle
  biraz yükseltmek dikey doğruluğu belirgin şekilde artırır.
- **Baş sabit:** Kalibrasyondan sonra başınızı mümkün olduğunca aynı yerde tutun. Duruş göstergesi
  çıkarsa noktayı halkaya getirin; küçük kayma kalırsa `R` (hızlı düzelt). Oturuşunuz tamamen
  değiştiyse `C` ile yeniden kalibre edin.
- **Gözlük:** Gözlükteki ışık yansıması irisi kapatabilir. Ekranın parlaklığını biraz kısmak
  veya başı hafifçe aşağı eğmek yansımayı azaltır. Gerekirse gözlüksüz kalibre edip gözlüksüz kullanın;
  kalibrasyon ve kullanım aynı koşulda olmalı.
- **Kalibrasyon:** Noktanın ortasındaki küçük beyaz noktaya odaklanın. Sonuç ekranında
  tahminler hep aynı yöne kayıyorsa (ör. hepsi yukarıda) kamera açısını veya oturuşunuzu
  düzeltip `C` ile tekrar deneyin.
- **Kalibrasyon kayıtları:** `python tools/kalibrasyon_analiz.py` komutu kayıtlı kalibrasyonlarda
  her modelin hatasını yazdırır. Hangi koşulda (ışık, gözlük, mesafe) daha iyi sonuç aldığınızı
  karşılaştırmak için kullanabilirsiniz.
- **Seçim süresi:** Yanlışlıkla seçim oluyorsa `+` ile süreyi uzatın, çok yavaş geliyorsa `-` ile kısaltın.

## Bilinen sınırlamalar

- Webcam ile göz takibi özel cihazlar kadar hassas değildir; tipik sapma birkaç santimetredir.
  Bu yüzden arayüzde büyük butonlar ve ekran kenarları kullanılır. Kayıtlarda aynı oturuşta ortalama
  sapma ~150 px (1920x1200 ekranda), oturuş değişince ~2 katı; bu yüzden "Dönünce düzelt" var.
- Yatay doğruluk dikeyden daha iyidir: irisin dikey hareketi yatayın yaklaşık beşte biri kadardır
  ve göz kapakları irisi kısmen örter. Bu yüzden model, dikey bakış için göz kapağının konumunu da
  kullanır; kayıtlarda bu, dikey hatayı yaklaşık yarıya indirdi.
- Ekran kenarındaki butonlar (Menü, sayfa çevirme, zamanlayıcı) ekranın biraz dışına bakıldığında da
  seçilir; bakış noktası ekran kenarına sabitlendiği için köşeler kolay hedeflerdir.
- Büyük kafa hareketlerinde kalibrasyon bozulur.
- Göz kırpma sayısı tıbbi bir ölçüm değildir; kamera saniyede ~15 kare okuduğu için bazı kırpmalar kaçabilir.
- Akan sayfa ve göz kapatma hareketleri sahte kullanıcıyla ve kısa bir kamera kaydıyla denendi; gerçek bir
  enstrüman çalarken henüz ölçülmedi. Bu yüzden akan sayfa ve göz kapatarak seçme kapalı gelir.
- Yerel dil modeli bazen tuhaf bir benzetme ya da küçük bir hata yapabilir; açıklamalar ders kitabının
  yerine geçmez. Model düşünürken işlemci yoğun çalıştığı için göz takibi saniyede ~20 kareden ~15
  kareye düşer (seçimler 1,5 saniye sürdüğü için kullanımda fark edilmez).

## Kullanılan açık kaynak kütüphaneler

- [MediaPipe](https://github.com/google-ai-edge/mediapipe) (Apache 2.0): FaceLandmarker modeli ve Tasks API
- [OpenCV](https://opencv.org/) (Apache 2.0): kamera ve görüntü işleme
- [NumPy](https://numpy.org/) (BSD): regresyon ve hesaplamalar
- [Pygame](https://www.pygame.org/) (LGPL): tam ekran arayüz
- [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL): PDF nota sayfalarını resme çevirme, PDF belgelerden metin okuma
- [Ollama](https://github.com/ollama/ollama) (MIT): yerel dil modelini çalıştırma; uygulama Python'un
  kendi `urllib` modülüyle bağlanır, ek kütüphane gerekmez
- [gpt-oss-20b](https://huggingface.co/openai/gpt-oss-20b) (Apache 2.0): Okuma Asistanı'nda açıklamaları üreten açık ağırlıklı model

`models/face_landmarker.task` dosyası Google'ın MediaPipe modelidir ve
Apache 2.0 lisansıyla dağıtılır; değiştirilmeden kullanılmıştır.
