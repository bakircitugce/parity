-- 0025 · Ayrıntılı (geniş) Excel'i yalnız yönetici indirebilsin (T-116 2. adım; müdür: "çok şeffaf, denetçi uğraştırır").
-- Ayarlara bayrak: açıkken günün mutabakat raporu (GET /api/gunler/{tarih}/rapor.xlsx — Özet / Sonuçlar / Dosyalar / Daily
-- Transactions) yönetici olmayan kullanıcıya 403 verir ve ekranda kart görünmez; kapalıyken bugünkü gibi herkes indirir.
-- Standart Excel (standart.xlsx) ve kanıt paketi (kanit.zip) bu ayardan etkilenmez. Bayrak karşılaştırmanın sonucunu
-- etkilemez: değişince kapanmamış günler yeniden hesaplanmaz, çalıştırmanın ayar özetine yazılmaz, onaylar düşmez.
-- Yeni özellik kapalı başlar (AGENTS kural 8).
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler.

ALTER TABLE ayarlar
    ADD COLUMN genis_excel_yalniz_yonetici boolean NOT NULL DEFAULT false;
