-- 0037 · İade — toplu kesim (T-223; Tuğçe 07.12.2026: "Hazır olan faturaları toplu şekilde kestirebilir miyiz?"; Mehmet 07.12.2026
-- 17:41 "evet": toplu kesimde "Kaydet"e — yalnız taslak — Parity basar; "Kaydet ve Gönder"e basılmaz, gönderme insanda).
--   iade_portal_olay'a yeni olay ve yeni sonuç:
--     kayit_belirsiz            Parity "Kaydet"e basmak üzere (basmadan ÖNCE yazılır: süreç o an ölse de kalem kilitli kalsın) ya da
--                               bastı ama sonucu doğrulayamadı. Kalem, kişi "kaydedilmiş" ya da "kaydedilmemiş" diyene kadar yeniden
--                               DOLDURULMAZ (aynı faturaya iki iade kesilmesin).
--     kaydedilmedi              "Kaydet"ten sonra kişi "kaydedilmedi" dedi ya da Parity son anda basmadı (araya uyarı girdi …). Form
--                               portalda dolu ve açık kalmış olabilir: kalem kilitli DEĞİL ama toplu kesime de alınmaz — kişi portalda
--                               elle kaydedip söylemeyi unutursa toplu kesim aynı faturayı ikinci kez kesmesin; tek tek ele alınır.
--     kaydedildi + sonuc parity "Kaydet"e Parity bastı ve portalın mesajını tanıdı (sonuc boşsa kişi kendisi bildirmiştir — 0036).
--   iade_portal_mesaj — portalın "Kaydet"ten sonra gösterdiği ve kişinin "bu, kaydedildi demek" dediği mesajın KALIBI (küçük harf,
--     rakam taşıyan sözcükler # yapılmış). Parity yalnız kalıbı burada olan mesajı "kaydedildi" sayar; tanımadığı mesajda durur ve
--     sorar. Kalıp koda yazılmaz: portalı Parity'yi yazan görmedi; mesajı ilk gören kişi öğretir. Tablo YALNIZ EKLENİR.
-- Ayar IADE_TOPLU kapalıyken (varsayılan) bu olaylar yazılmaz, bu tabloya dokunulmaz.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ. Bu dosya 0036'nın iki denetimini GENİŞLETİR (eski değerlerin hepsi geçerli kalır);
-- veri taşımaz, satır değiştirmez.

ALTER TABLE iade_portal_olay DROP CONSTRAINT iade_portal_olay_olay_check;
ALTER TABLE iade_portal_olay ADD CONSTRAINT iade_portal_olay_olay_check
    CHECK (olay IN ('dolduruldu', 'durdu', 'kaydedildi', 'geri_alindi', 'kayit_belirsiz', 'kaydedilmedi'));
ALTER TABLE iade_portal_olay DROP CONSTRAINT iade_portal_olay_sonuc_check;
ALTER TABLE iade_portal_olay ADD CONSTRAINT iade_portal_olay_sonuc_check
    CHECK (sonuc IN ('', 'tamam', 'kontrol', 'eksik', 'durdu', 'parity'));

CREATE TABLE iade_portal_mesaj (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sirket_id    bigint      NOT NULL REFERENCES sirket (id),
    kalip        text        NOT NULL CHECK (length(kalip) BETWEEN 1 AND 300),
    kullanici_id bigint      NOT NULL REFERENCES kullanici (id),
    zaman        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (sirket_id, kalip)
);
