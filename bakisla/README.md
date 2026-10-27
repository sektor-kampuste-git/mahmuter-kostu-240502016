# Bakışla

Normal bir laptop kamerasıyla ekranda nereye baktığınızı tahmin eden ve
ellerinizi kullanamadığınız anlarda sadece bakarak işlem yapmanızı sağlayan
bir masaüstü uygulaması. Her şey bilgisayarda çalışır; internet, bulut servisi
veya ücretli bir API kullanılmaz.

Kullanım senaryoları:

| Mod | Kimin için | Durum |
|---|---|---|
| Tarif Asistanı | Yemek yaparken elleri hamurlu/ıslak olanlar | Hazır |
| Nota Çevirici | Enstrüman çalarken sayfa çeviremeyen müzisyenler | Hazır |
| Okuma Asistanı | Ders metninde zorlandığı yeri fark ettirmek isteyen öğrenciler | Hazır |

## Geliştirme aşamaları

- [x] **Aşama 1:** Ortak altyapı (kamera, iris takibi, 9 noktalı kalibrasyon, yumuşatma, bakarak seçim) ve ana menü
- [x] **Aşama 2:** Tarif Asistanı
- [x] **Aşama 3:** Nota Sayfası Çevirici
- [x] **Aşama 4:** Okuma Asistanı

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
│   ├── gaze_tracker.py   Bakış takibi: eşleme + yumuşatma + yüz kaybı kontrolü
│   ├── smoothing.py      Titreme azaltma (medyan + üstel ortalama)
│   ├── dwell.py          Bakarak seçim zamanlayıcısı
│   ├── recipes.py        Tarif dosyasını okuma ve doğrulama
│   ├── countdown.py      Mutfak zamanlayıcısı (geri sayım)
│   ├── sheet_pages.py    Nota sayfalarını resim/PDF'ten okuma
│   ├── lessons.py        Ders metnini okuma ve doğrulama
│   └── reading_tracker.py  Paragraf bazında bakış süresi ve geri dönüş sayımı
├── ui/                   Çizimle ilgili parçalar
│   ├── theme.py          Renkler ve yazı tipleri
│   ├── widgets.py        Bakarak seçilen buton, ilerleme halkası, imleç, uyarı
│   └── sound.py          Zamanlayıcı bitince çalan uyarı sesi
├── screens/              Her ekran ayrı dosyada
│   ├── base.py           Ortak Screen ve ModeScreen ("Menü" butonu) sınıfları
│   ├── intro.py          Açılış: kamera önizlemesi ve talimatlar
│   ├── calibration.py    9 noktalı kalibrasyon + 4 kontrol noktası
│   ├── menu.py           Ana menü
│   ├── recipe.py         Mod 1: Tarif Asistanı
│   ├── sheet_music.py    Mod 2: Nota Sayfası Çevirici
│   └── reading.py        Mod 3: Okuma Asistanı ve özet ekranı
├── data/
│   ├── tarifler.json     Örnek tarifler (Mercimek Çorbası, Menemen)
│   ├── dersler.json      Örnek ders metni (Fotosentez, 5 paragraf)
│   └── notalar/          Örnek nota sayfaları (3 sayfa PNG)
├── tools/
│   ├── ornek_nota_uret.py    Örnek nota sayfalarını üreten araç
│   └── kalibrasyon_analiz.py Kaydedilen kalibrasyonlarda modelleri karşılaştırır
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

## Kullanım

1. Açılışta kamera görüntünüz ve göz noktalarınız görünür. Yüzünüz 3 saniye
   boyunca algılanınca kalibrasyon kendiliğinden başlar (beklemek istemezseniz Boşluk).
2. Ekranda sırayla 9 nokta, ardından 4 kontrol noktası çıkar (yaklaşık 28 saniye).
   Başınızı mümkün olduğunca sabit tutup her noktaya bakın; göz kırpmanız sorun değil.
3. Sonuç ekranında ortalama sapma ve kontrol noktalarında nereye bakıldığı (halka) ile
   programın tahmini (dolu nokta) gösterilir. Boşluk ile beklemeden devam edebilirsiniz.
4. Ardından ana menü açılır. Yeşil daire baktığınız yeri gösterir.
   Bir kutuya bakmaya devam ettikçe halka dolar, dolunca seçim yapılır.
5. Modlarda sol üstteki **Menü** butonuna 2 saniye bakarak ana menüye dönersiniz.

| Tuş | İşlev |
|---|---|
| `C` | Yeniden kalibre et |
| `M` | Ana menüye dön |
| `Q` / `Esc` | Çıkış |
| `+` / `-` | Seçim süresini 0.25 sn artır / azalt |
| `T` | Fare modu: bakış yerine fare imleci kullanılır (kamerasız test için) |
| `Boşluk` | Açılış ekranında kalibrasyonu hemen başlat |

## Mod 1: Tarif Asistanı

1. Menüden **Tarif Asistanı** kutusuna bakın, sonra yapmak istediğiniz tarifin kutusuna bakın.
2. İlk sayfada malzemeler listelenir. Sağ alttaki **Sonraki** butonuna bakarak adımlara geçin,
   sol alttaki **Önceki** ile geri dönün. Malzeme sayfasında sol alt buton **Tarifler** listesine döndürür.
3. Süresi olan adımlarda sağ üstte **Zamanlayıcı** çıkar. Ona bakınca geri sayım başlar.
   Geri sayım siz başka adımlara, hatta ana menüye geçseniz de devam eder.
   İptal etmek için kutuya 3 saniye bakın (yanlışlıkla iptal olmasın diye daha uzun).
4. Süre dolunca üç kısa bip sesi çalar ve kutu kırmızıya döner. Kapatmak için kutuya bakın.
   Kimse kapatmazsa ses bir dakika boyunca 3 saniyede bir tekrarlanır.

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

### Kendi notalarınızı eklemek

`data/notalar/` klasörüne şunlardan birini koyun:
- **PDF:** Klasörde PDF varsa o kullanılır (birden fazlaysa alfabetik olarak ilki).
- **Resimler (PNG/JPG):** PDF yoksa resimler dosya adına göre sıralanır. Sıralama sayıları doğru
  anlar: `sayfa2.png`, `sayfa10.png`'den önce gelir.

Notalar başka bir klasördeyse `.env` içinde `BAKISLA_SHEET_DIR` ile yolunu verebilirsiniz.
Repodaki örnek sayfalar telif sorunu olmasın diye `tools/ornek_nota_uret.py` ile çizilmiş
Do majör alıştırmalarıdır.

## Mod 3: Okuma Asistanı

1. Menüden **Okuma Asistanı** kutusuna bakın. `data/dersler.json` içindeki ders açılır
   (birden fazla ders varsa önce seçim ekranı gelir).
2. Paragraflar alt alta, aralarında geniş boşlukla gösterilir. Metin ekrana sığmazsa
   sayfalara bölünür; sağ alttaki **Sonraki** ile ilerlenir, son sayfada buton **Okumayı bitir** olur.
3. Program her paragraf için şunları ölçer:
   - **Bakış süresi:** bakışın o paragrafta kaldığı toplam süre.
   - **Geri dönüş:** daha aşağıdaki bir paragraftan bu paragrafa geri dönülme sayısı.
4. Okunduğu düşünülen paragrafın solunda yeşil bir çizgi görünür; takibin çalıştığını buradan görebilirsiniz.
5. Bir paragrafta zorlandığınız anlaşılırsa yanında **Daha basit anlatayım mı?** butonu çıkar:
   - paragrafa beklenen okuma süresinin 2 katından uzun bakıldıysa, veya
   - paragrafa 3 veya daha fazla kez geri dönüldüyse.

   Butona bakınca paragrafın yerinde, önceden yazılmış basit anlatım açılır.
   **Asıl metne dön** ile tekrar asıl metne geçilir.
6. Okuma bitince özet ekranı her paragraf için bakış süresini çubuk olarak gösterir.
   Dikey çizgi beklenen okuma süresidir; zorlanılan paragraflar kırmızı çizilir.

**Beklenen okuma süresi** kelime sayısından hesaplanır: dakikada 180 kelime varsayılır
(`BAKISLA_READING_WPM`). 45 kelimelik bir paragraf için beklenen süre 15 saniye,
yardımın çıkacağı süre 30 saniyedir. Çok kısa paragraflarda yardım 8 saniyeden önce çıkmaz.

### Kendi ders metninizi eklemek

`data/dersler.json` dosyasına yeni bir ders ekleyin. `basit` alanı yazılmazsa o paragraf
için yardım butonu çıkmaz ama süre yine ölçülür:

```json
{
  "baslik": "Hücre Zarı",
  "aciklama": "Biyoloji · 9. sınıf",
  "paragraflar": [
    {"metin": "Hücre zarı, seçici geçirgen bir yapıdır...", "basit": "Hücre zarı bir kapı gibidir..."}
  ]
}
```

## Yüz kaybolursa

Yüz kameradan çıkarsa ekranın üstünde uyarı belirir ve yüz geri gelene kadar
hiçbir seçim yapılmaz.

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
| `BAKISLA_SMOOTHING` | `0.25` | Yumuşatma katsayısı; küçük değer daha sakin imleç |
| `BAKISLA_FULLSCREEN` | `1` | `0` yapılırsa pencere modunda açılır |
| `BAKISLA_SAVE_CALIBRATION` | `1` | Kalibrasyonun ham sayılarını `kalibrasyon_kayitlari/` klasörüne yazar (görüntü yazılmaz) |

Hatalı bir değer girilirse program çökmez; konsola uyarı yazıp varsayılanı kullanır.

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

## Doğruluğu artırmak için ipuçları

- **Işık:** Işık kaynağı önünüzde olsun. Arkanızda pencere varsa yüzünüz karanlık
  kalır ve iris zor bulunur. Gece masa lambasını ekranın arkasına değil yanına/önüne koyun.
- **Mesafe:** Ekrandan 50-70 cm uzakta oturun. Çok yakında kafa hareketi büyük hata yaratır,
  çok uzakta gözler kamerada birkaç piksele düşer.
- **Kamera hizası:** Kamera gözünüze yakın yükseklikte olsun. Laptop'u kitap gibi bir şeyle
  biraz yükseltmek dikey doğruluğu belirgin şekilde artırır.
- **Baş sabit:** Kalibrasyondan sonra başınızı mümkün olduğunca aynı yerde tutun. Oturuş
  pozisyonunuz değiştiyse `C` ile yeniden kalibre edin (10 saniye sürer).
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
  Bu yüzden arayüzde büyük butonlar ve ekran kenarları kullanılır.
- Yatay doğruluk dikeyden daha iyidir: irisin dikey hareketi yatayın yaklaşık beşte biri kadardır
  ve göz kapakları irisi kısmen örter. Bu yüzden model, dikey bakış için göz kapağının konumunu da
  kullanır; kayıtlarda bu, dikey hatayı yaklaşık yarıya indirdi.
- Ekran kenarındaki butonlar (Menü, sayfa çevirme, zamanlayıcı) ekranın biraz dışına bakıldığında da
  seçilir; bakış noktası ekran kenarına sabitlendiği için köşeler kolay hedeflerdir.
- Büyük kafa hareketlerinde kalibrasyon bozulur.

## Kullanılan açık kaynak kütüphaneler

- [MediaPipe](https://github.com/google-ai-edge/mediapipe) (Apache 2.0): FaceLandmarker modeli ve Tasks API
- [OpenCV](https://opencv.org/) (Apache 2.0): kamera ve görüntü işleme
- [NumPy](https://numpy.org/) (BSD): regresyon ve hesaplamalar
- [Pygame](https://www.pygame.org/) (LGPL): tam ekran arayüz
- [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL): PDF nota sayfalarını resme çevirme

`models/face_landmarker.task` dosyası Google'ın MediaPipe modelidir ve
Apache 2.0 lisansıyla dağıtılır; değiştirilmeden kullanılmıştır.
