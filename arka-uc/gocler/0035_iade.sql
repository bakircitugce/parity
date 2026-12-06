-- 0035 · İade faturası modülü (T-219; Tuğçe 01.12.2026: SAP'te iade bekleyen her tedarikçi faturası için e-fatura portalında iade
-- faturası kesiliyor; Mehmet 06.12.2026: "Parity'ye ayrı bir modül olarak girsin, yandaki sekmelerde").
-- Modülün belgeleri mutabakatın `dosya` tablosuna GİRMEZ (o tablo gün, banka ve hesap kurallarına bağlı); kendi tablosunda durur:
--   iade_belge          — şirketin iade çalışmasına yüklenen belge: SAP açık kalem dökümü ya da asıl faturanın e-fatura XML'i.
--   iade_belge_kaldirma — listeden çıkarılan belge (kişi çıkardı · yeni SAP dökümü eskisinin yerine geçti · liste temizlendi).
-- İkisi de YALNIZ EKLENİR (uygulama hesabı değiştiremez, silemez — uygulama/yetkiler.py): çıkarılan belge silinmez, çıkarıldığı
-- ayrı satırla yazılır. Geçerli liste = çıkarılmamış belgeler. Sonuç (karşılaştırma, portala yazılacaklar) SAKLANMAZ: her
-- istekte geçerli belgelerden yeniden okunur — okuyucu düzeldiğinde eski sonuç ekranda kalmaz.
-- Ayar IADE_MODULU kapalıyken (varsayılan) bu tablolara hiç yazılmaz.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler, veri taşımaz.

CREATE TABLE iade_belge (
    id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sirket_id   bigint      NOT NULL REFERENCES sirket (id),
    tur         text        NOT NULL CHECK (tur IN ('sap_dokumu', 'fatura')),
    ad          text        NOT NULL CHECK (length(ad) BETWEEN 1 AND 255),
    ozet        text        NOT NULL CHECK (ozet ~ '^[0-9a-f]{64}$'),   -- içeriğin SHA-256 özeti
    boyut       integer     NOT NULL CHECK (boyut > 0),
    icerik      bytea       NOT NULL,
    yukleyen_id bigint      NOT NULL REFERENCES kullanici (id),
    yuklendi    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX iade_belge_sirket ON iade_belge (sirket_id, id);

CREATE TABLE iade_belge_kaldirma (
    belge_id    bigint      PRIMARY KEY REFERENCES iade_belge (id),      -- bir belge bir kez çıkarılır
    neden       text        NOT NULL CHECK (neden IN ('kullanici', 'yeni_dokum', 'temizlik')),
    kaldiran_id bigint      NOT NULL REFERENCES kullanici (id),
    kaldirildi  timestamptz NOT NULL DEFAULT now()
);
