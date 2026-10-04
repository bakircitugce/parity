-- 0024 · T-Base dökümünün açılış (Begin Amount) tutarları rapor satırında saklanır (T-116 standart Excel: "Daily Transactions"
-- sayfasının TBASE Begin / SAP Begin sütunları T-Base'in dökümünden dolar; kaynak zinciri "bu sayı nereden geldi" burada durur).
-- Gerçek dışa aktarımda her satırda iki "Begin Amount" var (TBASE ve SAP grubu); düz düzende kolon yoksa boş. NULL = boş (sıfır
-- değil; göç 0004 kuralı). Eski satırlarda boştur; açılış karşılaştırmaya girmez.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; göç yalnız ekler.

ALTER TABLE tbase_rapor_satiri
    ADD COLUMN tbase_acilis tutar,
    ADD COLUMN sap_acilis   tutar;
