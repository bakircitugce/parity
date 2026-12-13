"""
Portalı doldurmanın uçları (T-220) — ayar IADE_MODULU ve IADE_PORTAL birlikte açık değilse hepsi 404 (oturum ve şirket
denetiminden ÖNCE; iade/api.py deseni).

GET  /api/iade/portal                 durum: tarayıcı açık mı, süren / biten işin adımları, kalemlerin portaldaki hâli (kayit.py)
POST /api/iade/portal/ac              bu bilgisayardaki tarayıcıyı portalın adresinde açar (girişi insan yapar)
POST /api/iade/portal/doldur          {referans}: hazır kalemin değerlerini açık forma yazar; cevap adım adım sonuç. Uzun sürebilir
                                      (form beklenirken dakikalar): ekran uzun zaman aşımıyla bekler, ilerlemeyi GET ile yoklar.
POST /api/iade/portal/kaydedildi      {referans}: kişi taslağı portalda kaydettiğini bildirir — kalem bir daha doldurulmaz
POST /api/iade/portal/kayit-geri-al   {referans}: o bilgiyi geri alır
GET  /api/iade/portal/tani            son tanılama dosyası (sayfanın yapısı; yazılmış değer yok) — indirilir

- Doldurulacak değerler İSTEKTEN ALINMAZ: sunucu kalemi geçerli belgelerden yeniden kurar; kalem "hazır" değilse (tutar tutmuyor,
  SAP'te kapanmış …) ya da portalda kaydedildiği bildirilmişse doldurmaz. Ekran yalnız referansı söyler.
- Okuma: şirketi görebilen her oturumlu kişi. Yazma ve tanılama: hazırlayan ve yönetici.
- Her yazma aynı işlemde denetim kaydına: iade_portal_acildi · iade_portal_dolduruldu · iade_portal_durdu · iade_portal_baslamadi ·
  iade_portal_kaydedildi · iade_portal_kayit_geri_alindi. Kayda değer GİRMEZ: referans, sonuç ve adım sayıları.
- Parity bu uçlarda "Kaydet"e basmaz; portala giriş yapmaz (robot.py). Toplu kesimde "Kaydet"e Parity basar: toplu_api.py (T-223).
- "Kaydı belirsiz" kalem (toplu kesimde Parity "Kaydet"e bastı, sonucu doğrulanamadı — kayit.py) burada doldurulmaz ve "kaydedildi"
  denemez: kişi kararını toplu_api.py'deki `kayit-karari` ile verir (portalın mesajını görerek).
"""

from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import date, datetime

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from ... import denetim
from ...hatalar import UygulamaHatasi
from ...kullanicilar import Kullanici
from ...oturum import istemci_adresi, rol_gerekli
from ...sirketler import Sirket, secili_sirket
from ...veritabani import baglanti
from .. import gorunum, saklama
from ..form import KurumSabitleri
from . import kayit
from .doldurucu import Sonuc
from .robot import PortalHatasi, Robot

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")
_KURMA_KILIDI = threading.Lock()


class KalemIstegi(BaseModel):
    referans: str = Field(min_length=1, max_length=64)


def portal_acik(istek: Request) -> None:
    """Bağımlılık: ayarlar açık değilse adres yok (404) — oturum ve şirket denetiminden önce."""
    ayar = istek.app.state.ayarlar
    if not (ayar.iade_modulu and ayar.iade_portal):
        raise UygulamaHatasi(404, "bulunamadi", "Portalı doldurma kapalı (ayar IADE_PORTAL)")


def robot_al(istek: Request) -> Robot:
    """Sürecin tek robotu (ilk istekte kurulur; testler `app.state.iade_portal_robotu`na sahtesini koyar)."""
    with _KURMA_KILIDI:
        robot = getattr(istek.app.state, "iade_portal_robotu", None)
        if robot is None:
            ayar = istek.app.state.ayarlar
            robot = istek.app.state.iade_portal_robotu = Robot(ayar.iade_portal_adresi, ayar.iade_portal_tarayici, ayar.iade_portal_profili)
        return robot


def _hata(hata: PortalHatasi) -> UygulamaHatasi:
    """Robotun reddi → uç hatası. Kodlar AÇIK yazılır: ekranın sözlük denetimi (hataKodlari.test.ts) kaynağı tarar."""
    if hata.kod == "ayar_eksik":
        return UygulamaHatasi(409, "iade_portal_ayar_eksik", "Portalın adresi ayarlı değil (IADE_PORTAL_ADRESI)")
    if hata.kod == "tarayici_yok":
        return UygulamaHatasi(503, "iade_portal_tarayici_yok", "Bu bilgisayarda kurulu Edge ya da Chrome bulunamadı")
    if hata.kod == "acilamadi":
        return UygulamaHatasi(502, "iade_portal_acilamadi", "Tarayıcı açılamadı ya da Parity'nin konuşacağı kapıyı vermedi")
    if hata.kod == "tarayici_kapali":
        return UygulamaHatasi(409, "iade_portal_tarayici_kapali", "Portal tarayıcısı açık değil")
    if hata.kod == "sekme_yok":
        return UygulamaHatasi(409, "iade_portal_sekme_yok", "Tarayıcıda portalın sekmesi bulunamadı")
    if hata.kod == "sayfa_cevapsiz":
        return UygulamaHatasi(409, "iade_portal_sayfa_cevapsiz", "Portal sayfası cevap vermiyor (açık bir uyarı penceresi olabilir)")
    if hata.kod == "form_yok":
        return UygulamaHatasi(409, "iade_portal_form_yok", "Portalda fatura formu açılmadı")
    if hata.kod == "form_dolu":
        return UygulamaHatasi(409, "iade_portal_form_dolu", "Portaldaki açık form dolu ve yeni form açılamadı")
    if hata.kod == "form_birden_cok":
        return UygulamaHatasi(409, "iade_portal_form_birden_cok", "Portalda birden çok boş fatura formu açık")
    if hata.kod == "form_cok":
        return UygulamaHatasi(409, "iade_portal_form_cok", "Portalda çok sayıda dolu form açık; yenisi açtırılmadı")
    if hata.kod == "mesgul":
        return UygulamaHatasi(409, "iade_portal_mesgul", "Parity şu anda başka bir formu dolduruyor")
    return UygulamaHatasi(500, "ic_hata", "Beklenmeyen bir hata oluştu")


def _govde(istek: Request, robot: Robot, bag: psycopg.Connection, sirket: Sirket) -> dict[str, object]:
    """Portalın ekrana giden hâli. Toplu kesim açıksa (T-223): sonucu belirsiz kalan kayıt (portalın mesajıyla; öğrenilecek kalıp
    gitmez) ve öğrenilmiş mesaj sayısı da; kapalıyken gövde T-220'dekinin aynısıdır."""
    govde: dict[str, object] = {**robot.durum(sirket.id), "kayitlar": kayit.son_durumlar(bag, sirket.id)}
    if istek.app.state.ayarlar.iade_toplu:
        bekleyen = robot.kayit.bekleyen(sirket.id)
        govde["bekleyen"] = {k: v for k, v in bekleyen.items() if k != "kalip"} if bekleyen else None
        govde["mesajSayisi"] = len(kayit.taninan_mesajlar(bag, sirket.id))
    return govde


def _kalem(istek: Request, bag: psycopg.Connection, sirket: Sirket, referans: str) -> dict[str, object]:
    """Kalemin sunucunun kurduğu güncel hâli; referans şirketin iade listesinde yoksa 404."""
    calisma = gorunum.govde(saklama.gecerli(bag, sirket.id), KurumSabitleri.ayardan(istek.app.state.ayarlar))
    for kalem in calisma["kalemler"]:  # type: ignore[union-attr]
        if kalem["referans"] == referans:
            return kalem
    raise UygulamaHatasi(404, "iade_kalem_yok", "Bu referans şirketin iade listesinde yok")


def _kim(kullanici: Kullanici, istek: Request) -> dict[str, object]:
    return {"kullanici_id": kullanici.id, "kullanici_adi": kullanici.kullanici_adi, "adres": istemci_adresi(istek)}


def hazir_form(istek: Request, bag: psycopg.Connection, sirket: Sirket, referans: str) -> tuple[dict[str, object], str]:
    """Doldurulabilecek kalemin sunucunun kurduğu formu ve portaldaki son olayı. Hazır değilse, taslağı kaydedildiyse ya da kaydı
    belirsizse 409 (aynı faturaya iki iade kesilmesin)."""
    kalem = _kalem(istek, bag, sirket, referans)
    form = kalem["form"]
    if kalem["durum"] != "hazir" or not isinstance(form, dict):
        raise UygulamaHatasi(409, "iade_portal_hazir_degil", "Bu kalem doldurulmaya hazır değil (durumu 'hazır' olmalı)")
    son = kayit.son_olay(bag, sirket.id, referans)
    if son == "kaydedildi":
        raise UygulamaHatasi(409, "iade_portal_zaten_kaydedildi", "Bu kalemin taslağının portalda kaydedildiği bildirilmiş")
    if son == "kayit_belirsiz":
        raise UygulamaHatasi(409, "iade_portal_kayit_belirsiz", "Bu kalemde 'Kaydet'in sonucu belirsiz; önce portala bakıp karar verin")
    return form, son


def doldur_ve_yaz(robot: Robot, bag: psycopg.Connection, sirket: Sirket, kullanici: Kullanici, kim: dict[str, object], referans: str,
                  form: dict[str, object], toplu: bool = False) -> Sonuc:
    """Formu doldurtur; olayı ve denetim kaydını aynı işlemde yazar. Doldurma dakikalar sürebilir: o süre veritabanı işlemi açık
    kalmaz. Başlayamazsa denetime yazar ve uç hatası atar. `toplu`: denetim kaydına toplu kesimden geldiği de yazılır."""
    bag.commit()
    nesne, ek = f"iade:{sirket.kod}:{referans}", ({"toplu": True} if toplu else {})
    try:
        sonuc = robot.doldur(sirket.id, referans, form, date.today())
    except PortalHatasi as hata:
        denetim.yaz(bag, "iade_portal_baslamadi", nesne=nesne, ayrinti={"kod": hata.kod, **ek}, **kim)
        bag.commit()
        raise _hata(hata) from None
    durdu = sonuc.sonuc == "durdu"
    kayit.ekle(bag, sirket.id, referans, "durdu" if durdu else "dolduruldu", sonuc.sonuc, kullanici.id)
    denetim.yaz(bag, "iade_portal_durdu" if durdu else "iade_portal_dolduruldu", nesne=nesne,
                ayrinti={"sonuc": sonuc.sonuc, "neden": sonuc.neden, "adimlar": dict(Counter(a.durum for a in sonuc.adimlar)), **ek}, **kim)
    bag.commit()
    return sonuc


def doldurma_govdesi(referans: str, sonuc: Sonuc, form: dict[str, object]) -> dict[str, object]:
    """Doldurmanın ekrana giden sonucu: adımlar ve portalda görülmesi gereken toplam (asıl faturadan)."""
    alici = form["alici"]
    return {"referans": referans, "sonuc": sonuc.sonuc, "neden": sonuc.neden,
            "uyari": {k: str(v)[:300] for k, v in sonuc.ayrinti.items() if k in ("baslik", "metin")},
            "adimlar": [a.disari() for a in sonuc.adimlar], "toplamlar": form["toplamlar"], "paraBirimi": form["paraBirimi"],
            "unvan": alici["unvan"] if isinstance(alici, dict) else ""}


@yonlendirici.get("/api/iade/portal", dependencies=[Depends(portal_acik)])
def portal_durumu(istek: Request, sirket: Sirket = Depends(secili_sirket), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    return _govde(istek, robot_al(istek), bag, sirket)


@yonlendirici.post("/api/iade/portal/ac", dependencies=[Depends(portal_acik)])
def portali_ac(istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
               bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Tarayıcıyı portalın adresinde açar (açıksa öne alır). Giriş insanda."""
    robot = robot_al(istek)
    try:
        robot.ac()
    except PortalHatasi as hata:
        raise _hata(hata) from None
    denetim.yaz(bag, "iade_portal_acildi", nesne=f"sirket:{sirket.kod}", ayrinti={}, **_kim(kullanici, istek))
    bag.commit()
    return _govde(istek, robot, bag, sirket)


@yonlendirici.post("/api/iade/portal/doldur", dependencies=[Depends(portal_acik)])
def portalda_doldur(govde: KalemIstegi, istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
                    bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Hazır kalemin değerlerini portaldaki açık (boş) forma yazar; sonuç adım adım döner. "Kaydet"e basılmaz."""
    robot = robot_al(istek)
    form, _ = hazir_form(istek, bag, sirket, govde.referans)
    sonuc = doldur_ve_yaz(robot, bag, sirket, kullanici, _kim(kullanici, istek), govde.referans, form)
    return {**doldurma_govdesi(govde.referans, sonuc, form), **_govde(istek, robot, bag, sirket)}


@yonlendirici.post("/api/iade/portal/kaydedildi", dependencies=[Depends(portal_acik)])
def kaydedildi(govde: KalemIstegi, istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
               bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Kişi taslağı portalda kaydettiğini bildirir: kalem bundan sonra yeniden doldurulmaz."""
    saklama.kilitle(bag, sirket.id)
    _kalem(istek, bag, sirket, govde.referans)
    son = kayit.son_olay(bag, sirket.id, govde.referans)
    if son == "kaydedildi":
        raise UygulamaHatasi(409, "iade_portal_zaten_kaydedildi", "Bu kalemin taslağının portalda kaydedildiği bildirilmiş")
    if son == "kayit_belirsiz":
        raise UygulamaHatasi(409, "iade_portal_kayit_belirsiz", "Bu kalemde 'Kaydet'in sonucu belirsiz; önce portala bakıp karar verin")
    kayit.ekle(bag, sirket.id, govde.referans, "kaydedildi", "", kullanici.id)
    denetim.yaz(bag, "iade_portal_kaydedildi", nesne=f"iade:{sirket.kod}:{govde.referans}", ayrinti={}, **_kim(kullanici, istek))
    bag.commit()
    return _govde(istek, robot_al(istek), bag, sirket)


@yonlendirici.post("/api/iade/portal/kayit-geri-al", dependencies=[Depends(portal_acik)])
def kaydi_geri_al(govde: KalemIstegi, istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
                  bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """"Portalda kaydedildi" bilgisini geri alır (taslak portalda silindiyse): kalem yeniden doldurulabilir."""
    saklama.kilitle(bag, sirket.id)
    if not kayit.kaydedildi_mi(bag, sirket.id, govde.referans):
        raise UygulamaHatasi(409, "iade_portal_kayit_yok", "Bu kalem için 'portalda kaydedildi' bilgisi yok")
    kayit.ekle(bag, sirket.id, govde.referans, "geri_alindi", "", kullanici.id)
    denetim.yaz(bag, "iade_portal_kayit_geri_alindi", nesne=f"iade:{sirket.kod}:{govde.referans}", ayrinti={}, **_kim(kullanici, istek))
    bag.commit()
    return _govde(istek, robot_al(istek), bag, sirket)


@yonlendirici.get("/api/iade/portal/tani", dependencies=[Depends(portal_acik)])
def tani(istek: Request, kullanici: Kullanici = Depends(YAZAN)) -> Response:  # noqa: ARG001 — yalnız yetki denetimi
    """Son tanılama dosyası: sayfanın yapısı ve adımların nedenleri; alanlara yazılmış değerler YOK. Kişi indirir, kendisi iletir."""
    veri = robot_al(istek).tani()
    if veri is None:
        raise UygulamaHatasi(404, "iade_portal_tani_yok", "Henüz tanılama dosyası yok")
    ad = f"parity-portal-tani-{datetime.now():%Y%m%d-%H%M}.json"
    return Response(json.dumps(veri, ensure_ascii=False, indent=1).encode("utf-8"), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{ad}"', "Cache-Control": "no-store"})
