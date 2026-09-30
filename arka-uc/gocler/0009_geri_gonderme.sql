-- 0009 · Onay yolunda geri gönderme (T-27).
-- Sırası gelen kontrol eden ya da onaylayan, günün sonucunu notla hazırlayana geri gönderebilir. Geri gönderme o çalıştırmayı
-- geçersiz kılar (verilmiş onayları da onunla düşer; kayıtları geçmişte kalır); hazırlayan düzeltip karşılaştırmayı yeniden
-- çalıştırır ve onay yolu baştan akar. Kim, hangi kademede, hangi notla, ne zaman — yalnız eklenir, silinmez.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE geri_gonderme (
    id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calisma_id  bigint      NOT NULL REFERENCES mutabakat_calismasi (id),
    gonderen_id bigint      NOT NULL REFERENCES kullanici (id),
    kademe      text        NOT NULL CHECK (kademe IN ('kontrol', 'onaylayan')),
    aciklama    text        NOT NULL CHECK (length(aciklama) BETWEEN 1 AND 1000),
    gonderildi  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX geri_gonderme_calisma ON geri_gonderme (calisma_id);
