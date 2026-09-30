"""
Sonucu etkileyen ayarlar (T-16) — GET /api/ayarlar (oturum açmış herkes), PUT /api/ayarlar (yalnız yönetici).

- tolerans ("0.00", eksi olamaz; kuruştan küçük hane yok), tarihBazi (islem · valor), kesimSaati ("HH:MM"),
  onayKademesi (uc · tek; T-62: tek kademede hazırlayanın onayı günü kapatır — verilmezse mevcut kalır).
- Değişiklik denetim kaydına önceki ve yeni değerleriyle yazılır; kapanmamış günler kendiliğinden yeniden hesaplanır
  (eski ayarla çıkmış sonuç geçerli kalmaz, onayları düşer); kapanmış günler kendi ayarlarıyla kalır.
- Değişiklik ayar kilidini tekil alır (gun_durumu.ayarlari_kilitle): o an süren bir ilk hesaplama kaydedilene kadar bekler
  ve onu da yeniler (GPT S6).
"""

from __future__ import annotations

import re
from datetime import time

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


class AyarIstegi(BaseModel):
    tolerans: str
    tarihBazi: str
    kesimSaati: str
    onayKademesi: str | None = None


def _ayarlar(bag: psycopg.Connection) -> dict[str, str]:
    tolerans, tarih_bazi, kesim, kademe = bag.execute("SELECT tolerans, tarih_bazi, kesim_saati, onay_kademesi FROM ayarlar").fetchone()
    return {"tolerans": duz_yaz(tolerans), "tarihBazi": tarih_bazi, "kesimSaati": kesim.strftime("%H:%M"), "onayKademesi": kademe}


@yonlendirici.get("/api/ayarlar")
def ayarlari_getir(_: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, str]:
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
    ayarlari_kilitle(bag)  # GPT S6: süren hesaplamalar kaydedilsin, sonra hepsi yeni ayarla yenilensin
    once = _ayarlar(bag)
    kademe = govde.onayKademesi or once["onayKademesi"]
    if kademe not in ("tek", "uc"):
        raise UygulamaHatasi(422, "ayar_gecersiz", "Onay kademesi tek ya da uc olmalı")
    bag.execute("UPDATE ayarlar SET tolerans = %s, tarih_bazi = %s, kesim_saati = %s, onay_kademesi = %s, guncelleyen_id = %s, guncellendi = now()",
                (tolerans, govde.tarihBazi, time(int(saat.group(1)), int(saat.group(2))), kademe, kullanici.id))
    sonra = _ayarlar(bag)
    yenilenen: list[str] = []
    if sonra != once:
        denetim.yaz(bag, "ayarlar_degisti", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne="ayarlar",
                    ayrinti={"once": once, "sonra": sonra}, adres=istemci_adresi(istek))
        yenilenen = [g.tarih.isoformat() for g in yeniden_hesapla(bag, "ayarlar değişti", kullanici, istemci_adresi(istek))]
    bag.commit()
    return {"ayarlar": sonra, "yenidenHesaplanan": yenilenen}
