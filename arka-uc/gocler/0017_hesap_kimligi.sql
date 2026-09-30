-- 0017 · Hesap kimlikleri (T-48): bankanın ekstrede yazdığı IBAN dışı hesap kimliği (QNB/HSBC MT940 :25: hesap no) → hesap.
-- Hesap listesinin isteğe bağlı `hesap_no` kolonundan dolar (birden çok yazım `|` ile). Bir belge tek hesaba düşmezse
-- bağlanmaz, insana düşer (uygulama/eslesme.py). Maskeli IBAN listesiz çözülür (desen hesap listesindeki IBAN'ı süzer).
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE hesap_kimligi (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hesap_id  bigint NOT NULL REFERENCES hesap (id),
    tur       text   NOT NULL CHECK (tur IN ('hesap_no')),
    deger     text   NOT NULL CHECK (length(deger) BETWEEN 1 AND 120),  -- boşluksuz, büyük harf
    UNIQUE (hesap_id, tur, deger)
);
CREATE INDEX hesap_kimligi_deger ON hesap_kimligi (tur, deger);
