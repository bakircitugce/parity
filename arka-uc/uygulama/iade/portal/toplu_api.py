"""
Toplu kesimin uçları (T-223; Tuğçe 07.12.2026: "Hazır olan faturaları toplu şekilde kestirebilir miyiz?"; Mehmet 07.12.2026 17:41
"evet": toplu kesimde "Kaydet"e — yalnız TASLAK — Parity basar; "Kaydet ve Gönder"e basılmaz, gönderme insanda).

POST /api/iade/portal/toplu/kes     {referans}: bir faturayı keser — doldurur; BÜTÜN adımları doğrulandıysa "Kaydet"e basar ve portalın
                                    mesajını okur. Ekran hazır faturaları sırayla bununla gönderir (bir istek = bir fatura: durdurmak
                                    kolay, her fatura kendi kaydını bırakır). Ayar IADE_TOPLU kapalıyken (modül ve portal da açık olmalı) 404.
POST /api/iade/portal/kayit-karari  {referans, kaydedildi, ogren}: "Kaydet"ten sonra sonucu belirsiz kalan faturada kişinin kararı:
                                    kaydedilmiş (istenirse portalın o mesajı bundan sonra "kaydedildi" sayılır) ya da kaydedilmemiş.
                                    Portalı doldurma açıkken çalışır: toplu kesim sonradan kapatılsa da belirsiz kalan kayıt çözülebilsin.
POST /api/iade/portal/toplu/siraya-al {referanslar}: daha önce doldurulmuş ama kaydedildiği bildirilmemiş faturaları toplu kesime YENİDEN
                                    alır (T-225; Tuğçe 14.12.2026: "hazır 2 fatura var, 'Toplu kesimi başlat' pasif"). Kişi portalda
                                    Taslaklar'a bakıp bu faturaların taslağı OLMADIĞINI söyler; Parity bunu "geri alındı" diye yazar.

Kurallar:
- Toplu kesime yalnız portalda hiç işlem görmemiş hazır fatura girer (son olayı yok ya da "geri alındı"). Daha önce doldurulmuş ama
  kaydedildiği bildirilmemiş fatura KENDİLİĞİNDEN ALINMAZ: kişi portalda elle kaydetmiş olabilir (mükerrer iade olmasın). Kişi taslağın
  olmadığını söylerse sıraya yeniden girer (siraya-al): yalnız son olayı dolduruldu / durdu / kaydedilmedi olan HAZIR fatura; taslağı
  kaydedilmiş ya da kaydı belirsiz fatura hiçbir zaman (biri geçersizse hiçbiri yazılmaz).
- "Kaydet"e yalnız az önce doldurulan ve BÜTÜN adımları doğrulanan formda basılır (kayit_isi.py, kaydedici.py).
- Basmadan HEMEN önce "kayıt belirsiz" yazılır ve kaydedilir (commit): süreç o an ölse de fatura kilitli kalır.
- Portalın mesajı TANINIRSA fatura "kaydedildi (Parity)" olur. Tanınmazsa, portal soru sorduysa, mesaj çıkmadıysa ya da bağlantı
  koptuysa "kayıt belirsiz" kalır: portaldaki kutuya dokunulmaz, kişi karar verir. Son anda basılmadıysa (araya uyarı girdi …)
  "kaydedilmedi" yazılır: kilit kalkar ama fatura toplu kesime bir daha alınmaz.
- Denetim kaydına portalın mesajının yazısı GİRMEZ (yalnız türü ve nedeni); öğrenilen kalıp iade_portal_mesaj'dadır (göç 0037).
"""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ... import denetim
from ...hatalar import UygulamaHatasi
from ...kullanicilar import Kullanici
from ...sirketler import Sirket, secili_sirket
from ...veritabani import baglanti
from .. import gorunum, saklama
from ..form import KurumSabitleri
from . import kayit
from .api import YAZAN, KalemIstegi, _govde, _kalem, _kim, doldur_ve_yaz, doldurma_govdesi, hazir_form, portal_acik, robot_al
from .kaydedici import Baslamadi
from .robot import PortalHatasi, Robot

yonlendirici = APIRouter()


class KararIstegi(BaseModel):
    referans: str = Field(min_length=1, max_length=64)
    kaydedildi: bool
    ogren: bool = False


class SiraIstegi(BaseModel):
    referanslar: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=1, max_length=500)


SIRAYA_ALINIR = ("dolduruldu", "durdu", "kaydedilmedi")  # T-225: kişi "taslağı yok" derse toplu kesime yeniden girebilen son olaylar


def toplu_acik(istek: Request) -> None:
    """Bağımlılık: üç ayar birlikte açık değilse adres yok (404) — oturum ve şirket denetiminden önce."""
    ayar = istek.app.state.ayarlar
    if not (ayar.iade_modulu and ayar.iade_portal and ayar.iade_toplu):
        raise UygulamaHatasi(404, "bulunamadi", "Toplu kesim kapalı (ayar IADE_TOPLU)")


def _kaydet(robot: Robot, bag: psycopg.Connection, sirket: Sirket, kullanici: Kullanici, kim: dict[str, object], referans: str,
            form: dict[str, object]) -> dict[str, object]:
    """Doldurulan formda "Kaydet"e bastırır ve sonucu kayda geçirir; ekrana giden sonucu döner."""
    nesne = f"iade:{sirket.kod}:{referans}"
    taninan = kayit.taninan_mesajlar(bag, sirket.id)
    bag.commit()

    def basmadan_once() -> None:
        kayit.ekle(bag, sirket.id, referans, "kayit_belirsiz", "", kullanici.id)
        denetim.yaz(bag, "iade_portal_kaydet_basiliyor", nesne=nesne, ayrinti={}, **kim)
        bag.commit()

    try:
        sonuc = robot.kayit.kaydet(sirket.id, referans, form, taninan.__contains__, basmadan_once)
    except (PortalHatasi, Baslamadi) as hata:  # düğmeye BASILMADI
        if isinstance(hata, Baslamadi) and hata.kayit_yazildi:
            kayit.ekle(bag, sirket.id, referans, "kaydedilmedi", "", kullanici.id)
        denetim.yaz(bag, "iade_portal_kaydet_basilmadi", nesne=nesne, ayrinti={"kod": hata.kod}, **kim)
        bag.commit()
        return {"sonuc": "basilmadi", "neden": hata.kod, "taninabilir": False, "sekme": "", "mesaj": {"baslik": "", "metin": "", "tur": ""}}
    if sonuc.sonuc == "kaydedildi":
        kayit.ekle(bag, sirket.id, referans, "kaydedildi", "parity", kullanici.id)
        denetim.yaz(bag, "iade_portal_toplu_kaydedildi", nesne=nesne, ayrinti={"sekme": sonuc.sekme, "kutu": sonuc.kutu_kapandi}, **kim)
    else:
        denetim.yaz(bag, "iade_portal_kayit_belirsiz", nesne=nesne, ayrinti={"neden": sonuc.neden, "tur": sonuc.mesaj.get("tur") or ""}, **kim)
    bag.commit()
    return sonuc.disari()


@yonlendirici.post("/api/iade/portal/toplu/kes", dependencies=[Depends(toplu_acik)])
def toplu_kes(govde: KalemIstegi, istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
              bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Bir faturayı keser: doldurur, hepsi doğrulandıysa taslak olarak kaydeder. `kayit` null ise "Kaydet"e hiç gelinmedi."""
    robot, kim = robot_al(istek), _kim(kullanici, istek)
    form, son = hazir_form(istek, bag, sirket, govde.referans)
    if son:
        raise UygulamaHatasi(409, "iade_portal_toplu_daha_once", "Bu fatura daha önce dolduruldu; toplu kesime alınmaz (Ayrıntı'dan bakın)")
    sonuc = doldur_ve_yaz(robot, bag, sirket, kullanici, kim, govde.referans, form, toplu=True)
    kayit_sonucu = _kaydet(robot, bag, sirket, kullanici, kim, govde.referans, form) if sonuc.sonuc == "tamam" else None
    return {**doldurma_govdesi(govde.referans, sonuc, form), "kayit": kayit_sonucu, **_govde(istek, robot, bag, sirket)}


@yonlendirici.post("/api/iade/portal/kayit-karari", dependencies=[Depends(portal_acik)])
def kayit_karari(govde: KararIstegi, istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
                 bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Sonucu belirsiz kalan kaydın kararı. Kaydedilmişse ve istenirse portalın o mesajı öğrenilir (yalnız tek düğmeli bilgi kutusu);
    karar kayda geçtikten sonra robot portalı toplar (kaydedildiyse aynı yazılı kutuyu ve formun sekmesini kapatır)."""
    robot = robot_al(istek)
    saklama.kilitle(bag, sirket.id)
    _kalem(istek, bag, sirket, govde.referans)
    if kayit.son_olay(bag, sirket.id, govde.referans) != "kayit_belirsiz":
        raise UygulamaHatasi(409, "iade_portal_kayit_belirsiz_degil", "Bu kalemde sonucu belirsiz bir kayıt yok")
    bekleyen = robot.kayit.bekleyen(sirket.id)
    kalip = str(bekleyen.get("kalip") or "") if bekleyen and bekleyen.get("referans") == govde.referans else ""
    ogrenildi = False
    if govde.kaydedildi:
        kayit.ekle(bag, sirket.id, govde.referans, "kaydedildi", "", kullanici.id)
        ogrenildi = govde.ogren and kayit.mesaj_ogren(bag, sirket.id, kalip, kullanici.id)
    else:
        kayit.ekle(bag, sirket.id, govde.referans, "kaydedilmedi", "", kullanici.id)
    denetim.yaz(bag, "iade_portal_kayit_karari", nesne=f"iade:{sirket.kod}:{govde.referans}",
                ayrinti={"kaydedildi": govde.kaydedildi, "ogrenildi": ogrenildi}, **_kim(kullanici, istek))
    bag.commit()
    robot.kayit.bitir(sirket.id, govde.referans, govde.kaydedildi)
    return _govde(istek, robot, bag, sirket)


@yonlendirici.post("/api/iade/portal/toplu/siraya-al", dependencies=[Depends(toplu_acik)])
def siraya_al(govde: SiraIstegi, istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
              bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Daha önce doldurulmuş faturaları toplu kesime yeniden alır (T-225): kişi portalda taslaklarının OLMADIĞINI söyledi. Her biri hazır
    olmalı ve son olayı dolduruldu / durdu / kaydedilmedi olmalı; biri bile uymuyorsa hiçbiri yazılmaz (409). Her fatura için "geri
    alındı" olayı ve denetim kaydı (önceki olayıyla) — aynı işlemde."""
    saklama.kilitle(bag, sirket.id)
    calisma = gorunum.govde(saklama.gecerli(bag, sirket.id), KurumSabitleri.ayardan(istek.app.state.ayarlar))
    kalemler = {k["referans"]: k for k in calisma["kalemler"]}  # type: ignore[union-attr]
    durumlar = kayit.son_durumlar(bag, sirket.id)
    referanslar = list(dict.fromkeys(govde.referanslar))
    for referans in referanslar:
        if referans not in kalemler:
            raise UygulamaHatasi(404, "iade_kalem_yok", "Bu referans şirketin iade listesinde yok")
        if kalemler[referans]["durum"] != "hazir" or durumlar.get(referans, {}).get("olay") not in SIRAYA_ALINIR:
            raise UygulamaHatasi(409, "iade_portal_siraya_alinamaz",
                                 "Bu fatura toplu kesime yeniden alınamaz: hazır değil, hiç doldurulmamış, taslağı kaydedilmiş ya da kaydı belirsiz")
    kim = _kim(kullanici, istek)
    for referans in referanslar:
        kayit.ekle(bag, sirket.id, referans, "geri_alindi", "", kullanici.id)
        denetim.yaz(bag, "iade_portal_toplu_siraya_alindi", nesne=f"iade:{sirket.kod}:{referans}", ayrinti={"onceki": durumlar[referans]["olay"]}, **kim)
    bag.commit()
    return _govde(istek, robot_al(istek), bag, sirket)
