-- 0006 · OK'lar (Hazine, Muhasebe) ve üç kademe onay (hazırlayan → kontrol eden → onaylayan).
-- OK: ekibin "kayıtlarım tamam" bildirimi. Sistem dışından gelir (e-posta, telefon); hazırlayan kim bildirdiğiyle kaydeder.
--     O anki günün dosyalarına bağlıdır: günün dosyaları değişirse düşer, yeniden alınır.
-- Onay: bir çalıştırmaya (sonuç + dosyalar + ayarlar) bağlıdır. Çalıştırma geçersiz olursa (yeniden çalıştırma, dosya ya
--     da ayar değişimi) onayları da geçersiz sayılır; kayıtları geçmiş olarak kalır. Onaylar yalnız eklenir.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE gun_ok (
    id             bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tarih          date        NOT NULL,
    ekip           text        NOT NULL CHECK (ekip IN ('hazine', 'muhasebe')),
    bildiren       text        NOT NULL CHECK (length(bildiren) BETWEEN 1 AND 200),  -- ör. "Hazine – e-posta, 18:05"
    kaydeden_id    bigint      REFERENCES kullanici (id),
    kaydedildi     timestamptz NOT NULL DEFAULT now(),
    dosya_ozetleri jsonb       NOT NULL DEFAULT '[]'::jsonb,
    durum          text        NOT NULL DEFAULT 'gecerli' CHECK (durum IN ('gecerli', 'dustu')),
    dusme_nedeni   text        NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX gun_ok_gecerli ON gun_ok (tarih, ekip) WHERE durum = 'gecerli';

CREATE TABLE onay (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calisma_id   bigint      NOT NULL REFERENCES mutabakat_calismasi (id),
    kademe       text        NOT NULL CHECK (kademe IN ('hazirlayan', 'kontrol', 'onaylayan')),
    onaylayan_id bigint      NOT NULL REFERENCES kullanici (id),
    onaylandi    timestamptz NOT NULL DEFAULT now(),
    aciklama     text        NOT NULL DEFAULT '' CHECK (length(aciklama) <= 1000),
    UNIQUE (calisma_id, kademe),
    UNIQUE (calisma_id, onaylayan_id)  -- aynı kişi iki kademeyi onaylayamaz (görevler ayrılığı)
);
