-- 0021 · İşlem mutabakatı (T-42a): T-Base'in vadeli mevduat listesi (INVESTMENT.xls) bankanın vade günü girişiyle satır satır; kredi
-- ve döviz için bu sürümde yalnız "bugün işlem yok" beyanı. Ayar ISLEM_MUTABAKATI (varsayılan kapalı) açıkken yazılır; kapalıyken boş.
-- Üç tablo da YALNIZ EKLENİR (uygulama/yetkiler.py): sonuç değişecekse yeni çalıştırma yapılır, beyan geri alınacaksa geri alma
-- satırı eklenir (geçerli olan son satır). Sonuç çalıştırmaya bağlıdır: gün değişince eski sonuç eski çalıştırmayla geçersiz kalır,
-- onay gördüğü çalıştırmaya bağlı kalır, aynı çalıştırma aynı kanıtı verir.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Göç yalnız ekler, veri taşımaz.

-- Çalıştırmanın gördüğü liste (liste düzeyi sonuç). Satırı OLMAYAN çalıştırma işlem mutabakatı kapalıyken yapılmıştır: ekran ve rapor
-- onun için işlem bölümü göstermez ("yüklenmedi" demez — liste yüklenmiş olabilir, yalnız bakılmamıştır).
CREATE TABLE islem_listesi (
    id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calisma_id  bigint      NOT NULL REFERENCES mutabakat_calismasi (id),
    liste       text        NOT NULL CHECK (liste IN ('vadeli')),
    durum       text        NOT NULL CHECK (durum IN ('yuklenmedi', 'bos', 'satirlar', 'birden_cok_liste', 'okunamadi')),
    dosya_id    bigint      REFERENCES dosya (id),           -- okunan (ya da okunamayan) TEK liste
    dosyalar    jsonb       NOT NULL DEFAULT '[]'::jsonb,    -- günün bu türdeki bütün dosyaları (numara), güne eklenme sırasıyla
    hata        jsonb,                                       -- okunamadı: {"kod", "neden"} (okuyucunun Türkçe cümlesi)
    hatalar     jsonb       NOT NULL DEFAULT '[]'::jsonb,    -- okuyucunun satır hataları: [{"satir_no", "kod", "neden"}]
    olusturuldu timestamptz NOT NULL DEFAULT now(),
    UNIQUE (calisma_id, liste),
    CHECK ((dosya_id IS NOT NULL) = (durum IN ('bos', 'satirlar', 'okunamadi'))),
    CHECK ((hata IS NOT NULL) = (durum = 'okunamadi'))
);

-- Vadeli satırın sonucu: T-Base satırı (okunmuş değerleriyle) + bankada bulunan giriş. `alanlar`: satırın T-Base yazıları dosyadaki
-- gibi ([başlık, yazı] çiftleri) — kanıt ve gösterim; karar okunmuş değerlerden verilmiştir.
CREATE TABLE islem_mutabakati (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calisma_id   bigint      NOT NULL REFERENCES mutabakat_calismasi (id),
    liste        text        NOT NULL CHECK (liste IN ('vadeli')),
    dosya_id     bigint      NOT NULL REFERENCES dosya (id),
    satir_no     integer     NOT NULL CHECK (satir_no >= 1),
    hesap_id     bigint      REFERENCES hesap (id),          -- listede olmayan hesapta NULL
    hesap_adi    text,                                       -- hesabın çalıştırma anındaki adı (0010 gibi: liste sonradan değişse de kanıt aynı)
    iban         iban_metni  NOT NULL,
    para_birimi  para_birimi NOT NULL,
    banka_metni  text        NOT NULL DEFAULT '',            -- T-Base'in Bank, Type, Active yazıları (gösterim)
    tur_metni    text        NOT NULL DEFAULT '',
    aktif_metni  text        NOT NULL DEFAULT '',
    islem_tarihi date        NOT NULL,
    valor_tarihi date        NOT NULL,
    vade_tarihi  date        NOT NULL,
    anapara      tutar       NOT NULL,
    faiz_orani   numeric     NOT NULL CHECK (scale(faiz_orani) = 2),  -- yüzde ("40.00"); tutar gibi yuvarlanmaz, fazla hane reddedilir
    faiz         tutar       NOT NULL,
    stopaj       tutar       NOT NULL,
    diger_vergi  tutar       NOT NULL,
    fon          tutar       NOT NULL,
    net_kazanc   tutar       NOT NULL,
    beklenen     tutar       NOT NULL,                       -- bankadan beklenen giriş: T-Base Return Amount
    sonuc        text        NOT NULL CHECK (sonuc IN ('ok', 'fark', 'tbase_tutmuyor', 'hareket_yok', 'birden_cok_hareket', 'ekstre_yok',
                                                       'ekstre_guvenilmez', 'listede_olmayan_hesap', 'incelenmeli')),
    banka        tutar,                                      -- bulunan girişin tutarı; bulunmadıysa NULL (sıfır değil)
    fark         tutar,                                      -- banka − beklenen
    ekstre_id    bigint      REFERENCES ekstre (id),         -- bakılan ekstre (günlük karşılaştırmanın o hesap için seçtiği)
    hareket_sira integer     CHECK (hareket_sira >= 1),      -- bulunan girişin ekstredeki sırası (ekstre_hareket.sira)
    okuma_notu   boolean     NOT NULL DEFAULT false,         -- girişin tutarı görüntü okumada bakiye sütunundan düzeltildi (T-53)
    sebep        text        NOT NULL DEFAULT '',            -- Türkçe cümle (kayıt budur); başka dil `ayrinti`den kurulur
    alanlar      jsonb       NOT NULL DEFAULT '[]'::jsonb,
    ayrinti      jsonb       NOT NULL DEFAULT '{}'::jsonb,   -- {"kod", "degerler"} (uygulama/aciklama_yatirim.py)
    olusturuldu  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (calisma_id, liste, dosya_id, satir_no),
    CHECK ((banka IS NULL) = (fark IS NULL)),
    CHECK (hareket_sira IS NULL OR ekstre_id IS NOT NULL)
);
CREATE INDEX islem_mutabakati_calisma ON islem_mutabakati (calisma_id);

-- Kredi ve döviz: liste bu sürümde okunmaz; hazırlayan "bugün işlem yok" beyan eder. Beyan GÜNÜNDÜR (şirket + tarih), çalıştırmanın
-- değil: gün yeniden çalıştırılsa da kalır. Beyan edenin adı beyan anında saklanır (profilde ad değişse de kanıt aynı kalır).
CREATE TABLE islem_beyani (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sirket_id    bigint      NOT NULL REFERENCES sirket (id),
    tarih        date        NOT NULL,
    liste        text        NOT NULL CHECK (liste IN ('kredi', 'doviz')),
    beyan        text        NOT NULL CHECK (beyan IN ('islem_yok', 'geri_alindi')),
    kullanici_id bigint      NOT NULL REFERENCES kullanici (id),
    ad_soyad     text        NOT NULL DEFAULT '' CHECK (length(ad_soyad) <= 200),
    olusturuldu  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX islem_beyani_gun ON islem_beyani (sirket_id, tarih, liste, id);
