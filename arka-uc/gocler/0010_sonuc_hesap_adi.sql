-- 0010 · Sonuç satırında hesabın çalıştırma anındaki adı (GPT incelemesi 27.09.2026, S7).
-- Rapor, ekran ve kanıt paketi hesabın adını güncel ana listeden değil bu kayıttan okur: ana liste sonradan değişse de
-- kapanmış günün kanıtı bayt bayt aynı kalır. Eski satırlarda boştur (NULL): o zaman güncel ad kullanılır.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

ALTER TABLE mutabakat ADD COLUMN hesap_adi text;
