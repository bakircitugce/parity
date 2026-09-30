"""
Aylık mutabakat (T-87) — GET /api/aylar/{ay}?dil=tr|en : ayın bütün takvim günleri, ay sonu kartı ve özet (menüdeki "Geçmiş"in yeri).

- Adres: `ay` = YYYY-AA (yıl 2000–2099, ay 01–12), ör. 2026-09. Ayrı önek bilerek: /api/gunler/{tarih} tek parçalı her yolu
  yakalıyor (/api/gunler/2026-09 gün ucuna düşer). Ay pydantic deseniyle değil gövdede doğrulanır (kod `gecersiz_istek` değil
  `ay_gecersiz` olsun): re.fullmatch + [0-9] — Python'da `$` sondaki satır sonunu geçirir, `\\d` Unicode rakamını kabul eder.
- Şirket kapsamı gün uçlarıyla aynı (secili_sirket: X-Sirket başlığı ya da ?sirket=KOD). Doğrulama sırası: oturum → şirket → ay
  (hiç şirketi olmayan yönetici geçersiz ayda da önce 409 sirket_tanimsiz alır). Oturum açmış herkes (dört rol) kendi şirketleri
  için okur; okuma ucudur, denetim kaydı yazmaz (pano ve liste uçları gibi).
- gunler[]: ayın HER takvim günü, 1'den sona. İş gününde liste_api.gun_ozeti (GET /api/gunler satırının AYNISI) + durum, hesap,
  ok, incelenecek, kapatan; hafta sonu ve tatilde nötr değerler (o günlerin verisi okunmaz; gün uçları da o günlerde 422 verir).
  Kapatan, satırı kurarken okunan onay durumundan (liste_api.gun_ozeti_ve_onayi): onay_durumu gün başına bir kez sorgulanır
  (T-87 denetimi: kapalı gün 9 → 7 sorgu; tamamen kapanmış 22 iş günlük ay yaklaşık 44 sorgu az).
  `ok` / `incelenecek` motorun HAM sayısıdır (sayilar['ok']), "denk" değil: gün ekranı ve Son günler de aynısını gösterir.
- aySonu: ay_karti.ay_sonu_karti (ay sonu günü takvim.ay_sonu_gunu, güncel tatil listesiyle — varsayım 1).
- ozet: {isGunu, kapanan, suren, baslamadi}; suren = başlamış ama kapanmamış (ok_bekleniyor, hazir, onay_bekliyor);
  her zaman isGunu = kapanan + suren + baslamadi.
- Ay gövdesi tek anlık görüntü değildir (READ COMMITTED; okuma ucu kilit almaz, bilinçli): tam o sırada bir yazma olursa kart ile
  takvim bir yenilemede ayrışabilir, yenileyince düzelir. Ay için GET /api/gunler kullanılmaz (en çok 60 satır, etkinlik sırası).
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable, Mapping
from datetime import date, timedelta

import psycopg
from fastapi import APIRouter, Depends

from .. import takvim
from ..aciklama import dil_sec
from ..hatalar import UygulamaHatasi
from ..sirketler import Sirket, secili_sirket
from ..veritabani import baglanti
from .ay_karti import ay_sonu_karti
from .gun import Gun
from .liste_api import gun_ozeti_ve_onayi

yonlendirici = APIRouter()
_AY = re.compile(r"([0-9]{4})-([0-9]{2})")
_SUREN = ("ok_bekleniyor", "hazir", "onay_bekliyor")  # başlamış ama kapanmamış gün


def ayi_coz(ay: str) -> tuple[int, int]:
    """'2026-09' → (2026, 9). Biçim YYYY-AA değilse, yıl 2000–2099 ya da ay 01–12 dışındaysa 422 ay_gecersiz."""
    eslesme = _AY.fullmatch(ay)
    if eslesme is not None:
        yil, ay_no = int(eslesme.group(1)), int(eslesme.group(2))
        if 2000 <= yil <= 2099 and 1 <= ay_no <= 12:
            return yil, ay_no
    raise UygulamaHatasi(422, "ay_gecersiz", "Ay YYYY-AA biçiminde olmalı (2000–2099, ör. 2026-09)")


def gun_durumu_kodu(ozet: Mapping[str, object]) -> str:
    """Günün tek kelimelik durumu, gun_ozeti alanlarından: arayuz/src/gun/durum.ts durumBul'un AYNISI; ikisi sözleşme verisiyle
    (ornek_ay_2026-09.json, beş durumun beşi) birbirine bağlı. Sıra: kapalı → kapandi · geçerli çalıştırma → onay_bekliyor ·
    iki OK → hazir · dosya var → ok_bekleniyor · başka → baslamadi."""
    if ozet["kapali"]:
        return "kapandi"
    if ozet["calisma"] is not None:
        return "onay_bekliyor"
    if {"hazine", "muhasebe"} <= set(ozet["oklar"]):  # type: ignore[call-overload]
        return "hazir"
    if int(ozet["dosyaSayisi"]) > 0:  # type: ignore[call-overload]
        return "ok_bekleniyor"
    return "baslamadi"


def kapatan(onay: Mapping[str, object] | None) -> str | None:
    """Kapanmış günün son onayını veren kişi (zincirin son kademesi; onay = onaylar.onay_durumu): adı soyadı, boşsa kullanıcı adı
    (ad_soyad sütunu boş olabilir, göç 0002: DEFAULT ''). Yalnız kapalı günde çağrılır."""
    verilen = onay["verilen"] if onay else None
    if not verilen:
        return None
    son = verilen[-1]  # type: ignore[index]
    return str(son["adSoyad"] or son["kullaniciAdi"])


def _gun_ogesi(bag: psycopg.Connection, sirket: Sirket, tarih: date, tatiller: Iterable[date],
               tatil_adlari: Mapping[date, str]) -> dict[str, object]:
    """Ayın bir günü: bütün alanlar her günde bulunur; iş günü değilse veri okunmaz, alanlar nötr."""
    is_gunu = takvim.is_gunu_mu(tarih, tatiller)
    oge: dict[str, object] = {"tarih": tarih.isoformat(), "sirket": sirket.kod, "isGunu": is_gunu,
                              "haftaSonu": takvim.hafta_sonu_mu(tarih), "tatil": tatil_adlari.get(tarih)}
    if not is_gunu:
        return {**oge, "dosyaSayisi": 0, "oklar": [], "calisma": None, "kapali": False, "siradaki": None,
                "durum": None, "hesap": 0, "ok": 0, "incelenecek": 0, "kapatan": None}
    ozet, onay = gun_ozeti_ve_onayi(bag, Gun(sirket.id, sirket.kod, tarih))
    calisma = ozet["calisma"]
    sayilar: Mapping[str, int] = calisma["sayilar"] if calisma else {}  # type: ignore[index]
    hesap, ok = sum(sayilar.values()), int(sayilar.get("ok", 0))
    return {**oge, **ozet, "durum": gun_durumu_kodu(ozet), "hesap": hesap, "ok": ok, "incelenecek": hesap - ok,
            "kapatan": kapatan(onay) if ozet["kapali"] and calisma else None}


def ay_govdesi(bag: psycopg.Connection, sirket: Sirket, yil: int, ay: int, dil: str) -> dict[str, object]:
    """GET /api/aylar/{ay} gövdesi (modül açıklaması). Tatil listesi bir kez okunur; ayın tatil adları ayrıca."""
    tatiller = takvim.tatiller(bag)
    bas, son = date(yil, ay, 1), date(yil, ay, calendar.monthrange(yil, ay)[1])
    adlar = dict(bag.execute("SELECT tarih, ad FROM tatil WHERE tarih BETWEEN %s AND %s", (bas, son)).fetchall())
    ay_sonu = takvim.ay_sonu_gunu(yil, ay, tatiller)
    gunler = [_gun_ogesi(bag, sirket, bas + timedelta(days=i), tatiller, adlar) for i in range(son.day)]
    durumlar = [str(g["durum"]) for g in gunler if g["isGunu"]]
    ozet = {"isGunu": len(durumlar), "kapanan": durumlar.count("kapandi"), "suren": sum(1 for d in durumlar if d in _SUREN),
            "baslamadi": durumlar.count("baslamadi")}
    return {"ay": f"{yil:04d}-{ay:02d}", "sirket": sirket.kod, "aySonuGunu": ay_sonu.isoformat(), "gunler": gunler,
            "aySonu": ay_sonu_karti(bag, Gun(sirket.id, sirket.kod, ay_sonu), tatiller, dil), "ozet": ozet}


@yonlendirici.get("/api/aylar/{ay}")
def ay_sayfasi(ay: str, dil: str = "tr", sirket: Sirket = Depends(secili_sirket),
               bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    yil, ay_no = ayi_coz(ay)
    return ay_govdesi(bag, sirket, yil, ay_no, dil_sec(dil))
