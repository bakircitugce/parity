"""
Sonuç gövdesine rakamın yeri alanları (T-132) — GET …/sonuc ve POST …/calistir (mutabakat/api.py) gövdesine, ayar açıkken.

Her sonuç satırına "kaynakYeri": {"kapanis": bool — banka kapanışı belgede gösterilebilir mi (ekstresi var, bakiye belgeden), "acilis":
ekstrenin açılışı düz metin ("1000.00") ya da null — ekran ayrıntıda "Banka açılışı"nı bununla yazar}. Farkın izindeki (T-126) her
harekete "hareket": ekstre_hareket kaydının numarası ya da null — aynı tarih, tutar, açıklama ve referansla birden çok hareket varsa
null (hangisinin gösterildiği ayırt edilemez; yanlış satır açılmasın).
Ayar KAPALIYKEN hiçbir alan eklenmez: gövde bugünküyle birebir aynıdır (AGENTS kural 8). Rapor ve kanıt paketi bu gövdeyi değil
sorgular.sonuc_satirlari'nı kullanır: belgeler değişmez.
"""

from __future__ import annotations

import psycopg
from fastapi import Request

from .sorgu import hareket_kimlikleri, satir_yerleri


def acik_mi(istek: Request) -> bool:
    """Ayar KAYNAK_GOSTERIMI (varsayılan kapalı)."""
    return bool(getattr(istek.app.state.ayarlar, "kaynak_gosterimi", False))


def sonuca_ekle(bag: psycopg.Connection, calisma: int, govde: dict[str, object], istek: Request) -> dict[str, object]:
    """Ayar açıksa sonuç satırlarına rakamın yeri alanlarını ekler (yerinde); gövdeyi döner."""
    if not acik_mi(istek):
        return govde
    yerler = satir_yerleri(bag, calisma)
    for satir in govde.get("sonuclar", []):  # type: ignore[union-attr]
        yer = yerler.get(satir["hesap"]["iban"])
        satir["kaynakYeri"] = {"kapanis": bool(yer and yer.kapanis), "acilis": yer.acilis if yer else None}
        iz = satir.get("farkinIzi")
        if not iz:
            continue
        kimlikler = hareket_kimlikleri(bag, yer.ekstre_id) if yer and yer.ekstre_id else {}
        for grup in iz["hareketler"]:
            for h in grup:
                adaylar = kimlikler.get((h["tarih"], h["tutar"], h["aciklama"], h["referans"]), [])
                h["hareket"] = adaylar[0] if len(adaylar) == 1 else None
    return govde
