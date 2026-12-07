"""
Portal olaylarının kaydı (T-220) — iade_portal_olay (göç 0036); YALNIZ EKLENİR.

Bir kalemin (şirket + SAP referansı) portaldaki hâli SON olayından okunur:
  kaydedildi  → kişi taslağı portalda kaydettiğini bildirdi: kalem yeniden DOLDURULMAZ (aynı faturaya iki iade kesilmesin)
  geri_alindi → o bilgi geri alındı: kalem yeniden doldurulabilir (ekranda iz kalmaz; kayıt tabloda durur)
  dolduruldu / durdu → son doldurma denemesi ve sonucu (tamam · kontrol · eksik · durdu)
Forma yazılan değerler SAKLANMAZ. Kaydetme (commit) ve denetim kaydı çağıranın işidir (api.py) — aynı veritabanı işleminde.
"""

from __future__ import annotations

import psycopg

OLAYLAR = ("dolduruldu", "durdu", "kaydedildi", "geri_alindi")


def ekle(bag: psycopg.Connection, sirket_id: int, referans: str, olay: str, sonuc: str, kullanici_id: int) -> None:
    if olay not in OLAYLAR:
        raise ValueError(f"bilinmeyen portal olayı: {olay}")
    bag.execute("INSERT INTO iade_portal_olay (sirket_id, referans, olay, sonuc, kullanici_id) VALUES (%s, %s, %s, %s, %s)",
                (sirket_id, referans, olay, sonuc, kullanici_id))


def son_durumlar(bag: psycopg.Connection, sirket_id: int) -> dict[str, dict[str, object]]:
    """Şirketin kalemlerinin portaldaki hâli: referans → {olay, sonuc, kim, zaman}. Geri alınmış kalem sözlükte yer almaz."""
    satirlar = bag.execute(
        "SELECT DISTINCT ON (o.referans) o.referans, o.olay, o.sonuc, o.zaman, COALESCE(NULLIF(u.ad_soyad, ''), u.kullanici_adi) "
        "FROM iade_portal_olay o JOIN kullanici u ON u.id = o.kullanici_id WHERE o.sirket_id = %s ORDER BY o.referans, o.id DESC",
        (sirket_id,)).fetchall()
    return {referans: {"olay": olay, "sonuc": sonuc, "kim": kim, "zaman": zaman.isoformat()}
            for referans, olay, sonuc, zaman, kim in satirlar if olay != "geri_alindi"}


def kaydedildi_mi(bag: psycopg.Connection, sirket_id: int, referans: str) -> bool:
    return son_durumlar(bag, sirket_id).get(referans, {}).get("olay") == "kaydedildi"
