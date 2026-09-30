-- 0020 · Dosya türlerine 'investment' ve 'calisma_dosyasi' eklendi (T-98). Tuğçe günün klasörünü olduğu gibi yükler; klasörde
-- girdilerin yanında iki belge daha durur. T-Base'in vadeli mevduat dökümü (INVESTMENT.xls) 'investment' olarak saklanır ve güne
-- girer (Investment bölümü, T-42a, okuyacak). Tuğçe'nin kendi çalışma kitabı girdi değildir: doğrudan yüklenince hiç saklanmaz
-- (422); yalnız bir e-postanın eki olarak gelirse e-postanın parçası olarak (kanıt) 'calisma_dosyasi' türüyle saklanır, güne girmez.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Kısıt yalnız genişletilir.

ALTER TABLE dosya DROP CONSTRAINT dosya_tur_check;
ALTER TABLE dosya ADD CONSTRAINT dosya_tur_check
    CHECK (tur IN ('tbase_raporu', 'ekstre', 'eposta', 'investment', 'calisma_dosyasi', 'bilinmiyor'));
