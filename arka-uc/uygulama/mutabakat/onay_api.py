"""
OK ve onay adresleri (T-16). Gün = şirket + tarih (T-36; şirket X-Sirket başlığı ya da ?sirket=KOD ile).

  POST   /api/gunler/{tarih}/ok           {ekip: hazine|muhasebe, bildiren}  OK'yi kaydeder (hazırlayan, yönetici)
  DELETE /api/gunler/{tarih}/ok/{ekip}                                       OK'yi geri alır; günün sonucu geçersiz olur
  POST   /api/gunler/{tarih}/onay         {aciklama?}                        sıradaki kademede onaylar (o rol)

OK, o anki günün dosya özetleriyle kaydedilir. Kapalı günde (son onay verilmiş) OK kaydedilemez, geri alınamaz.
T-120: OK artık "hazine ve muhasebeden bilgi aldım" teyididir; ekran tek tık yolu kullanır (teyit_api.py: iki ekip tek işlemde,
nereden Teams / E-posta). Bu iki OK ucu eski kurulum betikleri ve testler için çalışmaya devam eder; yazdıkları satır aynı tablodadır,
iki ekibin OK'si geçerliyse teyit vardır. OK karşılaştırmanın ön şartı DEĞİLDİR (calistirma.py); günü kapatan ilk onayın şartıdır.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import gecerli_kullanici, istemci_adresi, rol_gerekli
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .gun import Gun
from .gun_durumu import EKIPLER, GunKapali, gecerli_oklar, gunu_boz, kapaliysa_dur
from .onaylar import onayla

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")


class OkIstegi(BaseModel):
    ekip: str
    bildiren: str = Field(min_length=1, max_length=200)


class OnayIstegi(BaseModel):
    aciklama: str = Field(default="", max_length=1000)
    calisma: int  # ekranda görülen çalıştırma (GPT S2): değiştiyse onay reddedilir


def _kapaliysa_409(bag: psycopg.Connection, gun: Gun) -> None:
    try:
        kapaliysa_dur(bag, gun)
    except GunKapali as hata:
        raise UygulamaHatasi(409, "gun_kapali", str(hata)) from None


@yonlendirici.post("/api/gunler/{tarih}/ok", status_code=201)
def ok_kaydet(govde: OkIstegi, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
              bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    if govde.ekip not in EKIPLER:
        raise UygulamaHatasi(422, "ekip_gecersiz", "Ekip hazine ya da muhasebe olmalı")
    _kapaliysa_409(bag, gun)
    if govde.ekip in gecerli_oklar(bag, gun):
        raise UygulamaHatasi(409, "ok_zaten_var", "Bu ekibin OK'si zaten kayıtlı; değiştirmek için önce geri alın")
    ozetler = [o for (o,) in bag.execute("SELECT d.ozet FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id WHERE g.sirket_id = %s "
                                          "AND g.tarih = %s ORDER BY d.id", (gun.sirket_id, gun.tarih)).fetchall()]
    bag.execute("INSERT INTO gun_ok (sirket_id, tarih, ekip, bildiren, kaydeden_id, dosya_ozetleri, kaydeden_ad_soyad) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",  # T-89: kaydedenin o anki ad soyadı kayda (teyit.teyit_ver ile aynı)
                (gun.sirket_id, gun.tarih, govde.ekip, govde.bildiren.strip(), kullanici.id, Jsonb(ozetler), kullanici.ad_soyad[:200]))
    denetim.yaz(bag, "ok_kaydedildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "ekip": govde.ekip, "bildiren": govde.bildiren.strip(), "dosya_sayisi": len(ozetler)},
                adres=istemci_adresi(istek))
    bag.commit()
    return {**gun.disari(), "oklar": gecerli_oklar(bag, gun)}


@yonlendirici.delete("/api/gunler/{tarih}/ok/{ekip}", status_code=204)
def ok_geri_al(ekip: str, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
               bag: psycopg.Connection = Depends(baglanti)) -> Response:
    _kapaliysa_409(bag, gun)
    if bag.execute("UPDATE gun_ok SET durum = 'dustu', dusme_nedeni = 'geri alındı' WHERE sirket_id = %s AND tarih = %s AND ekip = %s "
                   "AND durum = 'gecerli' RETURNING 1", (gun.sirket_id, gun.tarih, ekip)).fetchone() is None:
        raise UygulamaHatasi(404, "ok_yok", "Bu ekibin geçerli OK'si yok")
    denetim.yaz(bag, "ok_geri_alindi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "ekip": ekip}, adres=istemci_adresi(istek))
    gunu_boz(bag, gun, f"{ekip} OK'si geri alındı", kullanici, istemci_adresi(istek), oklar_da=False)
    bag.commit()
    return Response(status_code=204)


@yonlendirici.post("/api/gunler/{tarih}/onay")
def onay_ver(govde: OnayIstegi, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
             bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    durum = onayla(bag, gun, kullanici, govde.aciklama, istemci_adresi(istek), gorulen_calisma=govde.calisma)
    bag.commit()
    return durum
