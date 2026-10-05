-- 0031 · Ay sonu raporunu yalnız yönetici indirebilsin (T-155; ürün sahibi 04.10 gece: "herkes indirsin, ama açıp kapatması
-- yönetici hesabından yapılsın"). Ayarlara bayrak: açıkken ayın Excel raporu (GET /api/aylar/{ay}/rapor) yönetici olmayan
-- kullanıcıya 403 verir ve Aylık sayfasında indirme düğmesi görünmez; kapalıyken bugünkü gibi herkes indirir (varsayılan).
-- Bayrak karşılaştırmanın sonucunu etkilemez: değişince kapanmamış günler yeniden hesaplanmaz, onaylar düşmez (0025 ile aynı).
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler.

ALTER TABLE ayarlar
    ADD COLUMN ay_raporu_yalniz_yonetici boolean NOT NULL DEFAULT false;
