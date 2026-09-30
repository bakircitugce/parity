-- 0001 · Kurulum bilgisi — bu veritabanının kimliği ve ilk kurulum zamanı.
-- Kanıt paketinde ("bu rapor hangi kurulumdan çıktı") ve destekte kullanılır.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır (uygulama/goc.py denetler).

CREATE TABLE kurulum (
    anahtar     text        PRIMARY KEY,
    deger       text        NOT NULL,
    guncellendi timestamptz NOT NULL DEFAULT now()
);

INSERT INTO kurulum (anahtar, deger) VALUES
    ('kurulum_kimligi', gen_random_uuid()::text),
    ('ilk_kurulum', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'));
