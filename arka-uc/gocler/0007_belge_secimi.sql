-- 0007 · Çatışan belgelerde insanın seçimi (T-17).
-- Aynı hesap-gün için birden çok farklı ekstre gelince sonuç MÜKERRER BELGE olur; kullanıcı hangisinin esas olduğunu seçer.
-- Seçim kişiyle, zamanla ve açıklamasıyla kalır; seçilen dosya günden çıkarılırsa seçim de kalkar.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE gun_secimi (
    tarih     date        NOT NULL,
    iban      iban_metni  NOT NULL,
    dosya_id  bigint      NOT NULL REFERENCES dosya (id),
    secen_id  bigint      REFERENCES kullanici (id),
    secildi   timestamptz NOT NULL DEFAULT now(),
    aciklama  text        NOT NULL DEFAULT '' CHECK (length(aciklama) <= 500),
    PRIMARY KEY (tarih, iban)
);
