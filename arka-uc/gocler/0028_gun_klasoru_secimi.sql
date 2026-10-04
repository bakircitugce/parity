-- 0028 · Günün klasörünün yeri (T-135 eki; ürün sahibi onayı 04.10.2026). Sabah tek tuş günün banka e-postalarını <kök>/ggaayyyy/EKSTRELER'e
-- kaydeder. Kök bugüne kadar yalnız ortam ayarıydı (GUN_KLASORU_KOKU; masaüstü paketi kendi veri kökünün altını verir); kullanıcının
-- kendi betiği Masaüstü'ndeki bir klasörü kullanıyor ve yeri kendisi seçmek istiyor. Sabah tek tuş ilk kez kullanılacağında ekran sorar,
-- seçilen yer burada KALICI durur, bir daha sorulmaz; değiştirmek isteğe bağlıdır (uygulama/sabah/kok.py, PUT /api/sabah/klasor).
-- NULL = henüz seçilmedi: etkin kök ortam ayarıdır (geriye uyum — kutu, testler ve seçim yapılmamış kurulum bugünkü gibi çalışır).
-- Seçim kurumundur (ayarlar tek satır): sunucunun çalıştığı bilgisayardaki yol. Sonucu etkilemez: çalıştırmanın ayar özetine girmez,
-- değişince günler yeniden hesaplanmaz, GET /api/ayarlar gövdesine girmez.
-- Dizin: ekran sabahın o gün başarıyla çalışıp çalışmadığını denetim kaydından okur (eylem 'sabah_baslatildi', nesne günün etiketi;
-- uygulama/sabah/durum_api.py). Denetim kaydı yalnız eklenir ve büyür: nesneye göre arama tabloyu baştan sona okumasın.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Göç yalnız ekler, veri taşımaz.

ALTER TABLE ayarlar
    ADD COLUMN gun_klasoru_koku text CHECK (gun_klasoru_koku IS NULL OR length(gun_klasoru_koku) BETWEEN 1 AND 500);

CREATE INDEX denetim_kaydi_nesne_eylem ON denetim_kaydi (nesne, eylem, id);
