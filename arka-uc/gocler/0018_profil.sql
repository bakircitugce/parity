-- 0018 · Kullanıcı profili (T-61): unvan ve profil fotoğrafı. Üst bardaki kullanıcı rozeti ad + unvan + fotoğraf gösterir
-- (Mehmet 28.09: "Tuğçe resmini atacak; resmi, adı, unvanı olacak"). Fotoğraf küçük tutulur (en çok 512 KB; ekran 256×256'ya
-- küçültüp gönderir), türü sunucuda içerikten (sihirli baytlar) doğrulanır. Kişi kendi profilini, yönetici herkesinkini değiştirir.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

ALTER TABLE kullanici
    ADD COLUMN unvan            text        NOT NULL DEFAULT '' CHECK (length(unvan) <= 120),
    ADD COLUMN fotograf         bytea       CHECK (fotograf IS NULL OR octet_length(fotograf) <= 524288),
    ADD COLUMN fotograf_tur     text        CHECK (fotograf_tur IS NULL OR fotograf_tur IN ('image/png', 'image/jpeg', 'image/webp')),
    ADD COLUMN fotograf_degisti timestamptz,
    ADD CONSTRAINT kullanici_fotograf_turu_birlikte CHECK ((fotograf IS NULL) = (fotograf_tur IS NULL));
