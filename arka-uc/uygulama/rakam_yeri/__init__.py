"""
Rakamın yeri (T-132) — sonuç ekranındaki bir rakamın (banka kapanışı, açılış, hareket tutarı) belgedeki yeri.

Soru "bu rakam nereden geldi?"dır; cevap belgenin o sayfası, rakamın yeri işaretli (PDF) ya da o satırın çevresindeki satırlar
(MT940, metin, e-posta gövdesi, Excel). Yer okunurken saklanmaz: tıklanınca belge AYNI okuma yolundan yeniden okunur (okuyucunun
satırı/hücresi), rakam o satırda aranır ve bulunduğu yer işaretlenir. Böylece eski kayıtlarda da çalışır, okuma yolu değişmez, göç
gerekmez; okuyucu sonradan değişse de işaret o anki okumayla tutarlıdır.

Değişmez kural: YANLIŞ YER İŞARETLENMEZ. Rakam okuyucunun satırında tutarı birebir tutan tek yazım olarak bulunursa kutusu, aynı
tutar o satırda birden çok kez geçiyorsa satırın kendisi işaretlenir; bulunamazsa, belirsizse ya da rakam belgede ayrıca yazmıyorsa
(okuyucu başka değerlerden çıkardıysa) hiçbir yer işaretlenmez ve nedeni açıkça söylenir ("yer işaretlenemedi, sayfa N").

Parçalar: sayi.py (metindeki tutar yazımları) · yer.py (sonucun biçimi) · okuma.py (belgeyi yeniden okuyup alanın kaynağını bulur,
türetilmiş değerleri ayırır) · pdf_yeri.py (metin katmanı: pdfium karakter kutuları) · ocr_yeri.py (görüntüden okunan sayfa: sözcük
kutuları) · metin_yeri.py (MT940, metin, Excel: çevredeki satırlar) · resim.py (işaretli sayfa görüntüsü) · sorgu.py (veritabanı) ·
govde.py (sonuç gövdesine eklenen alanlar) · api.py (adresler). Ayar KAYNAK_GOSTERIMI (varsayılan kapalı): kapalıyken adresler yok,
gövdeler bugünküyle birebir aynı.
"""
