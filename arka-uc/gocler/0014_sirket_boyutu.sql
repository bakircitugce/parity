-- 0014 · Şirket boyutu (T-36): kullanıcı şirketlere bağlanır; gün, dosya, OK, seçim ve çalıştırma şirketle anahtarlanır.
-- Aynı tarihte iki şirketin mutabakatı ayrı günlerdir: birinin dosyası, OK'si, onayı ötekini düşürmez.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

-- Kullanıcının şirketleri. Yönetici için satır gerekmez (hepsini görür); öteki roller yalnız buradaki şirketlerde çalışır.
CREATE TABLE kullanici_sirket (
    kullanici_id bigint NOT NULL REFERENCES kullanici (id),
    sirket_id    bigint NOT NULL REFERENCES sirket (id),
    PRIMARY KEY (kullanici_id, sirket_id)
);

ALTER TABLE gun_dosyasi          ADD COLUMN sirket_id bigint REFERENCES sirket (id);
ALTER TABLE gun_ok               ADD COLUMN sirket_id bigint REFERENCES sirket (id);
ALTER TABLE gun_secimi           ADD COLUMN sirket_id bigint REFERENCES sirket (id);
ALTER TABLE mutabakat_calismasi  ADD COLUMN sirket_id bigint REFERENCES sirket (id);

-- Var olan gün kayıtları: tek şirket varsa hepsi onundur. Birden çok şirket varken şirketsiz gün kaydı duruyorsa göç
-- durur: kaydı hangi şirkete yazacağı TAHMİN EDİLMEZ (sessizce yanlış şirkete yazılmış onay olmaz). Çözüm: kurulumu
-- yapan kişi kayıtları elle şirkete bağlar ya da o günleri siler, sonra göçü yeniden çalıştırır.
DO $$
DECLARE
    sirket_sayisi integer;
    tek_sirket    bigint;
    sirketsiz     integer;
BEGIN
    SELECT count(*) INTO sirket_sayisi FROM sirket;
    SELECT (SELECT count(*) FROM gun_dosyasi WHERE sirket_id IS NULL) + (SELECT count(*) FROM gun_ok WHERE sirket_id IS NULL)
         + (SELECT count(*) FROM gun_secimi WHERE sirket_id IS NULL) + (SELECT count(*) FROM mutabakat_calismasi WHERE sirket_id IS NULL)
      INTO sirketsiz;
    IF sirketsiz > 0 AND sirket_sayisi = 1 THEN
        SELECT id INTO tek_sirket FROM sirket;
        UPDATE gun_dosyasi         SET sirket_id = tek_sirket WHERE sirket_id IS NULL;
        UPDATE gun_ok              SET sirket_id = tek_sirket WHERE sirket_id IS NULL;
        UPDATE gun_secimi          SET sirket_id = tek_sirket WHERE sirket_id IS NULL;
        UPDATE mutabakat_calismasi SET sirket_id = tek_sirket WHERE sirket_id IS NULL;
    ELSIF sirketsiz > 0 THEN
        RAISE EXCEPTION 'göç 0014: % şirketsiz gün kaydı var ve şirket sayısı % (tek değil); kayıtlar elle şirkete bağlanmalı ya da silinmeli',
            sirketsiz, sirket_sayisi;
    END IF;
END $$;

ALTER TABLE gun_dosyasi          ALTER COLUMN sirket_id SET NOT NULL;
ALTER TABLE gun_ok               ALTER COLUMN sirket_id SET NOT NULL;
ALTER TABLE gun_secimi           ALTER COLUMN sirket_id SET NOT NULL;
ALTER TABLE mutabakat_calismasi  ALTER COLUMN sirket_id SET NOT NULL;

-- Anahtarlar şirketi de içerir
ALTER TABLE gun_dosyasi DROP CONSTRAINT gun_dosyasi_pkey;
ALTER TABLE gun_dosyasi ADD PRIMARY KEY (sirket_id, tarih, dosya_id);

DROP INDEX gun_ok_gecerli;
CREATE UNIQUE INDEX gun_ok_gecerli ON gun_ok (sirket_id, tarih, ekip) WHERE durum = 'gecerli';

ALTER TABLE gun_secimi DROP CONSTRAINT gun_secimi_pkey;
ALTER TABLE gun_secimi ADD PRIMARY KEY (sirket_id, tarih, iban);

DROP INDEX mutabakat_calismasi_gunun_gecerlisi;
CREATE UNIQUE INDEX mutabakat_calismasi_gunun_gecerlisi ON mutabakat_calismasi (sirket_id, tarih) WHERE durum = 'gecerli';
CREATE INDEX mutabakat_calismasi_sirket_tarih ON mutabakat_calismasi (sirket_id, tarih);
