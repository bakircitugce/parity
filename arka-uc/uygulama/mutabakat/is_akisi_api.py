"""
İş akışı adresleri (T-27):

  POST /api/gunler/{tarih}/geri-gonder   {aciklama, calisma}   sırası gelen kontrol eden / onaylayan notla geri gönderir
  GET  /api/gelen-isler                               oturumdaki kişinin üzerindeki işler ("bana gelenler")

Kurallar is_akisi.py'de. Geri gönderme denetim kaydına yazılır; kapalı günde yapılamaz (409 onay_tamam).
Gün = şirket + tarih (T-36). "Bana gelenler" şirket söylenmezse kişinin görebildiği bütün şirketleri kapsar; her iş `sirket` taşır.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..kullanicilar import Kullanici
from ..oturum import gecerli_kullanici, istemci_adresi
from ..sirketler import Sirket, gorunen_sirketler, gunu_coz
from ..veritabani import baglanti
from .gun import Gun
from .is_akisi import geri_gonder, gelen_isler

yonlendirici = APIRouter()


class GeriGondermeIstegi(BaseModel):
    aciklama: str = Field(default="", max_length=1000)
    calisma: int  # ekranda görülen çalıştırma (GPT S2)


@yonlendirici.post("/api/gunler/{tarih}/geri-gonder")
def geri_gonderme(govde: GeriGondermeIstegi, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
                  bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    sonuc = geri_gonder(bag, gun, kullanici, govde.aciklama, istemci_adresi(istek), gorulen_calisma=govde.calisma)
    bag.commit()
    return sonuc


@yonlendirici.get("/api/gelen-isler")
def bana_gelenler(kullanici: Kullanici = Depends(gecerli_kullanici), sirketler: list[Sirket] = Depends(gorunen_sirketler),
                  bag: psycopg.Connection = Depends(baglanti)) -> list[dict[str, object]]:
    return gelen_isler(bag, kullanici, [s.id for s in sirketler])
