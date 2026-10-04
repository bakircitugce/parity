-- 0022 · Ay sonu istisnası (T-114; Tuğçe 30.09.2026: "payroll hesapları ve bakiyesi & ekstresi 0 olan IBAN'lar için de onay
-- verebilir"): hesap listesinde işaretli hesap (payroll gibi, ekstresi gelmeyen) ay sonu kapanışını engellemez. Sıfır bakiyeli hesap
-- kuralı veri istemez (mutabakat/ay_sonu.py acik_hesap_mi). Listenin isteğe bağlı `ay_sonu_istisnasi` kolonundan dolar (evet/hayır).
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Göç yalnız ekler, veri taşımaz.

ALTER TABLE hesap ADD COLUMN ay_sonu_istisnasi boolean NOT NULL DEFAULT false;
