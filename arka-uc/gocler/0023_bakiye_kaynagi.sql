-- 0023 · Hareketsiz, bakiyesiz ekstrenin bakiye kaynağı (T-118; Tuğçe 02.10: "ilgili gün için mutlaka bakiye var: ya geçmiş günün aynısı
-- ya da 0"): Garanti döviz hareketsiz günde bakiye yazmaz; bakiye önceki günün kapanışından ('onceki_gun', tarihi yanında) ya da 0'dan
-- ('sifir') konur. 'hareketsiz_belge' = çözülmemiş yer tutucu (OKUNAMADI; süreklilik geçmişine girmez). 'belge' = olağan.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler.

ALTER TABLE ekstre
    ADD COLUMN bakiye_kaynagi text NOT NULL DEFAULT 'belge' CHECK (bakiye_kaynagi IN ('belge', 'hareketsiz_belge', 'onceki_gun', 'sifir')),
    ADD COLUMN bakiye_kaynagi_tarihi date;
