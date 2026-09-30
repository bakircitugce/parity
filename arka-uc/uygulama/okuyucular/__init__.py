"""
Okuyucular — gelen dosyalardan karşılaştırmaya giren bilgiyi çıkarır. Her okuyucu tek bir belge düzenini bilir.

- `tablo.py`   Excel/CSV'yi satır satır hücrelere çevirir; hücreden tutar ve tarih çıkarır (ortak katman).
- `tbase.py`   T-Base raporu: şirket, banka, IBAN, tarih, para birimi, SAP kapanış, T-Base kapanış.
Kurallar: okunamayan değer tahmin edilmez, açık hata olur; boş hücre sıfır değildir (None = BAKİYE BOŞ); her değerin
belgedeki yeri (satır numarası) saklanır ki "bu sayı nereden geldi?" sorusunun cevabı hazır olsun.
Sahte biçimler tahmindir (docs/kararlar.md); gerçek örnekler gelince okuyucular gerçeğe göre yazılır.
"""
