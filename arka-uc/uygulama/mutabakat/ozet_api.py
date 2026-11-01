"""
Günün özeti adresi (T-128) — karşılaştırmanın tek paragraflık sade özeti; ekran Sonuç adımında ve Pano'da gösterir, kişi kopyalayıp
müdüre ya da e-postaya yapıştırır.

  GET /api/gunler/{tarih}/ozet?dil=tr|en&sirket=KOD   → {"tarih", "sirket", "calisma", "metin"}

Metni gun_ozeti.ozet_metni kurar (saf); burada yalnız girdileri toplanır, ekranın gördüğü kaynaklardan: sonuç satırları
(sorgular.sonuc_satirlari — GET …/sonuc ile aynı), çalıştırmanın uyarıları (sorgular.calisma_ozeti), ay sonu (ay_sonu.ay_sonu_alanlari —
gün gövdesindeki aySonu / aySonuAcikHesap ile aynı) ve işlem mutabakatı açıkken ay sonunun işlem denkliği
(ay_sonu_islem.ay_sonu_islem_alanlari — aySonuAcikIslem / aySonuIslemKontrol ile aynı; T-107). Günün geçerli çalıştırması yoksa 404 calisma_yok; oturumsuz 401 (rapor adresleri
gibi gunu_coz + gecerli_kullanici: başka şirketin günü 403). Yalnız okuma: denetim kaydı yazılmaz (kopyalama ekranda olur, sunucuya
gitmez). Metin istenen dilde (varsayılan tr); "calisma" metnin hangi karşılaştırmadan kurulduğunu söyler.
Tekrar eden fark (T-133, ayar TEKRAR_EDEN_FARK) açıkken FARK satırlarına sonuç gövdesindekiyle aynı "tekrarEdenFark" eklenir
(tekrar_fark_govde.py) ve özet fark kaleminin sonunda N ≥ 2 ise kısa ek söyler; kapalıyken özet bugünküyle birebir aynı.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request

from ..aciklama import dil_sec
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import gecerli_kullanici
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .ay_sonu import ay_sonu_alanlari
from .ay_sonu_islem import ay_sonu_islem_alanlari
from .gun import Gun
from .gun_ozeti import ozet_metni
from .sorgular import calisma_ozeti, sonuc_satirlari
from .tekrar_fark_govde import acik_mi as tekrar_acik_mi, satirlara_ekle as tekrar_farklarini_ekle

yonlendirici = APIRouter()


def ozet_girdileri(istek: Request, bag: psycopg.Connection, gun: Gun, dil: str) -> tuple[int, str, list[dict[str, object]], list[dict[str, object]]]:
    """(çalıştırma no, özet metni, sonuç satırları, uyarılar) — ekranın gördüğü kaynaklardan; T-194 yönetici özeti de buradan kurulur.
    Günün geçerli çalıştırması yoksa 404 calisma_yok."""
    ozet = calisma_ozeti(bag, gun)
    if ozet is None:
        raise UygulamaHatasi(404, "calisma_yok", "Bu gün için henüz mutabakat çalıştırılmadı")
    dil, calisma = dil_sec(dil), int(ozet["id"])  # type: ignore[arg-type]
    ay_sonu = ay_sonu_alanlari(bag, gun)
    uyarilar = ozet["uyarilar"] or []
    satirlar = sonuc_satirlari(bag, calisma, dil)
    if tekrar_acik_mi(istek):  # T-133: FARK satırlarına "tekrarEdenFark" (özetin kalemine kısa ek); kapalıyken satırlar aynen
        tekrar_farklarini_ekle(bag, gun, calisma, satirlar, dil)
    metin = ozet_metni(gun.tarih, gun.sirket_kodu, satirlar, uyarilar,  # type: ignore[arg-type]
                       ay_sonu=bool(ay_sonu["aySonu"]), acik_hesap=ay_sonu["aySonuAcikHesap"],  # type: ignore[arg-type]
                       islem=ay_sonu_islem_alanlari(bag, gun), dil=dil)  # T-107: kapalıyken boş, özet bugünkü gibi
    return calisma, str(metin["metin"]), satirlar, list(uyarilar)  # type: ignore[arg-type]


@yonlendirici.get("/api/gunler/{tarih}/ozet")
def gunun_ozeti(istek: Request, dil: str = "tr", gun: Gun = Depends(gunu_coz), _: Kullanici = Depends(gecerli_kullanici),
                bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    calisma, metin, _, _ = ozet_girdileri(istek, bag, gun, dil_sec(dil))
    return {**gun.disari(), "calisma": calisma, "metin": metin}
