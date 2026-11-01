"""
Hazine talimatları (T-197; Tuğçe 10.10 Word 2 §Hazine + 01.11 cevabı) — bankaya verilen vadeli mevduat (ve ileride döviz) talimatı,
T-Base'in vadeli satırıyla alan alan karşılaştırılır: Miktar = Amount, Brüt Faiz = Interest, Yasal Kesintiler = Withholding Tax,
Net Faiz = Net Gain (Tuğçe'nin eşitlikleri). Ayar TALIMAT_KONTROLU, varsayılan KAPALI (AGENTS kural 8); işlem mutabakatı
(ISLEM_MUTABAKATI) açıkken ve yalnız günün vadeli satırları varken çalışır (mutabakat/islem_adimi.talimat_adimi).

Bu paket okuyucular/ paketinin DIŞINDADIR (12.10 lisans planı: banka okuyucuları korunan parça; talimat okuyucusu örnekler geldikçe
değişeceği için açık kodda kalır). Parçalar: zarf.py (imza zarfından PDF), okuma.py (PDF'ten alanlar), eslestirme.py (saf eşleştirme).
Belge türü "talimat" ve biçim "cms" dosya_turu.py'de tanınır (göç 0032); günün okumasında okunmaz, uyarı da üretmez (hazirlik.py);
içeriği çalıştırmada bu paketle okunur. Gerçek talimatlar depoya girmez; testler uydurma PDF + uydurma imza zarfıyla (talimat_fikstur.py).
"""
