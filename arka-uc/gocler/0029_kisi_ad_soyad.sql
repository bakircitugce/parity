-- Kişinin o anki ad soyadı (T-89; ürün sahibi 30.09: "evet düzelt" — gerçek verili raporda kişi kullanıcı adıyla görünüyordu). Çalıştırma,
-- onay ve hazine ve muhasebe teyidi (gun_ok) yazılırken kişinin O ANKİ ad soyadı kaydın yanına yazılır (işlem beyanının ad_soyad'ı gibi,
-- islem_beyani); günün raporu ve kanıt paketi kişiyi bu kayıttan yazar. Ad soyad sonradan profilden değişse de aynı çalıştırmanın raporu
-- ve paketi bayt bayt aynı kalır (T-57: canlı ad soyad kapanmış günün kanıtını değiştiriyordu, rapor bu yüzden kullanıcı adına dönmüştü).
-- Boş (''): bu göçten önceki kayıt ya da o anda ad soyadı olmayan kişi — rapor bugünkü gibi kullanıcı adını yazar (eski kanıt değişmez).
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Göç yalnız ekler, veri taşımaz.

ALTER TABLE mutabakat_calismasi ADD COLUMN baslatan_ad_soyad text NOT NULL DEFAULT '' CHECK (length(baslatan_ad_soyad) <= 200);
ALTER TABLE onay ADD COLUMN onaylayan_ad_soyad text NOT NULL DEFAULT '' CHECK (length(onaylayan_ad_soyad) <= 200);
ALTER TABLE gun_ok ADD COLUMN kaydeden_ad_soyad text NOT NULL DEFAULT '' CHECK (length(kaydeden_ad_soyad) <= 200);
