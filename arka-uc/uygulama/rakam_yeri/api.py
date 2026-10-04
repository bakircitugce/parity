"""
Rakamın yeri adresleri (T-132) — yalnız ayar KAYNAK_GOSTERIMI açıkken; kapalıyken adresler yok gibidir (404 bulunamadi).

  GET /api/gunler/{tarih}/rakam-yeri?calisma=N&hesap=IBAN&alan=kapanis|acilis     rakamın yeri (JSON)
  GET /api/gunler/{tarih}/rakam-yeri?calisma=N&hareket=K                          bir hareketin tutarının yeri (farkın izi, T-126)
  GET /api/gunler/{tarih}/rakam-yeri/sayfa.png?…aynı sorgu…                       işaretli sayfa görüntüsü (yalnız PDF kaynakta)

Cevap: gün, çalıştırma, alan, tutar (düz metin), belge (ad, biçim) ve yer (yer.py: gösterim, işaret, neden, sayfa, kutu, satırlar).
Yetki günün adresleriyle AYNI: oturum (401) ve günün şirketi (başka şirket 403 sirket_yetkisi_yok — gunu_coz); çalıştırma o günün
değilse ya da rakamın o çalıştırmada belgede kaynağı yoksa 404 rakam_kaynagi_yok. Sorgu ya hesap + alan ya da hareket taşır
(ikisi birden ya da hiçbiri 422 gecersiz_istek). Kaynak PDF değilse görüntü yok: 404 sayfa_resmi_yok (ekran satırları JSON'dan
gösterir); sayfa çizilemezse 409 sayfa_cizilemedi. Yalnız okur, denetim kaydı yazmaz (bkz. sorgu.py).
"""

from __future__ import annotations

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from ..hatalar import UygulamaHatasi
from ..mutabakat.gun import Gun
from ..para import duz_yaz
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from . import okuma, resim, sorgu
from .govde import acik_mi

yonlendirici = APIRouter()


def ayar_acik(istek: Request) -> None:
    """Bağımlılık: ayar kapalıysa adres yok (404) — öteki denetimlerden önce."""
    if not acik_mi(istek):
        raise UygulamaHatasi(404, "bulunamadi", "Rakamın yeri gösterimi açık değil (ayar KAYNAK_GOSTERIMI)")


def _hedef(bag: psycopg.Connection, gun: Gun, calisma: int, hesap: str | None, alan: str | None, hareket: int | None) -> sorgu.Hedef:
    hesapli = hesap is not None and alan is not None
    if (hareket is not None and (hesap is not None or alan is not None)) or (hareket is None and not hesapli):
        raise UygulamaHatasi(422, "gecersiz_istek", "Sorgu ya hesap ve alan ya da hareket taşır")
    sorgu.calismayi_dogrula(bag, gun, calisma)
    if hareket is not None:
        return sorgu.hareketin_rakami(bag, calisma, hareket)
    return sorgu.hesabin_rakami(bag, calisma, hesap, alan)  # type: ignore[arg-type]


@yonlendirici.get("/api/gunler/{tarih}/rakam-yeri", dependencies=[Depends(ayar_acik)])
def rakam_yeri(calisma: int, hesap: str | None = None, alan: Literal["kapanis", "acilis"] | None = None, hareket: int | None = None,
               gun: Gun = Depends(gunu_coz), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    hedef = _hedef(bag, gun, calisma, hesap, alan, hareket)
    yer = okuma.yer_bul_onbellekli(hedef.icerik, hedef.istenen)
    return {**gun.disari(), "calisma": calisma, "alan": hedef.istenen.alan, "tutar": duz_yaz(hedef.istenen.deger),
            "belge": {"ad": hedef.dosya_adi, "bicim": hedef.istenen.bicim}, **yer.disari()}


@yonlendirici.get("/api/gunler/{tarih}/rakam-yeri/sayfa.png", dependencies=[Depends(ayar_acik)])
def sayfa_resmi(calisma: int, hesap: str | None = None, alan: Literal["kapanis", "acilis"] | None = None, hareket: int | None = None,
                gun: Gun = Depends(gunu_coz), bag: psycopg.Connection = Depends(baglanti)) -> Response:
    hedef = _hedef(bag, gun, calisma, hesap, alan, hareket)
    yer = okuma.yer_bul_onbellekli(hedef.icerik, hedef.istenen)
    if yer.gosterim != "sayfa" or yer.sayfa is None:
        raise UygulamaHatasi(404, "sayfa_resmi_yok", "Bu rakamın kaynağı bir PDF sayfası değil")
    try:
        png = resim.ciz(hedef.icerik, yer)
    except resim.SayfaCizilemedi:
        raise UygulamaHatasi(409, "sayfa_cizilemedi", "Belgenin sayfası görüntüye çevrilemedi") from None
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})
