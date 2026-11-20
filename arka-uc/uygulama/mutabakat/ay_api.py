"""
Aylık mutabakat (T-87) — GET /api/aylar/{ay}?dil=tr|en : ayın bütün takvim günleri, ay sonu kartı ve özet (menüdeki "Geçmiş"in yeri).

- Adres: `ay` = YYYY-AA (yıl 2000–2099, ay 01–12), ör. 2026-09. Ayrı önek bilerek: /api/gunler/{tarih} tek parçalı her yolu
  yakalıyor (/api/gunler/2026-09 gün ucuna düşer). Ay pydantic deseniyle değil gövdede doğrulanır (kod `gecersiz_istek` değil
  `ay_gecersiz` olsun): re.fullmatch + [0-9] — Python'da `$` sondaki satır sonunu geçirir, `\\d` Unicode rakamını kabul eder.
- Şirket kapsamı gün uçlarıyla aynı (secili_sirket: X-Sirket başlığı ya da ?sirket=KOD). Doğrulama sırası: oturum → şirket → ay
  (hiç şirketi olmayan yönetici geçersiz ayda da önce 409 sirket_tanimsiz alır). Oturum açmış herkes (dört rol) kendi şirketleri
  için okur; okuma ucudur, denetim kaydı yazmaz (pano ve liste uçları gibi).
- gunler[]: ayın HER takvim günü, 1'den sona. Mutabakat gününde (takvim.mutabakat_gunu_mu: iş günü YA DA ay sonu günü — T-105)
  liste_api.gun_ozeti (GET /api/gunler satırının AYNISI) + durum, hesap, ok, incelenecek, kapatan; öteki hafta sonu ve tatil
  günlerinde nötr değerler (o günlerin verisi okunmaz; gün uçları da o günlerde 422 verir).
  Alanlar: `isGunu` = mutabakat günü (adı eski: ay sonu hafta sonuna düşse de true — ekran hücreyi bununla bağlantılı çizer);
  `haftaSonu` ve `tatil` takvim gerçeği (31.10.2026: isGunu true, haftaSonu true, aySonu true); `aySonu` = gün ay sonu günü mü.
  Kapatan, satırı kurarken okunan onay durumundan (liste_api.gun_ozeti_ve_onayi): onay_durumu gün başına bir kez sorgulanır
  (T-87 denetimi: kapalı gün 9 → 7 sorgu; tamamen kapanmış 22 iş günlük ay yaklaşık 44 sorgu az).
  `ok` motorun HAM sayısıdır (sayilar['ok']), "denk" değil; `incelenecek` = hesap − OK − `payroll` (T-147: ekstresi gelmeyen payroll
  hesabı bakılacak değildir): gün ekranı, Son günler ve Bana gelenler de aynısını gösterir.
- aySonu: ay_karti.ay_sonu_karti (ay sonu günü takvim.ay_sonu_gunu = takvimin son günü; tatil listesi onu kaydırmaz — T-105).
- ozet: {isGunu, kapanan, suren, baslamadi}; isGunu = mutabakat günü sayısı (hafta sonuna düşen ay sonu günü dahil); suren =
  başlamış ama kapanmamış (tbase_bekleniyor, hazir, teyit_bekleniyor, onay_bekliyor); her zaman isGunu = kapanan + suren + baslamadi.
- Ay raporu (T-90, GET /api/aylar/{ay}/rapor — rapor/ay_veri.py) bu gövdeyi (ay_govdesi) olduğu gibi kullanır: sayfa ile Excel aynı
  sayıları söyler; burada bir alan değişirse rapor da değişir (test_ay_raporu ölçer).
- Ay gövdesi tek anlık görüntü değildir (READ COMMITTED; okuma ucu kilit almaz, bilinçli): tam o sırada bir yazma olursa kart ile
  takvim bir yenilemede ayrışabilir, yenileyince düzelir. Ay için GET /api/gunler kullanılmaz (en çok 60 satır, etkinlik sırası).
- T-127 (ayar TOPLU_YUKLEME, varsayılan KAPALI — AGENTS kural 8): açıkken gövdede "topluYukleme": true (ekran ay sayfasında "Klasörden
  toplu yükle"yi gösterir) ve HER gün öğesinde renk / renkNedeni / acikHesap (gun_rengi.py: takvim hücresinin rengi sunucunun
  kararıdır; mutabakat günü olmayan günde üçü de null). Kapalıyken bu alanların HİÇBİRİ yok: gövde bugünküyle birebir aynı
  (sözleşme dosyası ornek_ay_2026-09.json bayrak kapalı üretilir ve bunu ölçer).
- T-207 parça 11 (ayar YENI_TASARIM): GET /api/aylar/{ay}/bankalar — ayın banka × gün görünümü (ay_bankalar.py); kapalıyken
  {"acik": false}. Doğrulama sırası bu uçla aynı (oturum → şirket → ay); ay gövdesine (ve ay raporuna) hiçbir alan eklemez.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable, Mapping
from datetime import date, timedelta

import psycopg
from fastapi import APIRouter, Depends, Request

from .. import takvim
from ..aciklama import dil_sec
from ..hatalar import UygulamaHatasi
from ..sirketler import Sirket, secili_sirket
from ..veritabani import baglanti
from .ay_bankalar import ay_bankalari  # T-207 parça 11: banka × gün (yalnız YENI_TASARIM açıkken)
from .ay_karti import ay_sonu_karti
from .gun import Gun
from .gun_rengi import BOS_ALANLAR, takvim_alanlari  # T-127: takvim hücresinin rengi (yalnız TOPLU_YUKLEME açıkken)
from .liste_api import gun_ozeti_ve_onayi
from .onaylar import KADEMELER  # zincirin ilk adımı (tek ve üç kademede hazırlayan): teyidi o bekler
from .sorgular import ay_raporu_yalniz_yonetici  # T-155: Aylık sayfası indirme düğmesini bununla gizler

yonlendirici = APIRouter()
_AY = re.compile(r"([0-9]{4})-([0-9]{2})")
_SUREN = ("tbase_bekleniyor", "hazir", "teyit_bekleniyor", "onay_bekliyor")  # başlamış ama kapanmamış gün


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
    (ornek_ay_2026-09.json, altı durumun altısı) birbirine bağlı. Sıra: kapalı → kapandi · geçerli çalıştırma, sıra zincirin ilk
    adımında ve teyit yok → teyit_bekleniyor · geçerli çalıştırma → onay_bekliyor · dosya var, T-Base raporu var → hazir · dosya var,
    T-Base raporu yok → tbase_bekleniyor · başka → baslamadi.
    🔴 Perşembe provası (04.10.2026): T-Base raporu gelmemiş günler (Eylül'de 02, 15, 18, 25) "Karşılaştırmaya hazır" görünüyordu;
    Karşılaştır 409 rapor_yok veriyordu. Takvimin rengi bunu zaten ayırıyordu (gri, tbase_yok); yazı ayırmıyordu.
    T-120: teyit karşılaştırmayı beklemez (eskiden "iki OK → hazir, dosya var → ok_bekleniyor"); yalnız günü kapatan ilk onayı
    bekler — o yüzden yalnız çalıştırması olan günde ve sıra ilk adımdayken (hazırlayan; teyit.py, onaylar.py) söylenir."""
    if ozet["kapali"]:
        return "kapandi"
    if ozet["calisma"] is not None:
        teyit = {"hazine", "muhasebe"} <= set(ozet["oklar"])  # type: ignore[call-overload]
        return "teyit_bekleniyor" if not teyit and ozet["siradaki"] == KADEMELER[0] else "onay_bekliyor"
    if int(ozet["dosyaSayisi"]) > 0:  # type: ignore[call-overload]
        return "hazir" if ozet["tbaseVar"] else "tbase_bekleniyor"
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
               tatil_adlari: Mapping[date, str], toplu: bool = False) -> dict[str, object]:
    """Ayın bir günü: bütün alanlar her günde bulunur; mutabakat günü değilse (iş günü değil ve ay sonu değil) veri okunmaz, alanlar
    nötr. `isGunu` mutabakat günüdür: ay sonu günü hafta sonu / tatile düşse de true (T-105), takvim gerçeği haftaSonu / tatil'de.
    Kural takvimde tek yerde (mutabakat_gunu_mu, ay_sonu_mu): gün kapısıyla (is_gunu_degilse_dur) aynı karar burada yeniden yazılmaz.
    `toplu` (ayar TOPLU_YUKLEME, T-127): sona renk / renkNedeni / acikHesap eklenir (gun_rengi.py); kapalıyken öğe bugünkü gibi."""
    acilabilir = takvim.mutabakat_gunu_mu(tarih, tatiller)
    oge: dict[str, object] = {"tarih": tarih.isoformat(), "sirket": sirket.kod, "isGunu": acilabilir,
                              "haftaSonu": takvim.hafta_sonu_mu(tarih), "tatil": tatil_adlari.get(tarih), "aySonu": takvim.ay_sonu_mu(tarih)}
    if not acilabilir:
        return {**oge, "dosyaSayisi": 0, "tbaseVar": False, "oklar": [], "calisma": None, "kapali": False, "siradaki": None,
                "durum": None, "hesap": 0, "ok": 0, "payroll": 0, "incelenecek": 0, "kapatan": None, **(BOS_ALANLAR if toplu else {})}
    gun = Gun(sirket.id, sirket.kod, tarih)
    ozet, onay = gun_ozeti_ve_onayi(bag, gun)
    calisma = ozet["calisma"]
    sayilar: Mapping[str, int] = calisma["sayilar"] if calisma else {}  # type: ignore[index]
    hesap, ok = sum(sayilar.values()), int(sayilar.get("ok", 0))
    payroll = int(calisma["payroll"]) if calisma else 0  # type: ignore[index]
    return {**oge, **ozet, "durum": gun_durumu_kodu(ozet), "hesap": hesap, "ok": ok, "payroll": payroll, "incelenecek": hesap - ok - payroll,
            "kapatan": kapatan(onay) if ozet["kapali"] and calisma else None, **(takvim_alanlari(bag, gun, ozet) if toplu else {})}


def ay_govdesi(bag: psycopg.Connection, sirket: Sirket, yil: int, ay: int, dil: str, toplu: bool = False) -> dict[str, object]:
    """GET /api/aylar/{ay} gövdesi (modül açıklaması). Tatil listesi bir kez okunur; ayın tatil adları ayrıca. `toplu`: ayar
    TOPLU_YUKLEME (T-127) — açıkken "topluYukleme": true ve günlerde renk alanları; kapalıyken gövde bugünkü gibi."""
    tatiller = takvim.tatiller(bag)
    bas, son = date(yil, ay, 1), date(yil, ay, calendar.monthrange(yil, ay)[1])
    adlar = dict(bag.execute("SELECT tarih, ad FROM tatil WHERE tarih BETWEEN %s AND %s", (bas, son)).fetchall())
    ay_sonu = takvim.ay_sonu_gunu(yil, ay, tatiller)  # takvimin son günü (T-105); tatil listesi onu kaydırmaz
    gunler = [_gun_ogesi(bag, sirket, bas + timedelta(days=i), tatiller, adlar, toplu) for i in range(son.day)]
    durumlar = [str(g["durum"]) for g in gunler if g["isGunu"]]  # mutabakat günleri: hafta sonuna düşen ay sonu dahil
    ozet = {"isGunu": len(durumlar), "kapanan": durumlar.count("kapandi"), "suren": sum(1 for d in durumlar if d in _SUREN),
            "baslamadi": durumlar.count("baslamadi")}
    return {"ay": f"{yil:04d}-{ay:02d}", "sirket": sirket.kod, "aySonuGunu": ay_sonu.isoformat(), "gunler": gunler,
            "aySonu": ay_sonu_karti(bag, Gun(sirket.id, sirket.kod, ay_sonu), tatiller, dil), "ozet": ozet,
            **({"topluYukleme": True} if toplu else {})}


@yonlendirici.get("/api/aylar/{ay}")
def ay_sayfasi(ay: str, istek: Request, dil: str = "tr", sirket: Sirket = Depends(secili_sirket),
               bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    yil, ay_no = ayi_coz(ay)
    govde = ay_govdesi(bag, sirket, yil, ay_no, dil_sec(dil), toplu=istek.app.state.ayarlar.toplu_yukleme)
    # T-155: ay raporu yalnız yöneticiye kısıldıysa ekran yönetici olmayana indirme düğmesini göstermez; kapalıyken alan yok (gövde
    # bugünküyle birebir — sözleşme dosyası ornek_ay_2026-09.json). Rapor verisi ay_govdesi'nden: alan rapora girmez.
    if ay_raporu_yalniz_yonetici(bag):
        govde["ayRaporuYalnizYonetici"] = True
    return govde


@yonlendirici.get("/api/aylar/{ay}/bankalar")
def ay_banka_gunleri(ay: str, istek: Request, sirket: Sirket = Depends(secili_sirket),
                     bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Ayın banka × gün görünümü (T-207 parça 11). Ay her durumda doğrulanır (bozuk adres kapalı kurulumda da 422); ayar kapalıyken
    veri okunmaz, {"acik": false} döner."""
    yil, ay_no = ayi_coz(ay)
    if not istek.app.state.ayarlar.yeni_tasarim:
        return {"acik": False}
    return {"acik": True, **ay_bankalari(bag, sirket, yil, ay_no)}
