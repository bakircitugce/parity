-- 0016 · Resmî tatil listesi (T-38): mutabakat yalnız iş günlerinde yapılır; hafta sonu takvimden, tatil bu tablodan bilinir.
-- Yönetici listeyi ekrandan/adresten değiştirir (PUT /api/tatiller). Arife (yarım gün) iş günü sayılır, listeye girmez.
-- Tohum: Türkiye 2026 resmî tatilleri (sabit günler + Ramazan ve Kurban Bayramı) ve 2027'nin sabit günleri; hafta sonuna
-- düşen bayram günleri yazılmaz (zaten iş günü değil; PUT /api/tatiller de hafta sonunu kabul etmez). 2027'nin dinî
-- bayramları ilan edilince yönetici ekler; eksik tatil sessiz hata değildir (o güne gün açılabilir), fazla tatil ise görünür.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

CREATE TABLE tatil (
    tarih date PRIMARY KEY,
    ad    text NOT NULL DEFAULT '' CHECK (length(ad) <= 120)
);

INSERT INTO tatil (tarih, ad) VALUES
    ('2026-01-01', 'Yılbaşı'),
    ('2026-03-20', 'Ramazan Bayramı 1. gün'),
    ('2026-04-23', 'Ulusal Egemenlik ve Çocuk Bayramı'),
    ('2026-05-01', 'Emek ve Dayanışma Günü'),
    ('2026-05-19', 'Atatürk''ü Anma, Gençlik ve Spor Bayramı'),
    ('2026-05-27', 'Kurban Bayramı 1. gün'),
    ('2026-05-28', 'Kurban Bayramı 2. gün'),
    ('2026-05-29', 'Kurban Bayramı 3. gün'),
    ('2026-07-15', 'Demokrasi ve Millî Birlik Günü'),
    ('2026-10-29', 'Cumhuriyet Bayramı'),
    ('2027-01-01', 'Yılbaşı'),
    ('2027-04-23', 'Ulusal Egemenlik ve Çocuk Bayramı'),
    ('2027-05-19', 'Atatürk''ü Anma, Gençlik ve Spor Bayramı'),
    ('2027-07-15', 'Demokrasi ve Millî Birlik Günü'),
    ('2027-08-30', 'Zafer Bayramı'),
    ('2027-10-29', 'Cumhuriyet Bayramı');
