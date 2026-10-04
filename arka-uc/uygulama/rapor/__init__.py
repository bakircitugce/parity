"""
Rapor (T-18) — günün mutabakat raporu (Excel) ve kanıt paketi (ZIP).

- `veri.py`      raporun bilgisi: ekranla AYNI sorgulardan (mutabakat/sorgular.py) + onay, OK, dosya, denetim kaydı, dönemin onay kipi
- `etiketler.py` Türkçe / İngilizce başlıklar, sonuç adları, uyarı / dosya türü ve tarih bazı adları, notlar
- `stil.py`      ortak hücre görünümü (T-57): marka ve durum renkleri, yazı tipleri, tablo bandı, Türkiye saati, tutar hücresi
- `sayfa.py`     ortak sayfa görünümü (T-57): yazdırma (geniş sayfa iki kâğıt enine), logo, eksi / sıfır tutar rengi, dosya özellikleri
- `cubuk.py`     veri çubuklarını düz dolgulu yapar (Excel 2010 uzantısı; openpyxl yalnız geçişli 2007 çubuğunu yazıyor)
- `ozet_ortak.py` iki raporun Özet'inde ortak parça: bölüm arası boşluk, "Sonuç sayıları" tablosu
- `eposta_taslagi.py` gönderilmemiş e-posta taslağı (.eml, X-Unsent: 1) yazıcısı — T-134 eksik ekstre talepleri (mutabakat/eksik_ekstre_*.py)
- `excel.py`     Excel: Özet · Sonuçlar · Dosyalar · Daily Transactions; Sonuçlar ve Dosyalar burada, tutarlar sayı hücresi
- `gun_ozet.py`  Özet sayfası (başlık bloğu, gün bilgileri, sonuç sayıları, onaylar, hazine ve muhasebe teyidi, uyarılar)
- `gunluk_islemler.py` Daily Transactions sayfası (Tuğçe'nin şablonu, para birimi toplamları iki yoldan, banka toplamı notu)
- `islem_sayfalari.py` T-42 işlem mutabakatı açıkken Investment (Vadeli) · Loan (Kredi) · FX (Döviz); kapalıyken hiçbiri eklenmez
- `vadeli_sayfasi.py` Investment (Vadeli): T-Base listesi, T-Base'in kendi hesabının denetimi, bankanın girişi, toplamlar iki yoldan
- `islem_ortak.py` üç sayfanın ortak parçaları (başlık bloğu, başlık bandı, durum satırı) · `islem_etiketleri.py` TR / EN adları
- `pano_excel.py` pano dönem raporu (T-69): Özet · Günler · Bankalar · Hesaplar · Dağılımlar; tablolar burada
- `pano_ozet.py` pano Özet sayfası (başlık bloğu, dönem özeti ve ilerleme çubuğu, sonuç sayıları, para birimleri)
- `pano_grafik.py` Günler sayfasının oran grafiği (Excel'in kendi grafiği) ve kâğıt planı (grafik tablonun son kâğıdına)
- `pano_hucre.py` pano hücre kuralları: yüzde / tarih hücresi, veri çubuğu
- `ay_veri.py`   ay raporunun bilgisi (T-90): Aylık mutabakat sayfasının aynı gövdesi (ay_api), ay sonu gününün sonuç satırları, kapanışlar
- `ay_excel.py`  ay raporu (T-90): Özet · Ay sonu · Günler · Açık hesaplar; `ay_ozet.py` Özet sayfası; `ay_etiketleri.py` TR / EN adları
- `standart.py`  standart Excel (T-116): Tuğçe'nin günlük Excel'inin düzeni (şablon sablon/standart.xlsx) · `standart_ortak.py` ortak
                 parçalar · `standart_islem.py` Investment satırları + Investment/FX kontrol formülleri (T-129) · `simge_dizilisi.py` ekstre
                 simgelerinin Tuğçe'nin dizilişiyle yeri (T-129) · `gomme.py` simge olarak gömme · `ekran_resmi.py` T-Base görünüm resimleri
- `paket.py`     ZIP: rapor, sonuç CSV, kaynak dosyalar, denetim kaydı, içindekiler (her parçanın SHA-256 özeti)
- `api.py`       GET /api/gunler/{tarih}/rapor.xlsx · GET /api/gunler/{tarih}/standart.xlsx (T-116) · GET /api/gunler/{tarih}/kanit.zip ·
                 GET /api/pano/donem/rapor.xlsx · GET /api/aylar/{ay}/rapor (T-90)
Aynı çalıştırma için paket her indirmede bayt bayt aynıdır (zaman damgaları çalıştırmanın zamanı); paketin kendi özeti de kanıttır.
"""
