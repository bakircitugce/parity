-- 0013 · Dosya biçimlerine 'eml' (internet e-postası, RFC 822) eklendi (T-31). Web Outlook (Outlook on the web / PWA)
-- e-postayı .msg değil .eml olarak indirir; iki biçim de aynı yoldan parçalarına ayrılır.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır. Kısıt yalnız genişletilir.

ALTER TABLE dosya DROP CONSTRAINT dosya_bicim_check;
ALTER TABLE dosya ADD CONSTRAINT dosya_bicim_check
    CHECK (bicim IN ('xlsx', 'xls', 'csv', 'mt940', 'msg', 'eml', 'pdf', 'txt', 'bilinmiyor'));
