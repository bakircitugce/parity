# Parity — başlatma

Sürüm: bkz. `surum.txt` (bu sürüm: `0.1.0-20261215.1353` — İade faturasında: daha önce doldurulmuş faturayı toplu kesime yeniden alma; önceki sürümlerin her şeyi içinde).

## İlk kez (bir kere)
1. PyCharm → alttaki **Terminal** → şu iki satır (her birinden sonra Enter):
   ```
   mkdir C:\Parity
   git clone https://github.com/parity-finance-platform/parity-calistir.git C:\Parity\uygulama
   ```
2. Başlat: `C:\Parity\uygulama\Parity.cmd`
3. Parity penceresi: adınız, kullanıcı adı `tugce` (hazır), şifre iki kez (en az 12 karakter) → **Kur ve başlat**.
4. Tarayıcıda `yonetici` + aynı şifre → **Hesaplar → Listeyi yükle** → hesap listesi dosyası → **Ayarlar → Kesim saati 17:00** → çıkış.
5. `tugce` + aynı şifre → **Bugün** → gün → klasörü sürükle → Oku → Karşılaştır → Sonuç → Onay (Teams'ten ya da e-postayla bilgi aldım → Onayla ve günü kapat).

## Her gün
- Aç: `C:\Parity\uygulama\Parity.cmd` · Kapat: Parity penceresinde **Kapat** (günün yedeği kendiliğinden alınır).

## Yeni sürüm
1. Parity penceresinde **Kapat**.
2. Terminal: `cd C:\Parity\uygulama` → `git pull`
3. Yeniden aç. Verileriniz (`C:\Parity\veri`) korunur; yeni sürümün veritabanı adımları açılışta kendiliğinden uygulanır.

## Temiz kurulum (program klasörü bozulduysa)
Program klasörünü elle değiştirmek `git pull`'u bozar. O zaman: Parity'yi kapatın → Terminal: `cd C:\Parity` → `ren uygulama uygulama_eski_20261120`
(eski klasör silinmez, kenarda durur) → yukarıdaki `git clone` satırı → `C:\Parity\uygulama\Parity.cmd`. Verileriniz (`C:\Parity\veri`) yerinde kalır, şifreniz değişmez.

## Bu sürümde yeni (15 Aralık 2026) — toplu kesime yeniden alma
- **"Toplu kesimi başlat" kapalıydı** çünkü hazır faturalar daha önce bir kez portalda doldurulmuştu: Parity, aynı fatura iki kez kesilmesin
  diye böyle faturaları toplu kesime kendiliğinden almaz. Şimdi Toplu kesim bölümünde **"Toplu kesime alınmayan faturalar"** listesi var.
- Nasıl: portalda **Taslaklar**'a bakın. Faturanın taslağı **VARSA** faturanın Ayrıntı'sından **"Portalda kaydettim"** deyin. Taslağı
  **YOKSA** portalda o faturanın açık kalmış formunu kapatın, listedeki kutuyu işaretleyin (**"Taslaklar'a baktım: taslağı yok"**) ve
  **Sıraya al** (ya da **Hepsini sıraya al**) deyin. Sonra **Toplu kesimi başlat**.
- Önceki sürümle portalda "İadeye konu olan fatura" tablosu boş kaldıysa: bu sürümde (13 Aralık akşamki düzeltme dahil) yeniden deneyin.
  Yine boş kalırsa ekran görüntüsü + **Tanılama dosyasını indir** → iletin.

## Önceki (13 Aralık 2026 akşam) — toplu kesimin düzeltmesi
- Toplu kesim ilk faturada **"İadeye konu olan fatura" bölümünde** duruyordu ("birden çok düğme var"). Düzeldi: Parity o bölümün kendi
  **Satır Ekle**'sini buluyor; asıl faturanın **tarihi ve numarası** satıra kendiliğinden yazılıyor.
- **Senaryo:** Parity **Temel Fatura**'yı seçer. Portal onu sonradan değiştirirse yeniden seçer; en sonda bir kez daha bakar — Temel Fatura
  değilse o faturayı **kaydetmez** ve durur.
- Bir faturada durursa: o faturayı portalda düzeltip **"Kaydet"e siz basın**, faturanın Ayrıntı'sından **"Portalda kaydettim"** deyin.
  Kalan faturalar için **Toplu kesimi başlat**'a yeniden basın (durduğu fatura sıraya yeniden alınmaz).
- Gerçek portalda henüz denenmedi. İlk faturada yine durursa: ekran görüntüsü + **Tanılama dosyasını indir** → iletin.

## Önceki (13 Aralık 2026 sabah) — toplu kesim
- İade faturası sayfasında, **SAP kalemleri**nin üstünde **Toplu kesim** bölümü var. Parity hazır faturaları sırayla portala yazar ve her
  birini **taslak olarak kaydeder** ("Kaydet"). **"Kaydet ve Gönder"e basmaz: göndermeyi portalda siz yaparsınız.**
- Nasıl: **Portalı aç** → portala kendiniz girin → **Toplu kesimi başlat**.
- **İlk faturada Parity durup size soracak:** portalın "Kaydet"ten sonra gösterdiği mesajı henüz tanımıyor. Sarı kutuda o mesaj yazar.
  Portalda **Taslaklar**'a bakın: taslak kaydedildiyse kutudaki **"Bu mesajı bundan sonra 'kaydedildi' say"** işaretini koyup **Evet,
  kaydedildi**'ye basın. Sonra **Toplu kesimi başlat**'a yeniden basın; sonraki faturalarda sormaz.
- Parity bir faturada bir alanı doğrulayamazsa, portal bir soru ya da hata gösterirse **durur** ve ne olduğunu yazar. O faturaya
  Ayrıntı'dan bakarsınız.
- Durduğunda kutuda **Tanılama dosyasını indir** düğmesi çıkar: dosyayı indirip ekran görüntüsüyle birlikte iletin (içinde portal
  sayfasının yapısı vardır; yazılan değerler yoktur).
- Daha önce doldurduğunuz ama "Portalda kaydettim" demediğiniz faturalar toplu kesime **alınmaz** (elle kaydetmiş olabilirsiniz; aynı
  fatura iki kez kesilmesin). Onlara Ayrıntı'dan tek tek bakın.
- **Durdur** düğmesi o an kesilen fatura bitince durdurur.
- "Elle bakılacak" faturaları onaylayıp toplu kesime katmak **bu sürümde yok**.
- Bu sürümde veritabanı adımı var; açılışta kendiliğinden uygulanır.

## Önceki sürümde yeni (7 Aralık 2026, akşam) — ilk denemenizin düzeltmeleri
- Portalda **Onay Hiyerarşileri** ve **Ft. Seri Kodu** artık kendiliğinden seçilir.
- Satırda **Mal/Hizmet** adına da IADE FATURASI yazılır (ilk sürümde yalnız kod sütununa yazılıyordu).
- **İadeye Konu Olan Fatura Bilgileri** tablosuna asıl faturanın tarihi ve numarası satır olarak eklenir. İlk sürümde eklenmiyordu ama
  Parity "doğrulandı" diyordu — lütfen ilk faturada özellikle buna bakın.
- Sonuçta **Bütün adımlar**'ı açınca her adımın yanında **portaldaki adı** yazar: Parity o değeri portalda hangi alana / sütuna yazdı.
  Bir seçenek listede bulunamazsa listede hangi seçeneklerin olduğu da yazar.
- **Tanılama dosyasını indir** düğmesi artık portal açıkken her zaman görünür (doldurmadan önce de, hepsi doğrulandıysa da). İçinde portal
  sayfasının yapısı vardır; yazdığınız değerler yoktur.
- **İlk faturada şu dört yere bakın:** Onay Hiyerarşileri · Ft. Seri Kodu · İadeye Konu Olan Fatura tablosu · satırdaki Mal/Hizmet.
  Sonra Parity'de **Bütün adımlar**'ı açıp ekran görüntüsünü alın, **Tanılama dosyasını indir**'e basın ve ikisini iletin.
- Parity yine **Kaydet**'e basmaz; toplu kesim bu sürümde yok.
- Bu sürümde veritabanı adımı yok.

## Daha önce yeni (7 Aralık 2026, sabah)
- **Portaldaki formu Parity doldurur.** İade faturası → durumu **Hazır** olan bir faturada **Ayrıntı** → sağda **Portalda doldur** bölümü:
  1. **Portalı aç** — portal ayrı bir tarayıcı penceresinde açılır. Girişi siz yaparsınız (şifre ve doğrulama resmi); Parity şifrenizi görmez.
  2. **Bu faturayı portalda doldur** — Parity "Fatura Oluştur"a basar (şirket sorarsa siz seçip Tamam deyin), sonra formu baştan sona yazar:
     alıcı, tarihler, kur, iade edilen fatura, satırlar; KDV'siz satırda 351'i kendisi seçer.
  3. Parity her alanı yazdıktan sonra geri okur ve sonucu gösterir. **Bakılacak alanlar** çıkarsa onları portalda siz düzeltin.
  4. Portalda formu asıl faturayla karşılaştırın ve **Kaydet**'e **siz** basın ("Kaydet ve Gönder"e değil). Parity kaydetmez.
  5. Parity'de **Portalda kaydettim** deyin: o fatura bir daha doldurulmaz, listede işaretlenir.
- **İlk kullanım bir denemedir:** portalı Parity'yi yazan görmedi. Bir alan doldurulamazsa Parity hangisi olduğunu söyler; o zaman
  **Tanılama dosyasını indir**'e basıp inen dosyayı iletin (içinde portal sayfasının yapısı vardır, yazdığınız değerler yoktur). İlk birkaç
  faturada Kaydet'e basmadan önce her alanı tek tek kontrol edin.
- Parity'nin açtığı tarayıcı penceresi ayrıdır; kendi Edge pencerelerinize ve kayıtlı şifrelerinize dokunmaz. İş bitince pencereyi kapatabilirsiniz.
- Bu sürüm veritabanına bir adım ekler; açılışta kendiliğinden uygulanır, verileriniz yerinde kalır.

## Daha önce yeni (6 Aralık 2026)
- **İade faturası** (yan menüde yeni bölüm): SAP'in açık kalem listesini (Excel) ve listedeki faturaların **XML** dosyalarını bırakın.
  Parity her faturayı SAP kaydıyla eşler, SAP tutarını faturanın KDV hariç tutarıyla kuruşu kuruşuna karşılaştırır ve tutan her fatura
  için portala yazılacak değerleri sırasıyla gösterir (alıcı, kur, tarihler, satırlar; KDV'siz satırda 351). **Ayrıntı**'ya basınca
  sağda açılır; değerin yanındaki küçük düğme onu kopyalar.
- (6 Aralık sürümünde Parity portala yazmıyordu; 7 Aralık sürümüyle portaldaki formu doldurur — yukarıda.) PDF okunmaz: faturanın XML'ini portaldan indirin.
- SAP'te kapanmış (denkleştirilmiş) kaleme "iade kesilmez" der. Tutmayan, faturası eksik ya da kurala uymayan fatura (tevkifatlı, başka
  vergili, kuru belirsiz …) nedeniyle birlikte ayrı gösterilir; onlara elle bakılır.
- **İlk kullanımda** bir faturanın değerlerini asıl faturayla tek tek karşılaştırın: bölüm gerçek bir fatura XML'iyle ilk kez sizde
  denenecek. Okunamayan ya da yanlış görünen bir şey olursa dosyayı silmeden haber verin.
- Bu sürüm veritabanına bir adım ekler; açılışta kendiliğinden uygulanır, verileriniz yerinde kalır.

## Daha önce yeni (22 Kasım 2026, öğleden sonra)
- **Standart Excel'de talimatlar:** o günün satırlarına bağlanan talimatların sayfası resim olarak girer — vadeliler **Investment**
  sayfasında, döviz alımları **FX** sayfasında; T-Base listesinin altında, üçer üçer; her resmin üstünde dosyanın adı ve listedeki
  satırı yazar. Talimatı elle yapıştırmaya gerek kalmaz.
- **Kanıt paketinde talimatlar:** aynı talimatların imzalı asılları paketin `kaynak` klasörüne girer.
- Başka günün, başka şirketin ya da okunamayan talimat Excel'e ve pakete girmez (ekranda uyarı olarak durur).

## Daha önce yeni (22 Kasım 2026, gece)
- **Talimatları klasörden al** artık yalnız o günün vadesine ait vadeli talimatları güne alır. Ertesi günün vadelisinin talimatı (gecelik
  vadeli her gün yeniden konduğu için klasörde yan yana durur) alınmaz; listede "başka günün talimatı (vadesi …)" diye görünür ve kendi
  gününde eşleşir. Böylece her gün çıkan gereksiz "T-Base'de karşılığı yok" uyarısı gelmez. Vadesi bugün olup T-Base'de karşılığı olmayan
  talimat için uyarı yine çıkar. **Mutabakata başla** bu talimatları ayrı ve sakin bir satırda sayar.
- "Paylaşılan talimat" uyarısı (bir talimat iki satıra birden uyduğunda) artık bir kez görünür; önce üç kez görünüyordu.

## Daha önce yeni (20 Kasım 2026)
- **Yeni tasarım** (açık): Bugün'de günün cümlesi ve halkası, dört gösterge, "Karşılaştırmayı izle" — karşılaştırma adım adım bir sahnede oynar
  (dosyalar, ekstreler, üç bakiye, sonuç); "Mutabakata başla" lacivert kartın içinde, iş sürerken tam ekran canlı sahne. Pano'nun üstünde dönemin
  tek cümlesi ve dört kutu (sekmeler aşağıda), Aylık'ta ay sonu kartı ve banka × gün ısı haritası, Hesaplar'da süzgeçler (yükleme sağdaki
  panelde), Ayarlar'da önce okunur özet (değiştirmek "Ayarları değiştir" ile). Sonuç satırının ayrıntısı sağdan açılan "neden tutmuyor" panelinde.
  Hiçbir özellik çıkmadı; sayılar yine sunucudan.
- **Başlatıcı penceresi** yeni görünüşte (lacivert; SAP, T-Base ve banka çizgileri Parity işaretinde buluşur), **simge** lacivert kare.
  Düğmeler aynı: Parity'yi aç, Yedek al, Kapat, Şifremi unuttum, Yedekten geri dön.
- **Talimatları klasörden al** büyük ağ klasöründe artık takılmaz; **Mutabakata başla** talimatları da alır ve aynı basışta karşılaştırır.

## Daha önce yeni (2 Kasım 2026)
- Yükle adımında **Talimatları klasörden al**: Treasury `Archive_New` klasöründeki `_IN_` / `_FX_` talimatlarından günün listesindeki
  tarihlere (+2 gün) uyan ve PMPS unvanı geçenler güne eklenir; klasör yalnız okunur.
- Sonuç adımında vadeli (ve döviz listesi yüklüyse döviz) satırları talimatla karşılaştırılır (**Talimat** sütunu).
- Aynı gün iki ekstrede en son gönderilen önerilir; ekstre adları gün klasöründe görünen adla (`EKSTRELER\ADLI`).
- Günün özetinden **yöneticiye özet e-postası** taslağı (.eml; Outlook'ta açıp siz gönderirsiniz).
- **Kesim saati** (Ayarlar, 17:00) geçince bir önceki iş günü kapanmamışsa üstte sarı hatırlatma şeridi.
- Yapı Kredi'nin aynı sabahki 08:00 cetveli günün kapanışı sayılmaz ("yanlış gün"); öğleden sonraki cetvelde OK notlu ("bakiye saat … itibarıyla").

Veriler yalnız bu bilgisayarda kalır; internete ve dış servislere gönderilmez.
