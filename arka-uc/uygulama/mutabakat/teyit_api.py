"""
Hazine ve muhasebe teyidi adresleri (T-120) — kurallar teyit.py'de. Gün = şirket + tarih (T-36; şirket X-Sirket ya da ?sirket=KOD).

  POST   /api/gunler/{tarih}/teyit   {kaynak: teams|eposta}   iki ekibin teyidini tek işlemde kaydeder (hazırlayan, yönetici) — 201
  DELETE /api/gunler/{tarih}/teyit                            teyidi geri alır: iki ekip birden düşer, geçerli sonuç onaylarıyla düşer — 204

POST cevabı: gün alanları + `oklar` (gecerli_oklar) + `teyit` + `teyitDustu`; ekran kartı bununla hemen yeşile çevirir, günün
yenilemesini beklemez (T-109 ara hâl; yenileme günün bütün dosyalarını yeniden okur). Hata kodları: 422 kaynak_gecersiz ·
409 gun_kapali · 409 teyit_zaten_var · 404 teyit_yok · 403 yetki_yok (kontrol eden / onaylayan). Her yazma denetim kaydında.
Eski uç (onay_api.py: POST /ok {ekip, bildiren}, DELETE /ok/{ekip}) çalışmaya devam eder; ekran yalnız bu dosyadaki /teyit uçlarını kullanır.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from ..kullanicilar import Kullanici
from ..oturum import istemci_adresi, rol_gerekli
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .gun import Gun
from .gun_durumu import gecerli_oklar
from .teyit import teyit_alanlari, teyit_geri_al, teyit_ver

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")  # OK'yi kaydedenlerin aynısı (onay_api.YAZAN)


class TeyitIstegi(BaseModel):
    kaynak: str = Field(max_length=20)  # teams | eposta (teyit.KAYNAKLAR); değer gövdede denetlenir: kod kaynak_gecersiz olsun


@yonlendirici.post("/api/gunler/{tarih}/teyit", status_code=201)
def teyit_kaydet(govde: TeyitIstegi, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                 bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    teyit_ver(bag, gun, kullanici, govde.kaynak, istemci_adresi(istek))
    oklar = gecerli_oklar(bag, gun)
    cevap = {**gun.disari(), "oklar": oklar, **teyit_alanlari(bag, gun, oklar)}  # commit'ten ÖNCE, gün kilitliyken (api.gunu_sifirla gibi)
    bag.commit()
    return cevap


@yonlendirici.delete("/api/gunler/{tarih}/teyit", status_code=204)
def teyidi_geri_al(istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                   bag: psycopg.Connection = Depends(baglanti)) -> Response:
    teyit_geri_al(bag, gun, kullanici, istemci_adresi(istek))
    bag.commit()
    return Response(status_code=204)
