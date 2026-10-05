"""
Sabah tek tuş (T-135) — "Mutabakata başla": günün banka e-postaları posta kaynağından çekilir, gün klasörüne kaydedilir, güne yüklenir
ve karşılaştırılır; adımlar ekranda canlı (ilerleme.py, iş "sabah"). Ayar SABAH_TEK_TUS, varsayılan KAPALI (AGENTS kural 8).

Neden şimdi ve neden böyle: IT, Parity'nin Tuğçe'nin posta kutusuna bağlanmasına izin verdi (03.10.2026 gece). Tuğçe'nin kendi Python
betiği Microsoft 365 uygulama izniyle değil, bilgisayarındaki Outlook üzerinden DOĞRUDAN bağlanıyordu; Parity de masaüstü paketiyle
(Docker'sız, Tuğçe'nin kullanıcısıyla) aynı bilgisayarda çalışıyor. Betiğin kendisi ve ayrıntılar henüz gelmedi: bu paket kesin
bilinmeyen her şeyi AYAR yapan bir altyapıdır — "altyapı hazır, şunu yapın" diyebilmek için.

Dosyalar (her biri tek iş):
  kaynak.py          ortak türler: PostaKaynagi (tek arayüz), PostaOgesi, Pencere, PostaHatasi (kendi hata kodları)
  outlook.py         Outlook (COM, pywin32; tembel içe aktarma, yalnız Windows) — YALNIZ OKUMA
  outlook_klasor.py  Outlook'ta posta kutusu ve klasörün bulunması (kişinin kutusu / ortak kutu / klasör yolu)
  klasor_kaynagi.py  yerel klasördeki .msg / .eml dosyaları (Tuğçe'nin betiği bir klasöre kaydediyorsa ilk gün bu yol)
  pencere.py         hangi e-posta hangi güne: alınma zamanının penceresi
  gun_klasoru.py     <kök>/ggaayyyy/EKSTRELER ve MAILLER; e-postanın dosya adı; tekrar güvenli kayıt
  secim.py           gönderen süzgeci (hesap listesinin posta_gondericisi), maskeli alan adı, e-postanın daha önce yüklenip yüklenmediği
  akis.py            akışın kendisi (çek → kaydet → yükle → karşılaştır) ve sonucun sayıları
  ayar.py            bayrağın ekrana taşınması (oturum gövdesi; hafif — oturum.py her istekte yükler)
  api.py             POST /api/gunler/{tarih}/sabah-baslat; posta kaynağının ayardan kurulması
  kok.py             gün klasörlerinin kökü: ekranda seçilen yer (kalıcı, göç 0028), seçilmediyse ortam ayarı; seçilen yolun denenmesi
  durum_api.py       GET /api/gunler/{tarih}/sabah (o gün sabah çalıştı mı + kök) ve PUT /api/sabah/klasor (kökün yeri)

Ürün sahibinin iki eki (04.10.2026): o gün sabah en az bir kez başarıyla çalıştıysa düğme "E-postaları yeniden kontrol et" der (bilgi
sunucudan: denetim kaydındaki sabah_baslatildi — durum_api.py); günün klasörünün yeri ilk kullanımda sorulur, sonra bir daha sorulmaz
(kok.py).

Ortak kutu: Outlook'ta posta kutusu önce Namespace.Folders'ta (profildeki kutular) aranır — IT "tam erişim" verince ortak kutu Outlook'a
kendiliğinden eklenir ve klasör ağacının tamamı orada görünür. Bulunamazsa GetSharedDefaultFolder'a düşülür: kutu profilde değil ama
izin var; bu yol yalnız gelen kutusunu güvenle verir (alt klasörler önbellekli kipte okunamayabilir). Ayrıntı outlook_klasor.py.

VARSAYIMLAR — Tuğçe'nin betiği ve ayrıntıları gelince TEK TEK denetlenecek (çoğu ayarla değişir; 3'teki arama aralığı ve günün
kuralı koddadır — T-168, ürün sahibinin kararı):
 1. E-postalar Outlook'tan okunur (POSTA_KAYNAGI=outlook); betik bir klasöre kaydediyorsa ilk gün POSTA_KAYNAGI=klasor + POSTA_KLASORU.
 2. Banka e-postaları "farklı bir posta kutusuna" (ortak kutu olabilir) düşüyor: OUTLOOK_POSTA_KUTUSU = Outlook'ta görünen kutu adı ya da
    adresi; boşsa kişinin kendi kutusu. Klasör OUTLOOK_KLASORU (kökten, Outlook'ta göründüğü gibi: "Gelen Kutusu/Bankalar"); boşsa gelen
    kutusu (dilden bağımsız bulunur).
 3. Hangi e-posta hangi günün (T-168, Tuğçe 05.10.2026: "4'ünün mutabakatı için 3, 4 ve 5'ine bakıyorum"): önceki mutabakat gününün
    00:00'ından şimdiye kadar (en çok sonraki İŞ gününün sonuna kadar: 3, 4, 5) gelenler aranır; e-posta, İÇİNDEKİ ekstrenin TEK sahibi
    olan güne alınır (pencere.py, gun_karari.py: kendi tarihi; sabah cetveli ve hafta sonu / tatil tarihli belge önceki mutabakat günü).
    Geliş saati penceresi yalnız içinden tarih okunamayan e-posta için: günün kendisinde 00:00'dan ertesi mutabakat gününün 12:00'sine
    kadar (POSTA_PENCERE_BASLANGIC / _BITIS / _BITIS_GUNU). Aralıklar üst üste biner: bir e-posta TEK güne yüklenir — iki günün
    ekstresini taşıyan ya da tarihsiz e-postayı önce başlatılan gün alır (secim.py). Kesin bölme istenirse BASLANGIC = BITIS (ör.
    12:00 → ertesi 12:00) yapılır.
 4. Geliş saati penceresinin "ertesi günü" hafta sonunu ve tatili atlar, ay sonu gününü sayar (T-105: 31.10.2026 Cumartesi mutabakat
    günü); arama aralığının sonu ise sonraki İŞ günüdür (ay sonu Cumartesisinden önceki Cuma'nın ekstresi Pazartesi gelir).
 5. Gönderen süzgeci hesap listesinin posta_gondericisi kolonudur (adresin içinde küçük harfle arama, alan adı da yeter — sabah toplamanın
    kuralı). Eşleşmeyen e-posta kaydedilmez, yüklenmez; kaçının atlandığı (maskeli alan adıyla) söylenir.
 6. MAILLER boş açılır (Tuğçe'nin bankalara/ekibe yazışmaları; belge değil). Konu süzgeci yok.
 7. Alınma zamanı Outlook'un ReceivedTime'ıdır (bilgisayarın yerel saati); klasör kaynağında e-postanın kendi zamanı (Türkiye saatine
    çevrilir).
 8. E-posta .msg (Unicode) olarak kaydedilir; klasör kaynağında dosyanın kendi biçimi (.msg / .eml).
 9. Outlook'un nesne modeli güvenlik uyarısı (adres okuma, kaydetme) Tuğçe'nin bilgisayarında çıkmıyor (betiği aynı şeyleri yapıyordu).

Gizlilik: sabahın kendi günlük satırlarına, denetim kayıtlarına (sabah_baslatildi, sabah_baslatilamadi), uç cevabına ve ilerlemeye
e-posta içeriği, konusu ve adresi YAZILMAZ — yalnız sayılar ve maskeli gönderen alan adı ("***@banka.com.tr"). Yükleme mevcut yoldan
geçer (dosyalar.py, eposta_alma.py — değişmedi): elle yüklemedeki gibi e-postanın kendisi ve kaydı (eposta tablosu) kanıt olarak
saklanır; o yolun kendi denetim kaydı (eposta_ayristirildi) konuyu ve göndereni elle yüklemedeki gibi taşır.
"""
