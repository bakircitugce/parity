-- 0003 · Giriş denemeleri kullanıcı adına göre tutulur — hesap var olsun olmasın aynı sayaç, aynı kilit.
-- 🔴 GPT incelemesi (27.09.2026, R5): kilit yalnız var olan hesaplarda devreye girdiği için, altıncı denemede
-- "kilitli" cevabı hesabın varlığını ele veriyordu. Artık her kullanıcı adı (olmayanlar dahil) aynı kuralla kilitlenir.
-- Kullanıcı adının kendisi değil, küçük harfli SHA-256 özeti tutulur (tahmin edilen adlar tabloda okunmaz).
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE giris_denemesi (
    ad_ozeti      text        PRIMARY KEY,
    hatali        integer     NOT NULL DEFAULT 0,
    kilitli_bitis timestamptz,
    son_deneme    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX giris_denemesi_son ON giris_denemesi (son_deneme);

COMMENT ON COLUMN kullanici.hatali_giris IS 'kullanılmıyor — 0003 ile giris_denemesi tablosuna taşındı';
COMMENT ON COLUMN kullanici.kilitli_bitis IS 'kullanılmıyor — 0003 ile giris_denemesi tablosuna taşındı';
