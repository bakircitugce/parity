-- 0032 · Hazine talimatları (T-197; Tuğçe 10.10 §Hazine + 01.11 cevabı: talimat ile T-Base vadeli satırı alan alan karşılaştırılsın).
-- Belge türü "talimat" ve biçim "cms" (e-imza zarfı; Tuğçe'nin "….pdf.cms" ve zarf olan ".pdf" dosyaları) dosya tablosunda tanınır.
-- Çalıştırma başına talimat eşleşmeleri `talimat_eslesme`de: satır başına bir kayıt (eşleşti / tutmuyor / talimat yok / birden çok),
-- satırsız talimat ve okunamayan talimat için de birer kayıt. YALNIZ EKLENİR (uygulama hesabı değiştiremez, silemez — yetkiler.py);
-- çalıştırma geçersiz olunca kayıtları onunla birlikte eski kalır (mutabakat gibi). Ayar TALIMAT_KONTROLU kapalıyken hiç kayıt yazılmaz.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler.

ALTER TABLE dosya DROP CONSTRAINT dosya_tur_check;
ALTER TABLE dosya ADD CONSTRAINT dosya_tur_check
    CHECK (tur IN ('tbase_raporu', 'ekstre', 'eposta', 'investment', 'calisma_dosyasi', 'talimat', 'bilinmiyor'));

ALTER TABLE dosya DROP CONSTRAINT dosya_bicim_check;
ALTER TABLE dosya ADD CONSTRAINT dosya_bicim_check
    CHECK (bicim IN ('xlsx', 'xls', 'csv', 'mt940', 'msg', 'eml', 'pdf', 'txt', 'cms', 'bilinmiyor'));

CREATE TABLE talimat_eslesme (
    id                   bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calisma_id           bigint      NOT NULL REFERENCES mutabakat_calismasi (id),
    islem_mutabakati_id  bigint      REFERENCES islem_mutabakati (id),   -- vadeli satırı; satırsız / okunamayan talimatta NULL
    dosya_id             bigint      REFERENCES dosya (id),              -- talimat dosyası; talimat_yok / birden_cok'ta NULL
    durum                text        NOT NULL CHECK (durum IN ('eslesti', 'tutmuyor', 'talimat_yok', 'birden_cok', 'satirsiz', 'okunamadi')),
    tutmayan             jsonb       NOT NULL DEFAULT '[]'::jsonb,       -- tutmuyor: T-Base alan adları
    alanlar              jsonb,                                          -- okunan talimatın alanları (gösterim; tutarlar metin "1234.56")
    hata                 jsonb,                                          -- okunamadı: {"kod", "neden"}
    olusturuldu          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX talimat_eslesme_calisma ON talimat_eslesme (calisma_id);
