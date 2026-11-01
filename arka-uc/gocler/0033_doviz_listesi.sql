-- 0033 · T-Base döviz listesi ve döviz talimatı (T-42c; T-197 döviz adımı — Mehmet 01.11 sıra 7).
-- "<ggaayyyy> FX.xls" dökümü belge türü "doviz_listesi" olarak tanınır (dosya tablosu). Ayar DOVIZ_LISTESI açıkken okunur: çalıştırma
-- liste düzeyi durumu `islem_listesi`ne (liste = 'doviz'), satırları `islem_doviz`e yazar — ikisi de YALNIZ EKLENİR (uygulama hesabı
-- değiştiremez, silemez — yetkiler.py); çalıştırma geçersiz olunca kayıtlar onunla birlikte eski kalır. Döviz talimatı (talimat/
-- okuma_doviz.py) bir döviz satırıyla eşleşir: eşleşme `talimat_eslesme`de `islem_doviz_id` ile (vadeli satırı `islem_mutabakati_id`;
-- bir kayıtta en çok biri dolu). Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler.

ALTER TABLE dosya DROP CONSTRAINT dosya_tur_check;
ALTER TABLE dosya ADD CONSTRAINT dosya_tur_check
    CHECK (tur IN ('tbase_raporu', 'ekstre', 'eposta', 'investment', 'doviz_listesi', 'calisma_dosyasi', 'talimat', 'bilinmiyor'));

ALTER TABLE islem_listesi DROP CONSTRAINT islem_listesi_liste_check;
ALTER TABLE islem_listesi ADD CONSTRAINT islem_listesi_liste_check CHECK (liste IN ('vadeli', 'doviz'));

-- Döviz listesinin satırları (T-Base'in yazdığı gibi; kur altı haneye kadar, yuvarlanmaz). Banka karşılaştırması bu sürümde yok:
-- satır yalnız talimatla karşılaştırılır (talimat_eslesme), sonuç kolonu yoktur.
CREATE TABLE islem_doviz (
    id                 bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calisma_id         bigint      NOT NULL REFERENCES mutabakat_calismasi (id),
    dosya_id           bigint      NOT NULL REFERENCES dosya (id),            -- okunan liste
    satir_no           integer     NOT NULL CHECK (satir_no >= 1),
    islem_no           text        NOT NULL,                                 -- Transaction No ("" olabilir)
    islem_tarihi       date        NOT NULL,                                 -- Transaction Date (= listenin günü)
    valor_tarihi       date        NOT NULL,
    tur_metni          text        NOT NULL,                                 -- "Buy"
    aciklama           text        NOT NULL,                                 -- Description ("A/P", "DIVIDEND")
    banka_metni        text        NOT NULL,
    para_birimi        text        NOT NULL,                                 -- alınan / satılan döviz (ISO)
    tutar              tutar       NOT NULL,                                 -- Amount (döviz)
    kur                numeric     NOT NULL CHECK (kur > 0 AND scale(kur) <= 6),  -- Rate; yazıldığı gibi
    karsi_banka_metni  text        NOT NULL,
    karsi_para_birimi  text        NOT NULL,                                 -- TRY
    karsi_tutar        tutar       NOT NULL,                                 -- Corr. Amount (TL karşılığı)
    alanlar            jsonb       NOT NULL,                                 -- dosyadaki bütün hücreler [[başlık, yazı], …] (kanıt, rapor)
    olusturuldu        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (calisma_id, satir_no)
);
CREATE INDEX islem_doviz_calisma ON islem_doviz (calisma_id);

ALTER TABLE talimat_eslesme ADD COLUMN islem_doviz_id bigint REFERENCES islem_doviz (id);
ALTER TABLE talimat_eslesme ADD CONSTRAINT talimat_eslesme_tek_satir
    CHECK (islem_mutabakati_id IS NULL OR islem_doviz_id IS NULL);
