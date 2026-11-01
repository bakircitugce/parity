"""
Talimatları klasörden alma ucu (T-201) — POST /api/gunler/{tarih}/talimatlar/topla

- Ayar TALIMAT_KLASORU boşken uç yok gibidir: 404 bulunamadi, oturum ve şirket denetiminden ÖNCE (sabah/api.py deseni).
- Yazan rol (hazırlayan, yönetici): elle yüklemeyle aynı yetki. Kapalı günde dosya_al 409 gun_kapali verir (gün kilidi orada).
- Başarısız deneme (klasör yok, liste yok, gün kapalı) denetim kaydına ve günlüğe (kod; dosya adı yok), sonra aynı hata ekrana.
- İş sürerken aynı güne ikinci istek beklemez: dosya_al aynı içeriği bir kez saklar (aynı dosya kuralı), ikinci istek "zaten gündeydi" der.
"""

from __future__ import annotations

import logging

import psycopg
from fastapi import APIRouter, Depends, Request

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import istemci_adresi, rol_gerekli
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .gun import Gun
from .talimat_toplama import topla

gunluk = logging.getLogger("parity.talimat")
yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")


def klasor_tanimli(istek: Request) -> None:
    """Bağımlılık: ayar boşsa adres yok (404) — oturum ve şirket denetiminden önce."""
    if not istek.app.state.ayarlar.talimat_klasoru:
        raise UygulamaHatasi(404, "bulunamadi", "Talimat klasörü tanımlı değil (ayar TALIMAT_KLASORU)")


@yonlendirici.post("/api/gunler/{tarih}/talimatlar/topla", dependencies=[Depends(klasor_tanimli)])
def talimatlari_topla(istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                      bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    adres = istemci_adresi(istek)
    try:
        return topla(bag, gun, kullanici, adres, istek.app.state.ayarlar)
    except UygulamaHatasi as hata:
        bag.rollback()
        gunluk.warning("talimat klasörü: %s toplanamadı — %s", gun.etiket, hata.kod)
        denetim.yaz(bag, "talimatlar_toplanamadi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                    ayrinti={**gun.denetim(), "kod": hata.kod}, adres=adres)
        bag.commit()
        raise
