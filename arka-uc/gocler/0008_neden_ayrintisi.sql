-- 0008 · Sonucun nedeni kod ve değerleriyle (T-19).
-- Türkçe cümle `sebep`te kalır (kayıt budur); ekran ve rapor başka dilde aynı kod ve değerlerden cümle kurar
-- (uygulama/aciklama.py). Önceki çalıştırmaların satırları boş ({}) kalır: onlarda Türkçe cümle gösterilir.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

ALTER TABLE mutabakat ADD COLUMN ayrinti jsonb NOT NULL DEFAULT '{}'::jsonb;
