-- 0034 · Talimat eşleşmesinde 'paylasilan' durumu (01.11 üç gözlü inceleme bulgusu: aynı gün aynı döviz aynı tutarda iki satır + tek talimat
-- iki satırda da 'eslesti' diyordu — sessiz yanlış OK). Kural: bir talimat birden çok satırın TEK adayıysa o satırlar 'paylasilan' olur
-- (dosya yazılır, insana düşer; uyarı talimat_paylasilan). Göç yalnız CHECK'i genişletir; uygulanmış göç dosyası DEĞİŞTİRİLMEZ.

ALTER TABLE talimat_eslesme DROP CONSTRAINT talimat_eslesme_durum_check;
ALTER TABLE talimat_eslesme ADD CONSTRAINT talimat_eslesme_durum_check
    CHECK (durum IN ('eslesti', 'tutmuyor', 'talimat_yok', 'birden_cok', 'paylasilan', 'satirsiz', 'okunamadi'));
