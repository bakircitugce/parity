"""
Okuma önbelleği (T-58) — belgenin içerikten okunuşu veritabanında saklanır; görüntüden okuma (OCR) bir kez yapılır.

Neden: günün dosyaları her sayfa açılışında, her karşılaştırmada ve yeniden hesaplamada baştan okunuyordu. Görüntüden okunan PDF'ler
(Akbank, Ziraat, VakıfBank, Denizbank taraması) saniyeler-dakikalar sürüyor; 🔴 28.09 akşam kutu yeniden başlayınca Akbank PDF'inin ilk
açılışı 15 sn'yi aşıp ekranda "sunucuya ulaşılamadı" gösterdi.

Ne saklanır (saf.py): YALNIZ belgenin içeriğine bağlı okuma — biçim, belge türü ve ekstre belgesinde okuyucunun sonucu (ekstreler,
okunamayan hesaplar ya da okuyucunun hatası). Güne, şirkete ve hesap listesine bağlı adımlar önbelleğe GİRMEZ (saf.py başı).

Anahtar (damga.py): içeriğin SHA-256 özeti + sürüm damgası. Damga okumayı etkileyen her şeyi taşır: okuyucuların ve tespit kurallarının
KODU (dosya özetleri, süreç açılırken), okuyucuların ad/sürüm listesi, görüntüden okuma aracının sürümü ve dil dosyalarının özetleri,
kitaplık sürümleri, elle artırılan ONBELLEK_SURUMU. Biri değişince kayıt eski sayılır, belge kendiliğinden yeniden okunur ve üstüne yazılır.

Yanlış ya da eskimiş sonuç dönmez (onbellek.py): damgası tutmayan, çözülemeyen ya da biçimi bozuk kayıt kullanılmaz (günlüğe uyarı,
belge yeniden okunur — fail-safe). Okuma sırasında araç hata verdiyse (okuyucular/ocr_araci.py), okuyucu çöktüyse ya da dosya hiç
açılamadıysa ("dosya" kodu: bozuk dosya ya da çalışmayan araç; hata metinleri T-102'de sadeleşecek) sonuç SAKLANMAZ. Saklanmadan önce
kayıt çözülüp aynısı mı diye bakılır.

Önbellek iş verisi değildir: silinse bir şey kaybolmaz (belgeler yeniden okunur); denetim kaydına yazılmaz. Okuma önizlemesi (GET)
de kayıt yazabilir. Kayıt isteğin kendi veritabanı işleminde yazılır; aynı belgeyi aynı anda yazan başka işlem varsa beklenmez, atlanır.
Tablo: okuma_onbellegi (gocler/).
"""
