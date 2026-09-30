-- 0004 · Veri modeli: şirket, banka, beklenen hesap listesi, dosya, T-Base rapor satırı, ekstre ve hareketleri,
--        mutabakat çalıştırması ve sonuçları, fark incelemesi, sonucu etkileyen ayarlar.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır (uygulama/goc.py denetler).

-- ── Ortak türler ───────────────────────────────────────────────────────────────────────────────────────────
-- Tutar: kuruşu kuruşuna. Sınırsız NUMERIC + tam iki ondalık zorunlu: NUMERIC(18,2) gibi sınırlı tür fazla haneyi
-- SESSİZCE YUVARLARDI (1.005 → 1.01); burada yuvarlanmaz, reddedilir. Yazan taraf değeri önce para.py ile iki ondalığa
-- getirir. NULL = değer yok (BAKİYE BOŞ); sıfır değildir. En çok 16 tam hane.
CREATE DOMAIN tutar AS numeric
    CHECK (VALUE IS NULL OR (scale(VALUE) = 2 AND abs(VALUE) < 1e16));
-- IBAN: büyük harf, boşluksuz (okuyucu boşlukları atıp büyütür; sağlama hanesi uygulamada denetlenir)
CREATE DOMAIN iban_metni AS text CHECK (VALUE ~ '^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$');
-- Para birimi: ISO 4217 üç büyük harf (TRY, USD, EUR)
CREATE DOMAIN para_birimi AS text CHECK (VALUE ~ '^[A-Z]{3}$');
CREATE DOMAIN kisa_kod AS text CHECK (VALUE ~ '^[A-Z0-9_-]{1,30}$');

-- ── Ana liste ──────────────────────────────────────────────────────────────────────────────────────────────
CREATE TABLE sirket (
    id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kod         kisa_kod    NOT NULL UNIQUE,
    ad          text        NOT NULL CHECK (length(ad) BETWEEN 1 AND 200),
    etkin       boolean     NOT NULL DEFAULT true,
    olusturuldu timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE banka (
    id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kod         kisa_kod    NOT NULL UNIQUE,
    ad          text        NOT NULL CHECK (length(ad) BETWEEN 1 AND 200),
    etkin       boolean     NOT NULL DEFAULT true,
    olusturuldu timestamptz NOT NULL DEFAULT now()
);

-- Beklenen hesap listesi: günün kapsamı gelen dosyalardan değil BURADAN çıkar (dosyası gelmeyen hesap görünür kalır).
CREATE TABLE hesap (
    id                bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sirket_id         bigint      NOT NULL REFERENCES sirket (id),
    banka_id          bigint      NOT NULL REFERENCES banka (id),
    iban              iban_metni  NOT NULL UNIQUE,
    para_birimi       para_birimi NOT NULL,
    okuyucu           text        NOT NULL DEFAULT '',  -- bu hesabın ekstresini okuyan okuyucu (banka + biçim)
    posta_gondericisi text        NOT NULL DEFAULT '',  -- ekstreyi gönderen adres (toplayıcı için, sonraki halka)
    aciklama          text        NOT NULL DEFAULT '',
    etkin             boolean     NOT NULL DEFAULT true,
    olusturuldu       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX hesap_sirket ON hesap (sirket_id);

-- ── Dosyalar ───────────────────────────────────────────────────────────────────────────────────────────────
-- Yüklenen / toplanan her dosya, içeriğiyle birlikte (kanıt). Aynı içerik bir kez saklanır (özet tekil).
-- Uygulama hesabı dosyayı yalnız ekler ve okur; değiştiremez, silemez (uygulama/yetkiler.py).
CREATE TABLE dosya (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ozet         text        NOT NULL UNIQUE CHECK (ozet ~ '^[0-9a-f]{64}$'),  -- içeriğin SHA-256 özeti
    ad           text        NOT NULL CHECK (length(ad) BETWEEN 1 AND 255),
    tur          text        NOT NULL CHECK (tur IN ('tbase_raporu', 'ekstre', 'eposta', 'bilinmiyor')),
    bicim        text        NOT NULL CHECK (bicim IN ('xlsx', 'xls', 'csv', 'mt940', 'msg', 'pdf', 'txt', 'bilinmiyor')),
    boyut        bigint      NOT NULL CHECK (boyut >= 0),
    icerik       bytea       NOT NULL,
    kaynak       text        NOT NULL DEFAULT 'yukleme' CHECK (kaynak IN ('yukleme', 'klasor', 'posta', 'tbase')),
    ust_dosya_id bigint      REFERENCES dosya (id),  -- e-postadan çıkan ekin kendisini taşıyan e-posta
    yukleyen_id  bigint      REFERENCES kullanici (id),
    yuklendi     timestamptz NOT NULL DEFAULT now(),
    CHECK (octet_length(icerik) = boyut)
);

-- ── Okunanlar ──────────────────────────────────────────────────────────────────────────────────────────────
-- T-Base raporunun her satırı, dosyada yazdığı gibi. Bakiye NULL = BAKİYE BOŞ (hücre boş), sıfır değil.
CREATE TABLE tbase_rapor_satiri (
    id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dosya_id      bigint      NOT NULL REFERENCES dosya (id),
    satir_no      integer     NOT NULL CHECK (satir_no >= 1),  -- dosyadaki yeri: her değerin kaynağı gösterilebilsin
    sirket_metni  text        NOT NULL DEFAULT '',
    banka_metni   text        NOT NULL DEFAULT '',
    iban          iban_metni  NOT NULL,
    tarih         date        NOT NULL,
    para_birimi   para_birimi NOT NULL,
    sap_kapanis   tutar,
    tbase_kapanis tutar,
    hesap_id      bigint      REFERENCES hesap (id),  -- eşleşen beklenen hesap; yoksa NULL (listede olmayan hesap)
    UNIQUE (dosya_id, satir_no)
);
CREATE INDEX tbase_rapor_satiri_iban_tarih ON tbase_rapor_satiri (iban, tarih);

-- Ekstre: bir hesabın bir günü, okuyucunun çıkardığı. Bakiye NULL = belgede yok / okunamadı.
CREATE TABLE ekstre (
    id                   bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dosya_id             bigint      NOT NULL REFERENCES dosya (id),
    sira                 integer     NOT NULL DEFAULT 1 CHECK (sira >= 1),  -- bir dosyada birden çok ekstre olabilir
    hesap_id             bigint      REFERENCES hesap (id),
    iban                 iban_metni  NOT NULL,
    tarih                date        NOT NULL,  -- ekstrenin kendi günü (dosyadan okunan)
    para_birimi          para_birimi NOT NULL,
    acilis               tutar,
    kapanis              tutar,
    hareket_sayisi       integer     NOT NULL DEFAULT 0 CHECK (hareket_sayisi >= 0),
    banka_borc_toplami   tutar,  -- bankanın belgeye kendi yazdığı toplamlar (varsa): bağımsız doğrulama kaynağı
    banka_alacak_toplami tutar,
    okuyucu              text        NOT NULL CHECK (length(okuyucu) BETWEEN 1 AND 100),
    dogrulama            text        NOT NULL CHECK (dogrulama IN ('dogrulandi', 'dogrulanamadi', 'okunamadi')),
    dogrulama_notu       text        NOT NULL DEFAULT '',
    kaynak               jsonb       NOT NULL DEFAULT '{}'::jsonb,  -- her değerin belgedeki yeri (sayfa, hücre, satır)
    olusturuldu          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (dosya_id, sira)
);
CREATE INDEX ekstre_iban_tarih ON ekstre (iban, tarih);

-- Ekstre satırları: fark açıklama (sonraki halka) için saklanır; bakiye karşılaştırmasında kullanılmaz.
-- Tutar işaretli: + giriş (alacak), - çıkış (borç).
CREATE TABLE ekstre_hareket (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ekstre_id    bigint NOT NULL REFERENCES ekstre (id) ON DELETE CASCADE,
    sira         integer NOT NULL CHECK (sira >= 1),
    islem_tarihi date,
    valor_tarihi date,
    aciklama     text   NOT NULL DEFAULT '',
    tutar        tutar  NOT NULL,
    bakiye       tutar,
    referans     text   NOT NULL DEFAULT '',
    kaynak       jsonb  NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (ekstre_id, sira)
);

-- ── Mutabakat ──────────────────────────────────────────────────────────────────────────────────────────────
-- Bir günün karşılaştırma çalıştırması. Yeniden çalıştırılınca eskisi "gecersiz" olur (bir günün tek geçerli çalıştırması);
-- sonuç hangi ayarla ve hangi dosyalarla çıktıysa burada durur.
CREATE TABLE mutabakat_calismasi (
    id              bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tarih           date        NOT NULL,
    durum           text        NOT NULL DEFAULT 'gecerli' CHECK (durum IN ('gecerli', 'gecersiz')),
    gecersiz_nedeni text        NOT NULL DEFAULT '',
    ayarlar         jsonb       NOT NULL,                  -- o anki tolerans, tarih bazı, kesim saati
    dosya_ozetleri  jsonb       NOT NULL DEFAULT '[]'::jsonb,
    baslatan_id     bigint      REFERENCES kullanici (id),
    baslatildi      timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX mutabakat_calismasi_gunun_gecerlisi ON mutabakat_calismasi (tarih) WHERE durum = 'gecerli';

-- Hesap × gün sonucu. Yalnız eklenir (uygulama hesabı değiştiremez, silemez): sonuç değişecekse yeni çalıştırma yapılır.
CREATE TABLE mutabakat (
    id               bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calisma_id       bigint      NOT NULL REFERENCES mutabakat_calismasi (id),
    hesap_id         bigint      NOT NULL REFERENCES hesap (id),
    para_birimi      para_birimi NOT NULL,
    sap_kapanis      tutar,
    tbase_kapanis    tutar,
    banka_kapanis    tutar,
    sonuc            text        NOT NULL CHECK (sonuc IN (
                         'ok', 'fark', 'okunamadi', 'dogrulanamadi', 'ekstre_yok', 'raporda_yok',
                         'bakiye_bos', 'yanlis_gun', 'mukerrer_belge', 'para_birimi_farkli')),
    fark_banka_sap   tutar,  -- banka − SAP
    fark_banka_tbase tutar,  -- banka − T-Base
    fark_tbase_sap   tutar,  -- T-Base − SAP
    sebep            text        NOT NULL DEFAULT '',
    tbase_satiri_id  bigint      REFERENCES tbase_rapor_satiri (id),
    ekstre_id        bigint      REFERENCES ekstre (id),
    olusturuldu      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (calisma_id, hesap_id)
);

-- Farkın incelenmesi: sebep türü, açıklama, çözüm, kim kapattı.
CREATE TABLE fark_incelemesi (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mutabakat_id bigint      NOT NULL REFERENCES mutabakat (id),
    sebep_turu   text        NOT NULL CHECK (sebep_turu IN ('zamanlama', 'masraf', 'kur', 'mukerrer', 'eksik_kayit', 'bilinmiyor')),
    aciklama     text        NOT NULL DEFAULT '',
    cozum        text        NOT NULL DEFAULT '',
    durum        text        NOT NULL DEFAULT 'acik' CHECK (durum IN ('acik', 'kapandi')),
    inceleyen_id bigint      REFERENCES kullanici (id),
    olusturuldu  timestamptz NOT NULL DEFAULT now(),
    kapandi      timestamptz,
    CHECK ((durum = 'kapandi') = (kapandi IS NOT NULL))
);
CREATE INDEX fark_incelemesi_mutabakat ON fark_incelemesi (mutabakat_id);

-- ── Sonucu etkileyen ayarlar (tek satır) ───────────────────────────────────────────────────────────────────
-- Tolerans varsayılan sıfır (kuruşu kuruşuna). Tarih bazı ve kesim saati Tuğçe'nin cevabıyla kesinleşir.
-- Değişirse o günün onayları düşer ve yeniden hesaplanır (T-16); her değişiklik denetim kaydına yazılır.
CREATE TABLE ayarlar (
    tek            boolean     PRIMARY KEY DEFAULT true CHECK (tek),
    tolerans       tutar       NOT NULL DEFAULT 0.00 CHECK (tolerans >= 0),
    tarih_bazi     text        NOT NULL DEFAULT 'islem' CHECK (tarih_bazi IN ('islem', 'valor')),
    kesim_saati    time        NOT NULL DEFAULT '23:59',
    guncelleyen_id bigint      REFERENCES kullanici (id),
    guncellendi    timestamptz NOT NULL DEFAULT now()
);
INSERT INTO ayarlar DEFAULT VALUES;
