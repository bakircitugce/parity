"""
İade faturası modülü (T-219) — Parity'nin mutabakattan AYRI ilk modülü (Mehmet 06.12.2026: "ayrı bir modül gibi, yandaki sekmelerde;
Parity'yi bir platform olarak düşünürüz"). Ayar IADE_MODULU; KAPALI başlar (AGENTS kural 8).

İş (Tuğçe'nin iş aktarım belgesi, 01.12.2026): SAP'te iade bekleyen (açık kalem) her tedarikçi faturası için e-fatura portalında o
tedarikçiye iade faturası kesilir. İade faturasına girilen her bilgi ASIL faturadan birebir alınır; hiçbiri tahminle girilmez.

Bu adımın yaptığı (portala DOKUNMAZ, hiçbir sisteme yazmaz):
1. Kişi SAP'in açık kalem dökümünü (Excel) ve asıl faturaların e-fatura XML'lerini yükler.
2. Parity okur; her SAP kalemini faturasıyla eşler (Reference = fatura numarası) ve tutarı karşılaştırır.
3. Tutan her kalem için portala yazılacak değerleri hazır gösterir; tutmayanı nedeniyle insana bırakır.

Tuğçe'nin kuralları (06.12.2026): SAP tutarı = fatura matrahı (KDV hariç), kuruşu kuruşuna · KDV'si %0 olan satırda iade faturasında
her zaman 351 · asıl faturanın XML'i portaldan indirilebiliyor (PDF okunmaz: PDF'ten okuma tahmindir).

Dosyalar: fatura_xml.py (e-fatura XML okuyucusu) · fatura_denetimi.py (fatura basit kurala uyuyor mu) · sap_dokumu.py (SAP dökümü
okuyucusu) · karsilastirma.py (eşleme ve sonuç; saf) · form.py (portala yazılacaklar; saf) · saklama.py (veritabanı) · gorunum.py
(ekrana giden gövde) · api.py (uçlar).

Sonraki adım (ayrı görev, ayrı onay): portal formunu doldurma — yalnız "her faturada bekle", giriş ve doğrulama resmi insanda.
"""
