"""
Tekrar eden farkın sorgusu ve gövdeye eklenmesi (T-133) — GET …/sonuc ve POST …/calistir (api.py) ile günün özeti (ozet_api.py), ayar
TEKRAR_EDEN_FARK açıkken.

FARK satırına "tekrarEdenFark": {gun, yon, ilkTarih, ilkFark, bugunFark, oncesiBilinmiyor, sinirAsildi, metin} eklenir — gun: üst üste FARK
günü (bugün dahil; sinirAsildi ise BAKIS_SINIRI, ekranda "60+"), yon: buyuyor · ayni · kuculuyor · degisiyor (tek günde null), ilkTarih
ISO gün, ilkFark / bugunFark düz metin tutar ("-0.50"), metin: `dil`deki tam cümle (aciklama_tekrar_fark.py). Hesap ve kurallar saf
modülde (tekrar_eden_fark.py); burada yalnız girdiler toplanır:
- Bugün: GÖRÜLEN çalıştırmanın (calisma) FARK satırları. Önceki günler: şirketin her günündeki GEÇERLİ çalıştırma; zincir için günler
  ve güncel tatil listesi (takvim). Geçmiş TEK sorguyla, yalnız zincirdeki günler ve bugünün FARK hesapları için okunur.
- Her günün farkı ekranın gösterdiği fark: gun_ozeti.gosterilen_fark (arayuz gun/sonuclar.ts gosterilenFark ile aynı kural — ayrılan
  T-Base ise T-Base − SAP, değilse banka − SAP); ikinci bir kopya yazılmadı.
- Tolerans çalıştırmanın toleransı (sorgular.calismanin_toleransi), güncel ayar değil.
Ayar KAPALIYKEN hiçbir alan eklenmez, sorgu da yapılmaz: gövde bugünküyle birebir aynıdır (AGENTS kural 8). OK ve öteki sonuçlarda alan
HİÇ yoktur (null değil). Rapor ve kanıt paketi bu gövdeyi değil sorgular.sonuc_satirlari'nı kullanır: belgeler değişmez.
Bugünün FARK satırının farkı yazılmamışsa (eski kayıt; motor her FARK'ta yazar) alan konmaz ve günlüğe uyarı düşer (sessiz değil).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

import psycopg
from fastapi import Request

from .. import takvim
from ..aciklama import dil_sec
from ..aciklama_tekrar_fark import metin
from ..para import duz_yaz
from .gun import Gun
from .gun_ozeti import gosterilen_fark
from .sorgular import calismanin_toleransi
from .tekrar_eden_fark import GunFarki, TekrarEdenFark, tekrar_eden_fark, zincir

gunluk = logging.getLogger("parity.tekrar_fark")
ALAN = "tekrarEdenFark"  # sonuç satırındaki alanın adı (ekran: arayuz/src/api/tekrarFarkTurleri.ts)

_BUGUN = ("SELECT h.iban, m.hesap_id, m.tutmayan, m.fark_banka_sap, m.fark_tbase_sap FROM mutabakat m JOIN hesap h ON h.id = m.hesap_id "
          "WHERE m.calisma_id = %s AND m.sonuc = 'fark'")
_GUNLER = "SELECT tarih FROM mutabakat_calismasi WHERE sirket_id = %s AND durum = 'gecerli' AND tarih < %s"
_GECMIS = ("SELECT c.tarih, m.hesap_id, m.sonuc, m.tutmayan, m.fark_banka_sap, m.fark_tbase_sap FROM mutabakat m "
           "JOIN mutabakat_calismasi c ON c.id = m.calisma_id AND c.durum = 'gecerli' "
           "WHERE c.sirket_id = %s AND c.tarih = ANY(%s) AND m.hesap_id = ANY(%s)")


def acik_mi(istek: Request) -> bool:
    """Ayar TEKRAR_EDEN_FARK (varsayılan kapalı)."""
    return bool(getattr(istek.app.state.ayarlar, "tekrar_eden_fark", False))


def _gun_farki(sonuc: str, tutmayan: str, banka_sap: Decimal | None, tbase_sap: Decimal | None) -> GunFarki:
    """Bir günün satırı → sonuç ve ekranın gösterdiği fark (yalnız FARK'ta; gun_ozeti.gosterilen_fark)."""
    if sonuc != "fark":
        return GunFarki(sonuc, None)
    return GunFarki(sonuc, gosterilen_fark({"tutmayan": tutmayan, "farklar": {"bankaSap": banka_sap, "tbaseSap": tbase_sap}})[1])


def hesaplarin_tekrarlari(bag: psycopg.Connection, gun: Gun, calisma: int) -> dict[str, TekrarEdenFark]:
    """Görülen çalıştırmanın FARK hesapları için tekrar eden fark: IBAN → sonuç. FARK yoksa öteki sorgular yapılmaz."""
    bugun = bag.execute(_BUGUN, (calisma,)).fetchall()
    if not bugun:
        return {}
    tatiller = takvim.tatiller(bag)
    gunler = zincir(gun.tarih, (t for (t,) in bag.execute(_GUNLER, (gun.sirket_id, gun.tarih)).fetchall()), tatiller)
    gecmis: dict[int, dict[date, GunFarki]] = defaultdict(dict)
    for tarih, hesap_no, sonuc, tutmayan, banka_sap, tbase_sap in bag.execute(
            _GECMIS, (gun.sirket_id, gunler[1:], [b[1] for b in bugun])).fetchall():
        gecmis[hesap_no][tarih] = _gun_farki(sonuc, tutmayan, banka_sap, tbase_sap)
    tolerans = calismanin_toleransi(bag, calisma)
    sonuclar: dict[str, TekrarEdenFark] = {}
    for iban, hesap_no, tutmayan, banka_sap, tbase_sap in bugun:
        gunun = {**gecmis[hesap_no], gun.tarih: _gun_farki("fark", tutmayan, banka_sap, tbase_sap)}
        sonuc = tekrar_eden_fark(gunler, gunun, tolerans, tatiller)
        if sonuc is None:
            gunluk.warning("tekrar eden fark hesaplanamadı: çalıştırma %s, hesap %s — FARK satırının gösterilen farkı yok", calisma, hesap_no)
            continue
        sonuclar[iban] = sonuc
    return sonuclar


def alan(sonuc: TekrarEdenFark, dil: str) -> dict[str, object]:
    """Gövdedeki biçim (dosya başı); cümle `dil`de."""
    return {"gun": sonuc.gun, "yon": sonuc.yon, "ilkTarih": sonuc.ilk_tarih.isoformat(), "ilkFark": duz_yaz(sonuc.ilk_fark),
            "bugunFark": duz_yaz(sonuc.bugun_fark), "oncesiBilinmiyor": sonuc.oncesi_bilinmiyor, "sinirAsildi": sonuc.sinir_asildi,
            "metin": metin(sonuc, dil)}


def satirlara_ekle(bag: psycopg.Connection, gun: Gun, calisma: int, satirlar: Sequence[dict[str, object]], dil: str) -> None:
    """sorgular.sonuc_satirlari biçimindeki satırlardan FARK olanlara alanı ekler (yerinde). Bayrağa bakmaz: çağıran bakar."""
    tekrarlar = hesaplarin_tekrarlari(bag, gun, calisma)
    for satir in satirlar:
        sonuc = tekrarlar.get(str(satir["hesap"]["iban"])) if satir.get("sonuc") == "fark" else None  # type: ignore[index]
        if sonuc is not None:
            satir[ALAN] = alan(sonuc, dil_sec(dil))


def sonuca_ekle(bag: psycopg.Connection, gun: Gun, calisma: int, govde: dict[str, object], istek: Request, dil: str) -> dict[str, object]:
    """Ayar açıksa sonuç gövdesinin FARK satırlarına alanı ekler (yerinde); gövdeyi döner. Kapalıyken gövdeye dokunmaz."""
    if acik_mi(istek):
        satirlara_ekle(bag, gun, calisma, govde.get("sonuclar", []), dil)  # type: ignore[arg-type]
    return govde
