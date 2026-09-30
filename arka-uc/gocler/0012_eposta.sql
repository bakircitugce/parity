-- 0012 · E-posta kaydı (T-31): yüklenen Outlook e-postasının (dosya.tur = 'eposta') konusu, göndereni, zamanı, mesaj kimliği
-- ve gövde metni. Ekleri ve okunabilir gövdesi dosya tablosunda ayrı kayıttır (kaynak 'posta', ust_dosya_id = bu e-posta).
-- Kaynak zinciri ("bu ekstre hangi e-postadan geldi", T-49) ve sabah toplama paneli (T-33) buradan okur.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE eposta (
    dosya_id       bigint      PRIMARY KEY REFERENCES dosya (id),
    konu           text        NOT NULL DEFAULT '',
    gonderen_adi   text        NOT NULL DEFAULT '',
    gonderen_adres text        NOT NULL DEFAULT '',
    gonderim       timestamptz,                       -- mesajda yoksa NULL
    mesaj_kimligi  text        NOT NULL DEFAULT '',
    govde_metni    text        NOT NULL DEFAULT '',
    ek_sayisi      integer     NOT NULL DEFAULT 0 CHECK (ek_sayisi >= 0),
    kod_sayfasi    integer     NOT NULL DEFAULT 1254
);
CREATE INDEX eposta_gonderim ON eposta (gonderim);
