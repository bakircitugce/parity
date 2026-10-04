-- 0026 · Standart Excel'in "Banka" sütunu hesap başına sabit metin (T-116; Mehmet 03.10.2026: "onun yazdığı gibi sabitle"): Tuğçe
-- "Daily Transactions" sayfasının U sütununa her hesap için hep aynı yazıyı yazar (e-posta konusu, dosya adı kalıbı ya da "Mail ile
-- talep ediliyor: <banka kişileri>"). Doluysa rapor bu yazıyı olduğu gibi yazar; boşsa bugünkü kural (e-posta konusu → dosya adı →
-- "Mail ile talep ediliyor: <gönderici>"; payroll'da boş) sürer. Hesap listesinin isteğe bağlı `standart_banka_yazisi` kolonundan
-- dolar (kolon yoksa var olan yazı korunur); Tuğçe'nin Excel'inden çıkaran araç: araclar/standart_banka_yazisi_cikar.py.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Göç yalnız ekler, veri taşımaz.

ALTER TABLE hesap ADD COLUMN standart_banka_yazisi text NOT NULL DEFAULT '' CHECK (length(standart_banka_yazisi) <= 500);
