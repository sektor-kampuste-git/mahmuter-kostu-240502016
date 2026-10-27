# Kodun açıklaması

Bu belge her dosyanın ne yaptığını sunumda anlatılabilecek şekilde özetler.
Dosyalar üç gruba ayrılmıştır:

- `core/`: arayüzden bağımsız mantık (kamera, göz, hesaplama). Pygame kullanmaz.
- `ui/`: çizimle ilgili tekrar kullanılan parçalar.
- `screens/`: her ekran ayrı bir sınıf ve ayrı bir dosya.

Bu ayrım sayesinde örneğin kalibrasyon matematiği arayüze dokunmadan değiştirilebilir,
yeni bir mod eklemek için sadece `screens/` altına yeni bir dosya yazmak yeterli olur.

---

## 1. Ayarlar: `config.py`

- Program açılınca `.env` dosyası (varsa) okunur, değerler ortam değişkeni olarak yüklenir.
- `load_settings()` her ayarı okur, sayıya çevirir ve izin verilen aralığa sınırlar.
  Örneğin seçim süresine `10` yazılırsa 4.0'a çekilir; `abc` yazılırsa varsayılan kullanılır.
- Ayarlar kodun içine gömülmediği için kodu değiştirmeden farklı bilgisayarlara uyarlanabilir.

## 2. Kamera: `core/camera.py`

- `Camera.open()` Windows'ta önce DirectShow ile açmayı dener (daha hızlı açılıyor),
  olmazsa OpenCV'nin varsayılan yöntemini dener.
- Kamera başka bir uygulama tarafından kullanılıyorsa `False` döner, program çökmez.

## 3. Göz takibi: `core/eye_tracker.py`

**Model:** MediaPipe'ın hazır `FaceLandmarker` modeli. Kendi modelimizi eğitmiyoruz.
MediaPipe'ın eski `mp.solutions.face_mesh` arayüzü yeni sürümlerde kaldırıldığı için
güncel **Tasks API** kullanılıyor. Model yüz üzerinde 478 nokta verir; 468-477 arası iris noktalarıdır.

**Neden ayrı thread?** Kameradan kare okumak ve modeli çalıştırmak her karede
20-40 ms sürebilir. Bu işi ana döngüde yaparsak arayüz takılır. `EyeTracker`
bu işi arka planda yapar ve sonucu kilit (`threading.Lock`) ile korunan bir değişkende tutar.
Arayüz her karede sadece en son sonucu okur.

**İris özelliği nasıl hesaplanıyor?** (`_eye_features`)

1. Gözün iki köşesi arasına bir çizgi çekilir. Bu çizgi gözün "x ekseni" olur,
   ona dik olan yön de "y ekseni".
2. İrisin merkezi, iki köşenin ortasına göre bu eksenlerde ölçülür.
3. Sonuç gözün genişliğine bölünür.

Böylece:
- Kameraya yaklaşıp uzaklaşmak sonucu çok değiştirmez (genişliğe bölündüğü için).
- Kafa hafifçe yana yatınca da ölçüm bozulmaz (eksenler gözle birlikte döndüğü için).

İki gözün değerlerinin ortalaması alınır. Göz kapakları arasındaki mesafe çok küçükse
göz kırpılıyor kabul edilir ve o kare kullanılmaz.

Her örnekte ayrıca başın duruşu da saklanır (`head_pose`), bkz. 4. bölüm. Kameranın
çözünürlüğünü 1280x720'ye çıkarmak denendi ama bu kamerada hız saniyede 28 kareden 10 kareye
düştüğü için 640x480'de kalındı.

## 4. Kalibrasyon matematiği: `core/gaze_mapper.py`

İris konumu (x, y) ile ekran koordinatı arasındaki ilişki doğrusal değil. Bu yüzden
2. dereceden bir polinom kullanılıyor. Her eksen için ayrı bir denklem var:

```
ekran_x = a0 + a1·x + a2·y + a3·x·y + a4·x² + a5·baş_dönüşü
ekran_y = b0 + b1·x + b2·y + b3·x·y + b4·x² + b5·göz_açıklığı + b6·üst_kapak
```

- Katsayılar **en küçük kareler** yöntemiyle bulunur. NumPy ile:
  `katsayılar = (Aᵀ·A + λ·I)⁻¹ · Aᵀ · hedefler`
- `λ` bir ceza terimi (ridge). Az veriyle çalışırken katsayıların aşırı büyüyüp
  noktalar arasında saçma tahminler yapmasını engeller.
- Hesaplamadan önce özellikler ortalaması 0, standart sapması 1 olacak şekilde ölçeklenir.
- **y² terimi bilerek yok.** İrisin dikey hareketi yatay hareketinin yaklaşık beşte biri kadar
  (kayıtlarda noktalar arası standart sapma x için 0.057, y için 0.011). Bu kadar zayıf bir
  sinyalde y² terimi gerçek bir eğriliği değil gürültüyü öğreniyordu (aşağıdaki tabloya bakın).

### Ek terimler: yatayda baş, dikeyde göz kapağı

- **Yatay denklemde baş dönüşü:** Göz aynı yerde dursa bile baş birkaç derece sağa-sola dönünce
  bakılan nokta kayar. MediaPipe her karede başın 3B dönüşüm matrisini veriyor
  (`eye_tracker.head_pose`); buradan başın sağa-sola dönüş açısı alınıyor.
- **Dikey denklemde göz kapağı:** Göz aşağı bakınca üst kapak da iner, yukarı bakınca kalkar.
  İrisin dikey hareketi küçük olduğu için üst kapağın konumu ve gözün açıklığı dikey bakışa
  güçlü bir ek ipucu veriyor (`eye_tracker._eye_features`).

Her eksene sadece ona yararlı terimleri vermek, gereksiz terimlerin gürültü öğrenmesini engelliyor.
Ek terimler iris terimlerinden biraz daha çok cezalandırılıyor; işe yaramadıkları bir kalibrasyonda
katsayıları küçük kalıyor.

### Hata ölçümü ve güvenlik kontrolü (`fit_calibration`)

1. Köşeler dışındaki her nokta (9 nokta) sırayla dışarıda bırakılır.
2. Model kalan 12 noktayla eğitilir ve dışarıdaki noktayı hiç görmeden tahmin eder.
3. Bu 9 tahminin ortalama hatası ekranda "ortalama sapma" olarak gösterilir.

Köşeler atlanıyor çünkü köşe dışarıda kalınca model onu ancak tahmini dışarı taşıyarak
(ekstrapolasyon) bulabiliyor ve bu hatayı abartıyor.

Aynı ölçüm "sadece göz" modeli için de yapılıyor. Baş veya kapak ölçümü bir kalibrasyonda bozuk
gelirse (ör. kötü ışık) daha basit model daha iyi çıkar ve o kullanılır. Kullanıcı kayıtlarında
bu hiç olmadı; tam model her seferinde en az onun kadar iyiydi.

### Aykırı örnek temizleme (`remove_outliers`)

Bir noktada toplanan ~30 örnekten bazıları, göz noktaya oturmadan önceki kaymadan veya yarım
göz kırpmadan dolayı sapıyor. Her nokta için iris değerlerinin **medyanı** ve **MAD**'ı
(medyandan mutlak sapmaların medyanı) hesaplanıyor; medyandan 3 MAD'dan uzak örnekler atılıyor.

### Gerçek kullanıcı verisiyle ayarlama

`tools/kalibrasyon_analiz.py` ile iki gerçek kalibrasyon kaydı (1920x1200 ekran) incelendi.
Tüm satırlar aynı ölçümle (köşeler hariç tek tek dışarıda bırakma) hesaplandı:

| Model biçimi | 1. kayıt | 2. kayıt |
|---|---|---|
| Doğrusal (x, y) | 183 px | 180 px |
| 2. derece, y² ile (önceki sürüm, en iyi aday) | 116 px | 144 px |
| 2. derece, y² olmadan (şimdiki) | 116 px | 136 px |
| 3. derece terimlerle | 141-167 px | 79-147 px |

Kayıtlardan çıkan diğer sonuçlar:
- Bir noktaya bakarken örneklerin titremesi küçük (yatayda ~17 px, dikeyde ~34 px). Hatanın asıl
  kaynağı titreme değil, modelin dikey bakışı yeterince ayırt edememesi.
- Hata çoğunlukla dikeyde (kontrol noktalarında 300 px'e kadar), yatayda genelde 100 px'in altında.
  Göz kapağı terimleri bu yüzden eklendi.
- 3. derece terimler bir kayıtta çok iyi, diğerinde kötü sonuç verdi; bu, az noktayla aşırı
  uyum (overfitting) işaretidir. Bu yüzden kullanılmadı.

**Göz kapağı terimlerinin etkisi.** Kapak verisi de içeren 6 yeni kalibrasyon kaydında
(aynı ölçüm, ortalama hata):

| Model | Ortalama | Medyan | Yatay hata | Dikey hata |
|---|---|---|---|---|
| Sadece göz | 245 px | 240 px | 108 px | 200 px |
| Göz + iki kapak özelliği (iki eksende) | 171 px | 156 px | 103 px | 111 px |
| Kapak sadece dikeyde | 173 px | 167 px | 108 px | 111 px |
| Sadece üst kapak, dikeyde | 179 px | 173 px | 108 px | 120 px |
| Sadece göz açıklığı, dikeyde | 179 px | 169 px | 108 px | 119 px |
| **Yatayda baş dönüşü + dikeyde iki kapak özelliği (şimdiki)** | **159 px** | **146 px** | **92 px** | **111 px** |

- Göz kapağı özellikleri dikey hatayı neredeyse yarıya indirdi (200 → 111 px).
- İki kapak özelliği birlikte, tek başına herhangi birinden daha iyi.
- Şimdiki model 6 kaydın 6'sında da "sadece göz" modelinden iyi
  (308→268, 161→97, 171→147, 163→161, 324→137, 343→144 px).
- Bir kayıtta (308→268 px) bütün modeller kötüydü. O kayıtta noktalar arasındaki iris farkı, nokta
  içindeki titremenin sadece 4-8 katıydı (iyi kayıtlarda 11-26 katı). Bu, ışık veya oturuş gibi
  koşulların kötü olduğunu gösteriyor; böyle bir durumda sonuç ekranı "zayıf" der ve yeniden
  kalibrasyon önerir.

## 5. Kalibrasyon ekranı: `screens/calibration.py`

9 eğitim noktası (3x3 ızgara) ve ardından ızgaranın arasına düşen 4 kontrol noktası gösterilir.
Izgara ekran kenarına yakındır (yatayda %5, dikeyde %6 içeride). İlk sürümde %8-10 içerideydi;
köşedeki butonlar (Menü, sayfa çevirme) kalibre edilen alanın dışında kaldığı için oralarda tahmin
dışarı taşıyordu ve kullanıcı ekranın dışına bakmak zorunda kalıyordu.
Her nokta için üç aşama vardır:

| Aşama | Süre | Ne olur |
|---|---|---|
| Hareket | 0.6 sn | Nokta bir önceki yerden yenisine kayar, göz onu takip eder |
| Bekleme | 0.45 sn | Göz yeni noktaya oturur, bu sırada veri alınmaz |
| Kayıt | 1.1 sn | Nokta küçülürken iris ve baş bilgisi kaydedilir |

- Yüz kaybolursa süre durur, yüz geri gelince kaldığı yerden devam eder.
- Göz kırpılan kareler zaten atıldığı için kullanıcı rahatça göz kırpabilir; ekranda bu yazıyor.
  Gözünü kırpmamaya zorlamak kalibrasyonu yorucu yapıyordu.
- Bir noktada yeterli örnek yoksa o noktada biraz daha beklenir.
- **Sonuç ekranı:** Kontrol noktalarında (her biri, model o noktayı görmeden tahmin edilerek) bakılması istenen yer (halka) ile programın tahmini
  (dolu nokta) çizgiyle birleştirilerek gösterilir. Kullanıcı hatanın hangi yönde olduğunu görür
  (ör. hep yukarı kayıyorsa kamera açısı sorunludur).
- **Kayıt:** Her kalibrasyonun ham sayıları `kalibrasyon_kayitlari/` klasörüne JSON olarak yazılır
  (görüntü kaydedilmez, klasör `.gitignore`'da). `tools/kalibrasyon_analiz.py` bu kayıtlarla modelleri
  yeniden karşılaştırır; kalibrasyon kodu değiştiğinde kimsenin tekrar kalibrasyon yapmasına gerek kalmadan
  yeni kodun daha iyi olup olmadığı ölçülebilir.

## 6. Bakış takibi ve yumuşatma: `core/gaze_tracker.py`, `core/smoothing.py`

`GazeTracker.update()` her karede:
1. Yeni kamera sonucu geldiyse iris özelliğini polinomdan geçirip ekran noktası bulur.
2. Noktayı ekran sınırları içine çeker ve yumuşatıcıya verir.
3. Yüz 0.5 saniyeden uzun görünmüyorsa bakış noktasını `None` yapar.

Yumuşatma iki adımdır:
- **Medyan (son 5 nokta):** tek karelik ani sıçramaları siler.
- **Üstel hareketli ortalama:** `yeni = eski + α·(ölçüm − eski)`.
  α küçükse imleç sakin ama biraz gecikmeli, büyükse hızlı ama titrek olur.

## 7. Bakarak seçim: `core/dwell.py`, `ui/widgets.py`

`DwellTimer` bir butona ne kadar bakıldığını 0 ile 1 arasında bir sayı olarak tutar.

- Bakılıyorsa: `ilerleme += geçen_süre / seçim_süresi`
- Bakılmıyorsa ilerleme sıfırlanmaz, yavaşça azalır. Webcam titremesiyle imleç bir an
  butondan taşsa bile seçim baştan başlamaz.
- İlerleme 1 olunca seçim yapılır. Kullanıcı gözünü butondan ayırmadan aynı buton
  tekrar seçilmez (art arda yanlış seçimi önler).
- Yeni bir ekran açıldığında butonlar kilitli başlar; önceki ekranda bakılan yerde yeni bir
  buton varsa kendiliğinden seçilmez.

**Kenar butonları:** Kullanıcı ekranın dışına doğru bakınca bakış noktası ekranın kenarına
sabitlenir. Ekran kenarına yakın butonların algılama alanı kenara kadar uzatılır
(`GazeButton.extend_to_screen_edges`). Böylece köşedeki "Menü" veya sayfa çevirme bölgesi,
bakış biraz taşsa bile seçilebilir. Bu, tüm ekranlarda `Screen.add_buttons` ile tek yerden uygulanır.

`GazeButton` bu zamanlayıcıyı kullanan görsel buton. İlerleme hem butonun altında bir
çubukla hem de imlecin etrafında dolan halkayla gösterilir.

## 8. Ekranlar: `screens/`

Her ekran `Screen` sınıfından türetilir ve aynı dört metodu yazar:
`on_enter`, `handle_event`, `update`, `draw`. `App` sınıfı hangi ekranın açık olduğunu
bilmeden bu metotları çağırır. Yeni bir ekran eklemek mevcut kodu değiştirmeyi gerektirmez
(SOLID'deki açık/kapalı ilkesi).

- `ModeScreen`: tüm modların ortak tabanı. Sol üstteki "Menü" butonunu (2 sn) ve başlığı
  burada yazdık; her mod bunu tekrar yazmak zorunda kalmıyor.
- `IntroScreen`: kamera önizlemesi ve talimatlar. Yüz 3 saniye görünürse kalibrasyon başlar,
  böylece kullanıcının klavyeye dokunması gerekmez.
- `MenuScreen`: üç büyük kutu. Kutuların büyük olmasının sebebi webcam'in hassasiyetinin düşük olması.

## 9. Ana döngü: `app.py`

Saniyede 60 kez:
1. Klavye olaylarını işle (`C`, `M`, `Q`, `+`, `-`, `T`).
2. Bakış noktasını güncelle (fare modundaysa fare konumunu kullan).
3. Aktif ekranın `update` metodunu çağır. Yüz yoksa ekrana bakış noktası yerine `None`
   gönderilir, böylece hiçbir buton dolmaz.
4. Ekranı çiz; üstüne gerekirse uyarı şeridi, bakış imleci ve bilgi mesajı ekle.

`dt` (iki kare arasındaki süre) 0.1 saniyeyle sınırlandırılır. Pencere sürüklenince
oluşabilecek uzun bir donma, bir butonu tek karede dolduramaz.

Hata durumları:
- Kamera açılamazsa veya model bulunamazsa açılış ekranında açıklama gösterilir, program kapanmaz.
- Tek bir karede MediaPipe hata verirse o kare atlanır.

## 10. Fare modu (`T`)

Kamera olmadan veya sunum sırasında arayüzü göstermek için fare imleci bakış noktası
yerine kullanılır. Seçim mantığı tamamen aynıdır, sadece nokta kaynağı değişir.

---

## 11. Mod 1: Tarif Asistanı

İlgili dosyalar: `screens/recipe.py`, `core/recipes.py`, `core/countdown.py`, `ui/sound.py`, `data/tarifler.json`

### Tarif verisi (`core/recipes.py`)

- Tarifler JSON dosyasından okunur ve `Recipe` / `RecipeStep` sınıflarına dönüştürülür.
  Ekran kodu JSON'la uğraşmaz, sadece bu sınıfları kullanır.
- Dosya yoksa veya bozuksa `load_recipes` hata mesajı döndürür, ekran bu mesajı gösterir.
- Eksik bilgili (adı veya adımı olmayan) tarifler atlanır, diğerleri kullanılmaya devam eder.
- Süre dakika olarak yazılır ama içeride saniyeye çevrilir.

### Ekran durumları (`screens/recipe.py`)

Ekranın iki durumu var: `SELECT` (tarif seçimi) ve `STEPS` (adımlar).
Adımlar bölümünde sayfa 0 malzeme listesi, 1'den n'ye kadar sayfalar tarif adımlarıdır.
Durum değişince `_refresh_visibility()` hangi butonların görüneceğini ve yazılarını ayarlar
(ör. son adımda "Sonraki" yerine "Bitir").

Yerleşim, yanlış seçimi önleyecek şekilde tasarlandı:
- Metin ekranın ortasında, butonlardan uzak bir alanda (`_text_area`).
- "Önceki" sol altta, "Sonraki" sağ altta, "Zamanlayıcı" sağ üstte, "Menü" sol üstte.
- Uzun bir adım metni sığmazsa yazı boyutu otomatik küçültülür (`_draw_step`).

### Zamanlayıcı (`core/countdown.py`)

- `CountdownTimer` üç durumda olabilir: `IDLE` (boş), `RUNNING` (sayıyor), `FINISHED` (süre doldu).
- Kalan süre kare sayısıyla değil saatle hesaplanır: `bitiş_zamanı - şimdi`.
  Program bir an yavaşlasa bile zamanlayıcı geri kalmaz.
- Zamanlayıcıyı hangi adımın başlattığı saklanır, böylece başka adımdayken
  "Adım 3 için zamanlayıcı çalışıyor" bilgisi gösterilir.

**Kullanıcı başka ekrandayken de çalışması için:** `Screen` sınıfına `tick_background()` metodu
eklendi. `App` her karede bu metodu açık olsun olmasın bütün ekranlar için çağırır.
Tarif ekranı bunu kullanarak menüdeyken bile süreyi kontrol eder ve sesi çalar.

### Uyarı sesi (`ui/sound.py`)

Ses dosyası yerine bip sesi NumPy ile üretilir: 880 Hz'lik bir sinüs dalgası,
başında ve sonunda 10 ms yumuşak geçiş (hoparlörde "çıt" sesi olmasın diye), üç kez tekrar.
Bilgisayarda ses aygıtı yoksa program hata vermez, sessiz devam eder.

### Butonların farklı bekleme süreleri

| Buton | Süre | Neden |
|---|---|---|
| Önceki / Sonraki / tarif kutuları | Genel ayar (1.5 sn) | Sık kullanılır |
| Menü | 2 sn | Yanlışlıkla moddan çıkmamak için |
| Zamanlayıcıyı iptal | 3 sn | Çalışan süreyi yanlışlıkla kaybetmemek için |

---

## 12. Mod 2: Nota Sayfası Çevirici

İlgili dosyalar: `screens/sheet_music.py`, `core/sheet_pages.py`, `tools/ornek_nota_uret.py`

### Sayfaları okumak (`core/sheet_pages.py`)

İki tür kaynak var ve ikisi de aynı metotlara sahip (`page_count`, `render`, `close`):

| Sınıf | Ne yapar |
|---|---|
| `ImagePages` | PNG/JPG dosyalarını OpenCV ile okur, ekrana sığacak boyuta küçültür |
| `PdfPages` | PDF sayfasını PyMuPDF ile tam ekrana uygun çözünürlükte resme çevirir |

Ekran hangi kaynakla çalıştığını bilmez, sadece `render(sayfa, genişlik, yükseklik)` çağırır.
Yeni bir kaynak türü (ör. MusicXML) eklemek için aynı metotları yazan yeni bir sınıf yeterli olur.

- Resimler `np.fromfile` + `cv2.imdecode` ile okunur. `cv2.imread` Windows'ta Türkçe karakterli
  dosya yollarını açamıyor, bu yöntem açabiliyor.
- Ölçekleme en-boy oranını korur (`fit_size`): `oran = min(alan_genişliği / genişlik, alan_yüksekliği / yükseklik)`.
- PDF'te sayfa önce küçük çizilip büyütülmez; doğrudan gereken çözünürlükte çizilir, notalar keskin kalır.
- "Doğal sıralama" (`natural_key`): dosya adı sayılar ve yazılar olarak parçalanır,
  sayılar sayı olarak karşılaştırılır. Böylece `sayfa10` `sayfa2`'den sonra gelir.

### Ekran (`screens/sheet_music.py`)

- **Sayfa alanı:** Köşe bölgeleri ve menü butonunun arasında kalan orta şerit. Nota sayfası dikey
  olduğu için yan taraflar zaten boş kalıyor; çevirme bölgeleri bu boşluğa yerleştirildi.
- **Neden köşeler?** Bakış noktası ekran sınırına sıkıştırıldığı (`_clamp`) için kullanıcı ekranın
  köşesinin biraz dışına bile baksa nokta köşede kalır. Yani köşe, küçük olsa da hedeflemesi kolay
  bir yerdir; okuma sırasında ise oraya bakılmaz.
- **Önbellek:** Açık sayfanın 2 sayfa uzağına kadar olan sayfalar bellekte tutulur, daha uzaktakiler
  silinir. Bir sonraki sayfa çevirmeden önce hazırlanır (her karede en fazla bir sayfa, arayüz takılmasın diye).
- **Geri bildirim:** Çevirme anında eski sayfa solarak kayar, yeni sayfa gelir (0.35 sn).
  Sağ üstteki sayfa numarası 1 saniye yeşil yanar.
- **Pedal desteği:** Sayfa çevirme pedalları bilgisayara ok veya PageDown tuşu gönderir;
  `handle_event` bu tuşları da kabul eder.

### Örnek notalar (`tools/ornek_nota_uret.py`)

Hazır bir eserin taranmış sayfasını koymak telif sorunu doğurabileceği için örnek sayfalar
Pygame ile çizildi: beş çizgili porte, sol anahtarı, ölçü çizgileri ve dörtlük notalar.
Notanın dikey yeri `y = alt_çizgi - konum × (çizgi_aralığı / 2)` ile hesaplanır.

---

## 13. Mod 3: Okuma Asistanı

İlgili dosyalar: `screens/reading.py`, `core/reading_tracker.py`, `core/lessons.py`, `data/dersler.json`

### Neden paragraf düzeyinde?

Webcam ile bakış tahmini birkaç santimetre sapabiliyor; bu bir satır yüksekliğinden fazla.
Kelime veya satır düzeyinde takip güvenilir olmaz. Paragraflar arasında geniş boşluk bırakıldığında
ise bakışın hangi paragrafta olduğu rahatça ayırt edilebiliyor.

### Okuma takibi (`core/reading_tracker.py`)

Ekran her karede `tracker.update(paragraf_numarası, dt)` çağırır (bakış hiçbir paragrafta değilse `None`).

1. **Kararlılık kontrolü:** Bakış yeni bir paragrafa geçince hemen "paragraf değişti" denmez.
   Bakış orada en az 0.35 saniye kalmalı. Böylece iki paragrafın sınırında titreyen bakış,
   sahte geri dönüşler üretmez.
2. **Süre:** Okunan paragrafın `total_seconds` değerine her karede `dt` eklenir.
3. **Geri dönüş:** Yeni paragraf, en son okunan paragraftan daha yukarıdaysa (numarası küçükse)
   o paragrafın `returns` değeri bir artar. Bakış arada boşluğa veya butona gitse bile
   "en son okunan paragraf" hatırlanır.

**Zorlanma kuralı** (`ParagraphStats.needs_help`):

```
beklenen_süre = kelime_sayısı / (dakikada_kelime / 60)
zorlandı = süre > max(8 sn, 2 × beklenen_süre)  veya  geri_dönüş >= 3
```

Bu sınıf Pygame kullanmadığı için ekran olmadan da test edilebilir: sahte paragraf numaraları
verilip sonuçlar kontrol edilebilir.

### Ekran (`screens/reading.py`)

Ekranın üç durumu var: `SELECT` (ders seçimi, sadece birden fazla ders varsa), `READ` (okuma),
`SUMMARY` (özet).

- **Sayfalara bölme (`_layout`):** Paragraflar sırayla yerleştirilir; sığmayan paragraf yeni sayfaya geçer.
- **Sabit paragraf yerleri:** Her paragrafın kutusu, asıl metin ile basit anlatımdan hangisi
  uzunsa o kadar yüksek tutulur. Basit anlatım açıldığında paragraflar kaymaz. Bu önemli,
  çünkü takip paragrafların ekrandaki konumuna göre yapılıyor.
- **Bakış alanı (`_paragraph_at`):** Her paragrafın algılama alanı, aradaki boşluğun yarısı kadar
  büyütülür. Bakış iki paragrafın arasına düşse bile en yakın paragrafa sayılır.
- **Yardım butonu yeri:** Metin sütununun sağında, araya boşluk bırakılarak. Satır sonunu okuyan göz
  oraya kısa süre kayabilir ama seçim için 1.5 saniye kesintisiz bakmak gerekir.
- **Durum değişince kilit:** Sayfa veya durum değişince tüm butonlar kilitlenir (`disarm`).
  "Okumayı bitir"e bakan göz, özet ekranında aynı köşede duran butonu kendiliğinden seçmez.

### Özet ekranı

Her paragraf için:
- toplam bakış süresi yatay çubukla (kırmızı: zorlanıldı, yeşil: normal),
- beklenen okuma süresi çubuğun üzerinde ince dikey çizgiyle,
- geri dönüş sayısı ve basit anlatımın açılıp açılmadığı yazıyla gösterilir.

Çubukların ölçeği en uzun süreye göre ayarlanır, böylece paragraflar birbiriyle karşılaştırılabilir.
