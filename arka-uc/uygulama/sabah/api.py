"""
Sabah tek tuş ucu (T-135) — POST /api/gunler/{tarih}/sabah-baslat (hazırlayan, yönetici; öteki roller 403).

- Ayar SABAH_TEK_TUS kapalıyken uç yok gibidir: 404 bulunamadi, oturum ve şirket denetiminden ÖNCE (eksik_ekstre_api.py deseni).
- Akış sabah/akis.py'de; burada yetki, aynı günün ikinci kez başlatılmasının önü, hata eşlemesi ve başarısız denemenin denetim kaydı.
- Aynı gün (şirket + tarih) birincisi sürerken yeniden başlatılırsa 409 sabah_suruyor (süreç içi kilit: masaüstü paketi ve kutu tek
  süreçle çalışır). Bittikten sonra yeniden başlatmak güvenlidir: aynı e-posta ikinci kez kaydedilmez, yüklenmez (secim.py).
- Posta kaynağının hataları kendi koduyla döner: outlook_yok · outlook_acilamadi 503, posta_okunamadi 502, posta_kutusu_yok ·
  posta_klasoru_yok 409, gun_klasoru_yazilamadi 500. Başarısız her deneme günlüğe (kod ve kısa neden; adres yok) ve denetim kaydına
  (sabah_baslatilamadi: kaynak türü, kod) yazılır; günün reddi (409 gun_kapali) de öyle.
- Uzun sürebilir (e-postalar + görüntüden okunan PDF'ler + karşılaştırma): ekran uzun zaman aşımıyla bekler, ilerlemeyi
  GET /api/gunler/{tarih}/ilerleme'den yoklar (mutabakat/api.py).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request

from .. import denetim, takvim
from ..ayarlar import Ayarlar
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..mutabakat.gun import Gun
from ..oturum import istemci_adresi, rol_gerekli
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from . import kaynak as k
from .akis import sabahi_baslat
from .ayar import acik_mi
from .kaynak import PostaHatasi, PostaKaynagi
from .klasor_kaynagi import KlasorKaynagi
from .outlook import OutlookKaynagi

gunluk = logging.getLogger("parity.sabah")
yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")
_SURENLER: set[tuple[int, str]] = set()
_KILIT = threading.Lock()


def kaynak_kur(ayarlar: Ayarlar, outlook_al: Callable[[], Any] | None = None) -> PostaKaynagi:
    """POSTA_KAYNAGI'na göre kaynak. `outlook_al`: testlerin sahte COM'u (`app.state.outlook_al`); None = bu bilgisayarın Outlook'u."""
    if ayarlar.posta_kaynagi == "klasor":
        return KlasorKaynagi(ayarlar.posta_klasoru)
    return OutlookKaynagi(ayarlar.outlook_posta_kutusu, ayarlar.outlook_klasoru, uygulama_al=outlook_al)


def sabah_acik(istek: Request) -> None:
    """Bağımlılık: ayar kapalıysa adres yok (404) — oturum ve şirket denetiminden önce."""
    if not acik_mi(istek.app.state.ayarlar):
        raise UygulamaHatasi(404, "bulunamadi", "Sabah tek tuş açık değil (ayar SABAH_TEK_TUS)")


@contextmanager
def _tek_baslatma(gun: Gun) -> Iterator[None]:
    anahtar = (gun.sirket_id, gun.tarih.isoformat())
    with _KILIT:
        if anahtar in _SURENLER:
            raise UygulamaHatasi(409, "sabah_suruyor", "Bu gün için sabah toplama zaten sürüyor; bitince sonucu görünür")
        _SURENLER.add(anahtar)
    try:
        yield
    finally:
        with _KILIT:
            _SURENLER.discard(anahtar)


def _uygulama_hatasi(hata: PostaHatasi) -> UygulamaHatasi:
    """Kaynağın hatası → tek hata biçimi. Kodlar AÇIKÇA yazılı: ekranın hata sözlüğü testi (arayuz testler/hataKodlari.test.ts) sunucu
    kaynağındaki kodları bu yazımdan sayar; karşılıksız kod ekranda "beklenmeyen hata"ya düşerdi."""
    if hata.kod == k.OUTLOOK_YOK:
        return UygulamaHatasi(503, "outlook_yok", hata.mesaj)
    if hata.kod == k.OUTLOOK_ACILAMADI:
        return UygulamaHatasi(503, "outlook_acilamadi", hata.mesaj)
    if hata.kod == k.POSTA_KUTUSU_YOK:
        return UygulamaHatasi(409, "posta_kutusu_yok", hata.mesaj)
    if hata.kod == k.POSTA_KLASORU_YOK:
        return UygulamaHatasi(409, "posta_klasoru_yok", hata.mesaj)
    if hata.kod == k.POSTA_OKUNAMADI:
        return UygulamaHatasi(502, "posta_okunamadi", hata.mesaj)
    if hata.kod == k.POSTA_KAYDEDILEMEDI:
        return UygulamaHatasi(500, "posta_kaydedilemedi", hata.mesaj)
    if hata.kod == k.GUN_KLASORU_YAZILAMADI:
        return UygulamaHatasi(500, "gun_klasoru_yazilamadi", hata.mesaj)
    gunluk.error("sabah: tanımsız posta hatası kodu %s", hata.kod)
    return UygulamaHatasi(500, "ic_hata", "Beklenmeyen bir hata oluştu")


@yonlendirici.post("/api/gunler/{tarih}/sabah-baslat", dependencies=[Depends(sabah_acik)])
def sabah_baslat(istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                 bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Günün sabah akışı (sabah/akis.py); cevap: sayılar, maskeli göndericiler, hata kodları, karşılaştırmanın durumu."""
    ayarlar = istek.app.state.ayarlar
    kaynak = kaynak_kur(ayarlar, getattr(istek.app.state, "outlook_al", None))
    adres = istemci_adresi(istek)
    with _tek_baslatma(gun):
        try:
            return sabahi_baslat(bag, gun, kullanici, adres, ayarlar, kaynak, takvim.tatiller(bag))
        except PostaHatasi as hata:
            cevap = _uygulama_hatasi(hata)
        except UygulamaHatasi as hata:
            cevap = hata
        bag.rollback()
        gunluk.warning("sabah: %s başlatılamadı — %s: %s", gun.etiket, cevap.kod, cevap.mesaj)
        denetim.yaz(bag, "sabah_baslatilamadi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                    ayrinti={**gun.denetim(), "kaynak": kaynak.tur, "kod": cevap.kod}, adres=adres)
        bag.commit()
        raise cevap
