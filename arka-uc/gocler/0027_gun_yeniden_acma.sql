-- 0027 · Kapanmış günü yeniden açma (T-106; Tuğçe 03.10: "Yeniden açıp ekstreyi koyuyorum; yetki sınırlaması olmaksızın tanımlı
-- mutabakatı yapan kişiler ekstre koyabilir"). Geç gelen ekstreyle kapanmış günü tamamlamak için hazırlayan ya da yönetici günü NEDEN
-- yazarak yeniden açar: kapanmış çalıştırma geçersiz olur (onayları onun tarihçesinde kalır), gün açılır, ekstre eklenir, yeniden
-- karşılaştırılıp yeniden onaylanır. Eski kapanışın raporu, standart Excel'i ve kanıt paketi o çalıştırmanın numarasıyla
-- (?calisma=N) indirilebilir kalır ve kapanıştakiyle aynı çıkar.
-- Ayar: gun_yeniden_acma (varsayılan KAPALI — yeni özellik kapalı başlar, AGENTS kural 8). Sonucu etkilemez: değişince günler yeniden
-- hesaplanmaz, çalıştırmanın ayar özetine girmez.
-- Tablo: her yeniden açma bir satır, YALNIZ EKLENİR (uygulama/yetkiler.py). `kapanis` = kapanış anındaki günün hâli (gün kapalıyken
-- değişemez; yeniden açılınca değişebilir): geçerli hazine ve muhasebe teyidi (oklar), belge seçimleri, günün dosyaları (güne ekleniş
-- zamanı ve yükleyenle) ve kredi / döviz beyanı. Eski kapanışın raporu bunları buradan kurar; çalıştırmaya bağlı her şey (sonuç, onay,
-- vadeli) zaten çalıştırmanın kendi kaydındadır. Çalıştırmanın kullandığı dosyaların özetleri bugün de saklanıyor
-- (mutabakat_calismasi.dosya_ozetleri); güne ekleniş zamanı ve belge seçimi saklanmıyordu — dosya günden çıkarılınca kayboluyordu.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Göç yalnız ekler, veri taşımaz.

ALTER TABLE ayarlar
    ADD COLUMN gun_yeniden_acma boolean NOT NULL DEFAULT false;

CREATE TABLE gun_yeniden_acma (
    id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sirket_id  bigint      NOT NULL REFERENCES sirket (id),
    tarih      date        NOT NULL,
    calisma_id bigint      NOT NULL UNIQUE REFERENCES mutabakat_calismasi (id),  -- geçersiz kılınan kapanmış çalıştırma (bir kez açılır)
    -- neden: baştaki / sondaki boşluk atılmış; boşluk sayılmadan en az 10, en çok 500 karakter (uç da aynı kuralı uygular)
    neden      text        NOT NULL CHECK (length(neden) <= 500 AND length(regexp_replace(neden, '\s', '', 'g')) >= 10),
    acan_id    bigint      NOT NULL REFERENCES kullanici (id),
    acildi     timestamptz NOT NULL DEFAULT now(),
    kapanis    jsonb       NOT NULL CHECK (jsonb_typeof(kapanis) = 'object')
);
CREATE INDEX gun_yeniden_acma_gun ON gun_yeniden_acma (sirket_id, tarih, id);
