"""
Sonucu etkileyen ayarlar (T-16) — GET /api/ayarlar (oturum açmış herkes), PUT /api/ayarlar (yalnız yönetici).

- tolerans ("0.00", eksi olamaz; kuruştan küçük hane yok), tarihBazi (islem · valor), kesimSaati ("HH:MM"),
  onayKademesi (uc · tek; T-62: tek kademede hazırlayanın onayı günü kapatır — verilmezse mevcut kalır).
- Değişiklik denetim kaydına önceki ve yeni değerleriyle yazılır; kapanmamış günler kendiliğinden yeniden hesaplanır
  (eski ayarla çıkmış sonuç geçerli kalmaz, onayları düşer); kapanmış günler kendi ayarlarıyla kalır.
- Değişiklik ayar kilidini tekil alır (gun_durumu.ayarlari_kilitle): o an süren bir ilk hesaplama kaydedilene kadar bekler
  ve onu da yeniler (GPT S6).
- genisExcelYalnizYonetici (T-116 2. adım, göç 0025; verilmezse mevcut kalır; true/false dışı değer 422 ayar_gecersiz):
  açıkken günün mutabakat raporunu (geniş Excel) yalnız yönetici indirir (rapor/api.py 403), ekranda kart gizlenir; standart
  Excel ve kanıt paketi etkilenmez. Bu bayrak SONUCU ETKİLEMEZ: yalnız o değiştiyse ayar kilidi alınmaz, günler yeniden
  hesaplanmaz, onaylar düşmez — denetim kaydı ("ayarlar_degisti", önce/sonra) yine yazılır.
- gunYenidenAcma (T-106, göç 0027; varsayılan kapalı — yeni özellik kapalı başlar): açıkken hazırlayan ve yönetici kapanmış günü
  nedenini yazarak yeniden açabilir (mutabakat/yeniden_acma.py). Bayrak kuralları genisExcelYalnizYonetici'nin aynısı: verilmezse
  mevcut kalır, true/false dışı 422 ayar_gecersiz, sonucu etkilemez (kilit yok, yeniden hesaplama yok), değişikliği denetim kaydında.
- ayRaporuYalnizYonetici (T-155, göç 0031; varsayılan kapalı = herkes indirir): açıkken ayın Excel raporunu yalnız yönetici indirir
  (rapor/api.py 403), Aylık sayfasında düğme gizlenir. Bayrak kuralları gunYenidenAcma'nın aynısı.
"""

from __future__ import annotations

import re
from datetime import time
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from . import denetim
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .mutabakat.calistirma import yeniden_hesapla
from .mutabakat.gun_durumu import ayarlari_kilitle
from .oturum import gecerli_kullanici, istemci_adresi, rol_gerekli
from .para import TutarHatasi, duz_yaz, tutar_coz
from .veritabani import baglanti

yonlendirici = APIRouter()
_SAAT = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
# Karşılaştırmanın sonucuna giren ayarlar: biri değişince kapanmamış günler yeniden hesaplanır (bayrak bu kümede DEĞİL)
_SONUCU_ETKILEYEN = ("tolerans", "tarihBazi", "kesimSaati", "onayKademesi")


class AyarIstegi(BaseModel):
    tolerans: str
    tarihBazi: str
    kesimSaati: str
    onayKademesi: str | None = None
    # Any: "true" metni ya da 1 sayısı sessizce bool'a çevrilmesin; bool değilse 422 ayar_gecersiz (aşağıda denetlenir)
    genisExcelYalnizYonetici: Any = None
    gunYenidenAcma: Any = None  # T-106: aynı kural (bool değilse 422; verilmezse mevcut kalır)
    ayRaporuYalnizYonetici: Any = None  # T-155: aynı kural


def _ayarlar(bag: psycopg.Connection, kilitle: bool = False) -> dict[str, object]:
    """Ayarların dışa biçimi. `kilitle`: satır işlem bitene kadar kilitlenir (FOR UPDATE) — iki eşzamanlı PUT sıralanır; "önce"
    kaydı ve güncelleme aynı satır hâline dayanır (bayrak yolu ayar kilidini almaz, sıralamayı bu sağlar)."""
    satir = bag.execute("SELECT tolerans, tarih_bazi, kesim_saati, onay_kademesi, genis_excel_yalniz_yonetici, gun_yeniden_acma, "
                        "ay_raporu_yalniz_yonetici FROM ayarlar" + (" FOR UPDATE" if kilitle else "")).fetchone()
    tolerans, tarih_bazi, kesim, kademe, genis, yeniden_acma, ay_raporu = satir
    return {"tolerans": duz_yaz(tolerans), "tarihBazi": tarih_bazi, "kesimSaati": kesim.strftime("%H:%M"), "onayKademesi": kademe,
            "genisExcelYalnizYonetici": bool(genis), "gunYenidenAcma": bool(yeniden_acma), "ayRaporuYalnizYonetici": bool(ay_raporu)}


def _bayrak(deger: object, mevcut: object, ad: str) -> bool:
    """Açık / kapalı ayarın yeni değeri: verilmezse (None) mevcut kalır; bool değilse 422 ayar_gecersiz ("true" metni, 1 sayısı da)."""
    if deger is None:
        return bool(mevcut)
    if not isinstance(deger, bool):
        raise UygulamaHatasi(422, "ayar_gecersiz", f"{ad} true ya da false olmalı")
    return deger


@yonlendirici.get("/api/ayarlar")
def ayarlari_getir(_: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    return _ayarlar(bag)


@yonlendirici.put("/api/ayarlar")
def ayarlari_degistir(govde: AyarIstegi, istek: Request, kullanici: Kullanici = Depends(rol_gerekli("yonetici")),
                      bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    try:
        tolerans = tutar_coz(govde.tolerans, "en")
    except TutarHatasi:
        raise UygulamaHatasi(422, "ayar_gecersiz", "Tolerans 0.00 biçiminde olmalı") from None
    saat = _SAAT.fullmatch(govde.kesimSaati.strip())
    if tolerans < 0 or govde.tarihBazi not in ("islem", "valor") or not saat:
        raise UygulamaHatasi(422, "ayar_gecersiz", "Tolerans eksi olamaz; tarih bazı islem ya da valor; kesim saati SS:DD")
    if govde.genisExcelYalnizYonetici is not None and not isinstance(govde.genisExcelYalnizYonetici, bool):
        raise UygulamaHatasi(422, "ayar_gecersiz", "Ayrıntılı Excel yetkisi true ya da false olmalı")
    _bayrak(govde.gunYenidenAcma, False, "Günü yeniden açma")  # T-106: değer kilitten ÖNCE denetlenir (genis ile aynı sıra)
    _bayrak(govde.ayRaporuYalnizYonetici, False, "Ay raporu yetkisi")  # T-155: aynı sıra
    once = _ayarlar(bag, kilitle=True)
    kademe = govde.onayKademesi or once["onayKademesi"]
    if kademe not in ("tek", "uc"):
        raise UygulamaHatasi(422, "ayar_gecersiz", "Onay kademesi tek ya da uc olmalı")
    genis = once["genisExcelYalnizYonetici"] if govde.genisExcelYalnizYonetici is None else govde.genisExcelYalnizYonetici
    yeniden_acma = _bayrak(govde.gunYenidenAcma, once["gunYenidenAcma"], "Günü yeniden açma")
    ay_raporu = _bayrak(govde.ayRaporuYalnizYonetici, once["ayRaporuYalnizYonetici"], "Ay raporu yetkisi")
    bag.execute("UPDATE ayarlar SET tolerans = %s, tarih_bazi = %s, kesim_saati = %s, onay_kademesi = %s, genis_excel_yalniz_yonetici = %s, "
                "gun_yeniden_acma = %s, ay_raporu_yalniz_yonetici = %s, guncelleyen_id = %s, guncellendi = now()",
                (tolerans, govde.tarihBazi, time(int(saat.group(1)), int(saat.group(2))), kademe, genis, yeniden_acma, ay_raporu,
                 kullanici.id))
    sonra = _ayarlar(bag)
    yenilenen: list[str] = []
    if sonra != once:
        denetim.yaz(bag, "ayarlar_degisti", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne="ayarlar",
                    ayrinti={"once": once, "sonra": sonra}, adres=istemci_adresi(istek))
        if any(sonra[ad] != once[ad] for ad in _SONUCU_ETKILEYEN):  # yalnız bayrak değiştiyse: kilit yok, yeniden hesaplama yok
            ayarlari_kilitle(bag)  # GPT S6: süren hesaplamalar kaydedilsin, sonra hepsi yeni ayarla yenilensin (kayıt bizde, görünmez)
            yenilenen = [g.tarih.isoformat() for g in yeniden_hesapla(bag, "ayarlar değişti", kullanici, istemci_adresi(istek))]
    bag.commit()
    return {"ayarlar": sonra, "yenidenHesaplanan": yenilenen}
