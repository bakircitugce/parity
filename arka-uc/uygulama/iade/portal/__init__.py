"""
İade faturası modülünün ikinci adımı (T-220) — Parity e-fatura portalındaki iade faturası formunu KENDİSİ doldurur.

Mehmet 06.12.2026: "Parity kendisi otomatik kesmesi gerekiyor." İlk adım (T-219) değerleri hazırlayıp gösteriyordu; yazmak insandaydı.
Tuğçe'nin kendi aracı "351'i asla seçemiyordu": seçeneği görünen yazısıyla arıyor, alanları sayfanın o an ürettiği numaralarla buluyordu.

Nasıl çalışır:
  tarayici.py   bu bilgisayarda kurulu Edge / Chrome'u Parity'ye ait ayrı profille açar (yeni program kurulmaz)
  cdp.py        tarayıcının yerel hata ayıklama kapısıyla konuşur (Python'un kendi kütüphanesiyle; yeni bağımlılık yok)
  sayfa.py      portal sekmesine bağlanır, formun çerçevesini bulur, yardımcı betiği orada çalıştırır
  yardimci.js · izgara.js · harita.js   sayfada çalışan yardımcı: alanı bulur, yazar, listeden KODLA seçer, geri okur; tanılama haritası
  tarif.py      hazırlanan değerlerden adım listesi: hangi alana ne yazılacak, alan nasıl bulunacak, nasıl doğrulanacak
  doldurucu.py  adımları sırayla çalıştırır, her birini geri okunan değerle doğrular
  robot.py      tek iş, canlı ilerleme, boş formu bulma / açtırma, tanılama dosyası
  kayit.py · api.py   portal olaylarının kaydı (göç 0036) ve uçlar

İlk sürümün sınırları (docs/kararlar.md, 06.12.2026 gece):
- Portala girişi İNSAN yapar; Parity şifre görmez. "Kaydet"e İNSAN basar; Parity "Kaydet ve Gönder"e hiç dokunmaz.
- Parity yalnız portalın adresindeki sekmeyle konuşur; sunucusu internete çıkmaz (konuştuğu yer bu bilgisayardaki tarayıcıdır).
- Bulunamayan alan için tahmin yok: adım "yapılamadı" diye işaretlenir, tanılama dosyasına sayfanın yapısı yazılır.
- Gerçek portal bu kod yazılırken GÖRÜLMEDİ (giriş insanda). Testler, Tuğçe'nin kaydından bilinenlerle kurulmuş sahte bir portalda
  ve gerçek tarayıcıda koşar (testler/iade_portal_sahte/). İlk gerçek deneme Tuğçe'de yapılır; takılan adım tanılama dosyasından düzeltilir.
"""
