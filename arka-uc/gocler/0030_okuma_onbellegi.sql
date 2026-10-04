-- Okuma önbelleği (T-58): belgenin içerikten SAF okunuşu (biçim, tür, ekstre okuyucusunun sonucu) içerik özeti başına bir kayıt.
-- Görüntüden okunan PDF'ler bir kez okunur; sayfa açılışı, karşılaştırma ve yeniden hesaplama kaydı kullanır (uygulama/okuma_onbellegi/).
-- `damga` okumayı etkileyen her şeyin özeti (okuyucu kodu ve sürümleri, görüntüden okuma aracı ve dil dosyaları, kitaplıklar, elle
-- artırılan önbellek sürümü): tutmayan kayıt kullanılmaz, belge yeniden okunur ve kayıt üstüne yazılır (belge başına tek satır).
-- Güne, şirkete ve hesap listesine bağlı adımlar burada YOKTUR (her okumada yeniden yapılır). Şirket kolonu yoktur: dosya tablosu gibi
-- içerikle anahtarlanır; okumaya erişim günün (şirketin) yetkisinden geçer, tablonun kendi ucu yoktur.
-- İş verisi değildir: silinmesi bir şey kaybettirmez (belgeler yeniden okunur); denetim kaydına yazılmaz. Uygulama hesabı okur, ekler,
-- üstüne yazar (yetkiler.py'nin genel kuralı).
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Göç yalnız ekler, veri taşımaz.

CREATE TABLE okuma_onbellegi (
    ozet    text        PRIMARY KEY CHECK (ozet ~ '^[0-9a-f]{64}$'),   -- içeriğin SHA-256 özeti (dosya.ozet ile aynı hesap)
    damga   text        NOT NULL CHECK (damga ~ '^[0-9a-f]{64}$'),     -- sürüm damgası (okuma_onbellegi/damga.py)
    sonuc   text        NOT NULL CHECK (length(sonuc) > 0),            -- saf okuma, JSON (tutarlar metin olarak: float yok)
    yazildi timestamptz NOT NULL DEFAULT now()
);
