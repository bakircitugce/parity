-- 0002 · Kullanıcı, oturum ve denetim kaydı.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır (uygulama/goc.py denetler).

-- Kullanıcılar: şifrenin kendisi değil yalnız bcrypt özeti tutulur.
CREATE TABLE kullanici (
    id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kullanici_adi text        NOT NULL CHECK (length(kullanici_adi) BETWEEN 1 AND 120),
    ad_soyad      text        NOT NULL DEFAULT '',
    rol           text        NOT NULL CHECK (rol IN ('hazirlayan', 'kontrol', 'onaylayan', 'yonetici')),
    sifre_ozeti   text        NOT NULL,
    etkin         boolean     NOT NULL DEFAULT true,
    hatali_giris  integer     NOT NULL DEFAULT 0,
    kilitli_bitis timestamptz,
    olusturuldu   timestamptz NOT NULL DEFAULT now(),
    sifre_degisti timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX kullanici_adi_tekil ON kullanici (lower(kullanici_adi));

-- Oturumlar: tarayıcıdaki belirtecin yalnız SHA-256 özeti tutulur (veritabanı sızsa bile oturum çalınamaz).
CREATE TABLE oturum (
    belirtec_ozeti text        PRIMARY KEY,
    kullanici_id   bigint      NOT NULL REFERENCES kullanici (id) ON DELETE CASCADE,
    olusturuldu    timestamptz NOT NULL DEFAULT now(),
    bitis          timestamptz NOT NULL,
    istemci        text        NOT NULL DEFAULT ''
);
CREATE INDEX oturum_kullanici ON oturum (kullanici_id);

-- Denetim kaydı: kim, ne zaman, ne yaptı. Yalnız eklenir.
CREATE TABLE denetim_kaydi (
    id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    zaman         timestamptz NOT NULL DEFAULT now(),
    kullanici_id  bigint      REFERENCES kullanici (id),
    kullanici_adi text        NOT NULL DEFAULT '',
    eylem         text        NOT NULL,
    nesne         text        NOT NULL DEFAULT '',
    ayrinti       jsonb       NOT NULL DEFAULT '{}'::jsonb,
    adres         text        NOT NULL DEFAULT ''
);
CREATE INDEX denetim_kaydi_zaman ON denetim_kaydi (zaman);

-- Denetim kaydı değiştirilemez, silinemez, boşaltılamaz (denetimde "kayıt sonradan düzeltildi mi?" sorusu çıkmasın).
CREATE FUNCTION denetim_kaydi_degismez() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'denetim kaydı değiştirilemez ve silinemez';
END
$$;
CREATE TRIGGER denetim_kaydi_satir_koruma BEFORE UPDATE OR DELETE ON denetim_kaydi
    FOR EACH ROW EXECUTE FUNCTION denetim_kaydi_degismez();
CREATE TRIGGER denetim_kaydi_bosaltma_koruma BEFORE TRUNCATE ON denetim_kaydi
    FOR EACH STATEMENT EXECUTE FUNCTION denetim_kaydi_degismez();
