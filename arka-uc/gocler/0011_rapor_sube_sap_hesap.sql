-- 0011 · T-Base dışa aktarımının şube adı ve SAP hesap numarası rapor satırında saklanır (T-30, gerçek biçim).
-- Gerçek dışa aktarımda her satırda "Branch" ve "SAP Account No" var; kaynak zinciri ("bu sayı nereden geldi") ve
-- ileride SAP tarafıyla eşleme için tutulur. Eski satırlarda boş metindir.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

ALTER TABLE tbase_rapor_satiri
    ADD COLUMN sube_metni   text NOT NULL DEFAULT '',
    ADD COLUMN sap_hesap_no text NOT NULL DEFAULT '';
