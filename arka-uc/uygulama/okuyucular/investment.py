"""
Investment dökümü tanıma (T-98, T-42a) — T-Base'in vadeli mevduat dökümü ("… INVESTMENT.xls") tür tespitinde "investment" olur.
Okuması ve karşılaştırması işlem mutabakatındadır (ayar ISLEM_MUTABAKATI; mutabakat/hazirlik.py → okuyucular/tbase_yatirim.py).

- Tanıma TEK KAYNAKTAN: okuyucunun kendi imzası (tbase_yatirim.gibi_mi) — ilk sayfanın bir başlık satırında vadeliye özgü kolonların
  HEPSİ ve o satır Tuğçe'nin kontrol sütunlu (KONTROL / Check) çalışma sayfası değil. Tanıma ile okuma aynı kolon adlarını ve aynı
  yazım esnekliğini kullanır: okuyucunun okuyabildiği liste "tanınmadı" olmaz, tanınan ama okunamayan liste de sessiz kalmaz.
  🔴 T-98'de bu dosya imzanın bir kopyasını tutuyordu (kendi küçük harf listesi); iki tanıma kuralı zamanla ayrışırdı (GPT S9 dersi).
- Dosya adına bakılmaz. Yalnız hiçbir okuyucunun tanımadığı tablo dosyasına sorulur (dosya_turu.tur_bul): bir rapor ya da ekstre
  okuyucusunun okuduğu belge asla "investment" olmaz.
🔴 Gerçek veri denetimi (30.09.2026): 03–07.08'in beş INVESTMENT.xls'i "belge türü tanınmadı" uyarısı veriyordu; Tuğçe klasörü
  olduğu gibi yükleyince her gün okunamayan dosya görünecekti.
"""

from __future__ import annotations

from .tablo import OkumaHatasi, satirlari_oku
from .tbase_yatirim import gibi_mi


def investment_mi(icerik: bytes, bicim: str) -> bool:
    """Tablo dosyası (xls, xlsx, csv) T-Base Investment dökümü mü? Açılamayan dosya: hayır (olağan yol "okunamadı" der)."""
    if bicim not in ("xls", "xlsx", "csv"):
        return False
    try:
        return gibi_mi(satirlari_oku(icerik, bicim))
    except OkumaHatasi:
        return False
