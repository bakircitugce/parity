"""
Resmî tatil listesi (T-38) — GET /api/tatiller (oturum açmış herkes), PUT /api/tatiller (yalnız yönetici).

- Liste [{tarih: "2026-10-29", ad: "Cumhuriyet Bayramı"}] biçimindedir; PUT listeyi bütünüyle değiştirir (eksik gün silinir).
- Hafta sonu listeye yazılmaz (zaten iş günü değil); aynı tarih iki kez verilemez; tarih YYYY-AA-GG.
- Değişiklik denetim kaydına eski/yeni sayı ve tarihlerle yazılır. Ekran (ana sayfa) listeyi varsayılan günü ve uyarıyı
  hesaplamak için okur; asıl kapı sunucudadır (takvim.is_gunu_degilse_dur).
"""

from __future__ import annotations

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import denetim, takvim
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .oturum import gecerli_kullanici, istemci_adresi, rol_gerekli
from .veritabani import baglanti

yonlendirici = APIRouter()


class Tatil(BaseModel):
    tarih: str
    ad: str = Field(default="", max_length=120)


class TatilListesi(BaseModel):
    tatiller: list[Tatil] = Field(max_length=400)


def _liste(bag: psycopg.Connection) -> list[dict[str, str]]:
    return [{"tarih": t.isoformat(), "ad": ad} for t, ad in bag.execute("SELECT tarih, ad FROM tatil ORDER BY tarih").fetchall()]


@yonlendirici.get("/api/tatiller")
def tatilleri_getir(_: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> list[dict[str, str]]:
    return _liste(bag)


@yonlendirici.put("/api/tatiller")
def tatilleri_degistir(govde: TatilListesi, istek: Request, kullanici: Kullanici = Depends(rol_gerekli("yonetici")),
                       bag: psycopg.Connection = Depends(baglanti)) -> list[dict[str, str]]:
    yeni: dict[date, str] = {}
    for t in govde.tatiller:
        try:
            tarih = date.fromisoformat(t.tarih.strip())
        except ValueError:
            raise UygulamaHatasi(422, "tatil_gecersiz", f"Tarih YYYY-AA-GG olmalı: {t.tarih!r}") from None
        if takvim.hafta_sonu_mu(tarih):
            raise UygulamaHatasi(422, "tatil_gecersiz", f"{tarih:%d.%m.%Y} hafta sonu; listeye yazılmaz")
        if tarih in yeni:
            raise UygulamaHatasi(422, "tatil_gecersiz", f"{tarih:%d.%m.%Y} iki kez verildi")
        yeni[tarih] = t.ad.strip()
    eski = _liste(bag)
    bag.execute("DELETE FROM tatil")
    for tarih, ad in sorted(yeni.items()):
        bag.execute("INSERT INTO tatil (tarih, ad) VALUES (%s, %s)", (tarih, ad))
    denetim.yaz(bag, "tatil_listesi_degisti", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne="tatil",
                ayrinti={"eski": [e["tarih"] for e in eski], "yeni": [t.isoformat() for t in sorted(yeni)]}, adres=istemci_adresi(istek))
    bag.commit()
    return _liste(bag)
