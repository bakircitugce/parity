-- 0036 · İade faturası modülünün ikinci adımı: portalı Parity doldurur (T-220; Mehmet 06.12.2026: "Parity kendisi otomatik kesmesi
-- gerekiyor"). Parity hazır kalemin değerlerini e-fatura portalındaki forma yazar; "Kaydet"e insan basar ve Parity'ye "kaydettim" der.
--   iade_portal_olay — bir kalem (şirket + SAP referansı) için portalda olanların günlüğü:
--     dolduruldu   Parity formu doldurdu (sonuc: tamam · kontrol · eksik)
--     durdu        Parity doldururken durdu (portal uyarı verdi, form dolu çıktı …; sonuc: durdu)
--     kaydedildi   kişi portalda taslağı kaydettiğini bildirdi — aynı kalem bundan sonra yeniden DOLDURULMAZ (mükerrer iade olmasın)
--     geri_alindi  kişi "kaydedildi" bilgisini geri aldı (taslağı portalda sildi) — kalem yeniden doldurulabilir
-- Kalemin bugünkü hâli = son olayı. Tablo YALNIZ EKLENİR (uygulama hesabı değiştiremez, silemez — uygulama/yetkiler.py): geri alma
-- silmez, yeni satır ekler. Forma yazılan değerler burada SAKLANMAZ (belgelerden her istekte yeniden kurulur); yalnız ne oldu, kim, ne zaman.
-- Ayar IADE_PORTAL kapalıyken (varsayılan) bu tabloya hiç yazılmaz.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler, veri taşımaz.

CREATE TABLE iade_portal_olay (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sirket_id    bigint      NOT NULL REFERENCES sirket (id),
    referans     text        NOT NULL CHECK (length(referans) BETWEEN 1 AND 64),
    olay         text        NOT NULL CHECK (olay IN ('dolduruldu', 'durdu', 'kaydedildi', 'geri_alindi')),
    sonuc        text        NOT NULL DEFAULT '' CHECK (sonuc IN ('', 'tamam', 'kontrol', 'eksik', 'durdu')),
    kullanici_id bigint      NOT NULL REFERENCES kullanici (id),
    zaman        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX iade_portal_olay_kalem ON iade_portal_olay (sirket_id, referans, id);
