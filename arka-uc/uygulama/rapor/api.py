"""
Rapor adresleri (T-18) — oturum açmış herkes indirebilir; her indirme denetim kaydına yazılır.

  GET /api/gunler/{tarih}/rapor.xlsx?dil=tr|en&sirket=KOD   günün mutabakat raporu (Excel)
  GET /api/gunler/{tarih}/kanit.zip?sirket=KOD              kanıt paketi (rapor, sonuç CSV, kaynak dosyalar, denetim kaydı, özetler)
  GET /api/pano/donem/rapor.xlsx?bas&son&dil&sirket=KOD    pano dönem raporu (T-69): ekrandaki dönem analiziyle aynı sayılar, logolu

İşlem mutabakatı (T-42) açıkken (ayar ISLEM_MUTABAKATI) günün raporuna ve paketteki rapora Investment / Loan / FX sayfaları
girer. Gün için geçerli çalıştırma yoksa 404 calisma_yok. Dosya adı: mutabakat_PMPS_2026-09-25.xlsx / kanit_PMPS_2026-09-25.zip.
İndirme bağlantı olduğu için şirket başlıkla değil `?sirket=KOD` ile gelir (tek şirketli kullanıcıda gerekmez).
Marka (T-57): logo ve renkler MARKA_KLASORU'ndan (logo.png, marka.json) her indirmede okunur — günün raporu, kanıt paketi ve
pano raporu; marka dosyası değişirse rapor baytları da değişir (aynı marka + aynı çalıştırma → aynı dosya).
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date
from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..mutabakat.gun import Gun
from ..oturum import gecerli_kullanici, istemci_adresi
from ..pano_donem import donem_analizi, donemi_coz
from ..sirketler import Sirket, gorunen_sirketler, gunu_coz
from ..veritabani import baglanti
from .etiketler import dil_sec
from .excel import excel_olustur
from .paket import paket_olustur
from .pano_excel import pano_excel_olustur
from .stil import Marka, marka_coz
from .veri import denetim_satirlari, donem_onaylari, donem_tek_kademe_mi, kaynak_dosyalar, topla

yonlendirici = APIRouter()
gunluk = logging.getLogger("parity.rapor")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _veri(istek: Request, bag: psycopg.Connection, gun: Gun, dil: str = "tr"):  # type: ignore[no-untyped-def]
    """Raporun bilgisi; işlem mutabakatı (T-42) ayar ISLEM_MUTABAKATI açıkken eklenir (kapalıyken rapor bugünküyle aynı)."""
    veri = topla(bag, gun, dil, islem_mutabakati=istek.app.state.ayarlar.islem_mutabakati)
    if veri is None:
        raise UygulamaHatasi(404, "calisma_yok", "Bu gün için henüz mutabakat çalıştırılmadı")
    return veri


def _indir(icerik: bytes, ad: str, tur: str) -> Response:
    return Response(icerik, media_type=tur, headers={"Content-Disposition": f'attachment; filename="{ad}"', "Cache-Control": "no-store"})


def _marka_dosyasi(istek: Request, ad: str) -> bytes | None:
    """MARKA_KLASORU'ndaki dosya (logo.png, marka.json). Klasör tanımsız ya da dosya yoksa None; okunamazsa günlüğe yazılır
    (sessiz değil) ve rapor markasız (varsayılan renk, logosuz) yine iner."""
    klasor = istek.app.state.ayarlar.marka_klasoru
    if not klasor:
        return None
    yol = Path(klasor) / ad
    try:
        return yol.read_bytes() if yol.is_file() else None
    except OSError as hata:
        gunluk.warning("marka dosyası okunamadı (%s): %s", yol, hata)
        return None


def _logo(istek: Request) -> bytes | None:
    """Kurum logosu (MARKA_KLASORU/logo.png) — günün raporunda Özet (sağ üst) ve Daily Transactions (T-41), pano Özet'inde (sol üst)."""
    return _marka_dosyasi(istek, "logo.png")


def _marka(istek: Request) -> Marka:
    """Raporun renkleri (MARKA_KLASORU/marka.json → renkler; T-57 beyaz etiket): ekranla aynı dosya, kod değişmeden değişir."""
    return marka_coz(_marka_dosyasi(istek, "marka.json"))


@yonlendirici.get("/api/gunler/{tarih}/rapor.xlsx")
def rapor(istek: Request, dil: str = "tr", gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
          bag: psycopg.Connection = Depends(baglanti)) -> Response:
    veri = _veri(istek, bag, gun, dil_sec(dil))
    icerik = excel_olustur(veri, dil_sec(dil), _logo(istek), _marka(istek))
    denetim.yaz(bag, "rapor_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"calisma:{veri.calisma['id']}",
                ayrinti={**gun.denetim(), "dil": dil_sec(dil), "ozet": hashlib.sha256(icerik).hexdigest()}, adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"mutabakat_{gun.sirket_kodu}_{gun.tarih.isoformat()}.xlsx", XLSX)


@yonlendirici.get("/api/gunler/{tarih}/kanit.zip")
def kanit_paketi(istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
                 bag: psycopg.Connection = Depends(baglanti)) -> Response:
    veri = _veri(istek, bag, gun)
    icerik = paket_olustur(veri, kaynak_dosyalar(bag, gun), denetim_satirlari(bag, gun, veri), _logo(istek), _marka(istek))
    denetim.yaz(bag, "kanit_paketi_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"calisma:{veri.calisma['id']}", ayrinti={**gun.denetim(), "ozet": hashlib.sha256(icerik).hexdigest()},
                adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"kanit_{gun.sirket_kodu}_{gun.tarih.isoformat()}.zip", "application/zip")


@yonlendirici.get("/api/pano/donem/rapor.xlsx")
def pano_raporu(istek: Request, bas: date | None = None, son: date | None = None, dil: str = "tr",
                sirketler: list[Sirket] = Depends(gorunen_sirketler), kullanici: Kullanici = Depends(gecerli_kullanici),
                bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Pano dönem analizinin Excel raporu (T-69). Dönem ve şirket kapsamı GET /api/pano/donem ile aynı çözülür; sayılar aynı
    kaynaktan (pano_donem.donem_analizi) gelir, burada yeniden hesaplanmaz; logo ve renkler marka klasöründen (T-57); dönemin bütün
    çalıştırmaları tek kademe onaylıysa Günler'in boş kalacak iki onay sütunu gizlenir (T-57). Her indirme denetim kaydına yazılır."""
    dil = dil_sec(dil)
    idler = [s.id for s in sirketler]
    bas, son = donemi_coz(bag, idler, bas, son)
    donem = donem_analizi(bag, sirketler, bas, son, dil)
    icerik = pano_excel_olustur(donem, sirketler, donem_onaylari(bag, idler, bas, son), dil, _logo(istek), marka=_marka(istek),
                                tek_kademe=donem_tek_kademe_mi(bag, idler, bas, son))
    kapsam = "+".join(s.kod for s in sirketler)
    denetim.yaz(bag, "pano_raporu_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"donem:{kapsam}:{bas.isoformat()}:{son.isoformat()}",
                ayrinti={"sirketler": [s.kod for s in sirketler], "bas": bas.isoformat(), "son": son.isoformat(), "dil": dil,
                         "ozet": hashlib.sha256(icerik).hexdigest()}, adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"pano_{kapsam}_{bas.isoformat()}_{son.isoformat()}.xlsx", XLSX)
