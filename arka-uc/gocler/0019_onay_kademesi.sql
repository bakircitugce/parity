-- 0019 · Tek kademe onay (T-62; Mehmet 29.09, video: "v1'de Tuğçe tek başına hazırlayıp kontrol edip onaylasın").
-- Ayarlara onay kademesi: 'uc' (hazırlayan → kontrol eden → onaylayan; bugünkü akış) ya da 'tek' (hazırlayanın onayı günü
-- kapatır; kontrol eden ve onaylayan adımı yok). Kip her çalıştırmanın ayar özetine (mutabakat_calismasi.ayarlar) yazılır:
-- çalıştırma kendi kipine göre kapanır; ayar sonradan değişse de kapanmış günler ve eski çalıştırmalar değişmez. Kip değişince
-- kapanmamış günler öteki ayarlar gibi yeniden hesaplanır (onayları düşer). Özeti kipsiz eski çalıştırma üç kademe sayılır.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

ALTER TABLE ayarlar
    ADD COLUMN onay_kademesi text NOT NULL DEFAULT 'uc' CHECK (onay_kademesi IN ('tek', 'uc'));
