-- 0005 · Günün dosyaları, çalıştırmanın uyarıları ve hesabın kısa adı.
-- Kullanıcı bir günün mutabakatına dosya ekler (T-Base raporu, ekstreler); karşılaştırma yalnız o günün dosyalarıyla çalışır.
-- Aynı dosya birden çok güne eklenebilir (ör. geç gelen belge). Çıkarılırsa kaydı denetim kaydında kalır.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE gun_dosyasi (
    tarih      date        NOT NULL,
    dosya_id   bigint      NOT NULL REFERENCES dosya (id),
    ekleyen_id bigint      REFERENCES kullanici (id),
    eklendi    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tarih, dosya_id)
);

-- Çalıştırmanın uyarıları (listede olmayan hesap, okunamayan dosya…) ve esas alınan T-Base raporu
ALTER TABLE mutabakat_calismasi ADD COLUMN uyarilar jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE mutabakat_calismasi ADD COLUMN rapor_dosyasi text NOT NULL DEFAULT '';

-- Hesabın ekranda görünen kısa adı (ör. "Akbank TL vadesiz"); boşsa IBAN gösterilir
ALTER TABLE hesap ADD COLUMN kisa_ad text NOT NULL DEFAULT '' CHECK (length(kisa_ad) <= 60);

-- Farkta hangi taraf ayrılıyor (motorun verdiği hâliyle; tolerans hesaba katılmış): banka · tbase · sap · hepsi
ALTER TABLE mutabakat ADD COLUMN tutmayan text NOT NULL DEFAULT '' CHECK (tutmayan IN ('', 'banka', 'tbase', 'sap', 'hepsi'));
