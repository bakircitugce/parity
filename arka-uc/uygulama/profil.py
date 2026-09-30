"""
Kullanıcı profili (T-61) — unvan ve profil fotoğrafı; üst bardaki rozet ad + unvan + fotoğraf gösterir.

  GET    /api/kullanicilar/{ad}/fotograf   fotoğraf (oturum açmış herkes görür; rozet ve onay kartları için); yoksa 404
  PUT    /api/oturum/profil                kişi kendi unvanını (ve adını) değiştirir
  PUT    /api/oturum/fotograf              kişi kendi fotoğrafını yükler (ham bayt; PNG/JPEG/WebP, en çok 512 KB)
  DELETE /api/oturum/fotograf              kişi kendi fotoğrafını kaldırır
  PUT    /api/kullanicilar/{ad}/profil     yönetici bir kullanıcının unvanını/adını değiştirir
  PUT    /api/kullanicilar/{ad}/fotograf   yönetici bir kullanıcının fotoğrafını yükler
  DELETE /api/kullanicilar/{ad}/fotograf   yönetici bir kullanıcının fotoğrafını kaldırır

- Fotoğrafın türü Content-Type'a değil İÇERİĞE (sihirli baytlar) bakılarak belirlenir; başka tür 415 fotograf_turu, boş 422,
  büyük 413 fotograf_cok_buyuk (sınır göçte de var). Ekran 256×256'ya küçültüp gönderir; sunucu yeniden işlemez.
- Her değişiklik denetim kaydına (profil_degisti · fotograf_degisti · fotograf_silindi); fotoğrafın kendisi kayda girmez, özeti girer.
- Fotoğraf cevabı özel önbelleklenir (Cache-Control: private) ve ETag taşır; ekran adrese değişme zamanını ekler (?v=…).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import psycopg
from fastapi import APIRouter, Body, Depends, Request, Response
from pydantic import BaseModel, Field

from . import denetim
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .oturum import gecerli_kullanici, istemci_adresi, rol_gerekli
from .veritabani import baglanti

yonlendirici = APIRouter()

EN_COK_BAYT = 512 * 1024
_TURLER = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))


class ProfilGovdesi(BaseModel):
    unvan: str = Field(default="", max_length=120)
    adSoyad: str | None = Field(default=None, max_length=200)


@dataclass(frozen=True)
class Fotograf:
    icerik: bytes
    tur: str


def fotograf_turu(icerik: bytes) -> str | None:
    """PNG, JPEG ya da WebP (RIFF….WEBP); başka her şey None."""
    for onek, tur in _TURLER:
        if icerik.startswith(onek):
            return tur
    if icerik[:4] == b"RIFF" and icerik[8:12] == b"WEBP":
        return "image/webp"
    return None


def _kullaniciyi_bul(bag: psycopg.Connection, kullanici_adi: str) -> tuple[int, str]:
    satir = bag.execute("SELECT id, kullanici_adi FROM kullanici WHERE lower(kullanici_adi) = lower(%s)", (kullanici_adi.strip(),)).fetchone()
    if satir is None:
        raise UygulamaHatasi(404, "kullanici_yok", "Kullanıcı bulunamadı")
    return satir[0], satir[1]


def _profil_yaz(bag: psycopg.Connection, hedef_id: int, hedef_ad: str, govde: ProfilGovdesi, yapan: Kullanici, adres: str) -> dict[str, object]:
    unvan = govde.unvan.strip()
    if govde.adSoyad is not None and not govde.adSoyad.strip():
        raise UygulamaHatasi(422, "ad_bos", "Ad soyad boş olamaz")
    if govde.adSoyad is None:
        bag.execute("UPDATE kullanici SET unvan = %s WHERE id = %s", (unvan, hedef_id))
    else:
        bag.execute("UPDATE kullanici SET unvan = %s, ad_soyad = %s WHERE id = %s", (unvan, govde.adSoyad.strip(), hedef_id))
    ad_soyad, = bag.execute("SELECT ad_soyad FROM kullanici WHERE id = %s", (hedef_id,)).fetchone()
    denetim.yaz(bag, "profil_degisti", kullanici_id=yapan.id, kullanici_adi=yapan.kullanici_adi, nesne=f"kullanici:{hedef_id}",
                ayrinti={"kullanici_adi": hedef_ad, "unvan": unvan, "adSoyad": ad_soyad}, adres=adres)
    bag.commit()
    return {"kullaniciAdi": hedef_ad, "adSoyad": ad_soyad, "unvan": unvan}


def _fotograf_yaz(bag: psycopg.Connection, hedef_id: int, hedef_ad: str, icerik: bytes | None, yapan: Kullanici, adres: str) -> dict[str, object]:
    if not icerik:
        raise UygulamaHatasi(422, "fotograf_bos", "Fotoğraf boş")
    if len(icerik) > EN_COK_BAYT:
        raise UygulamaHatasi(413, "fotograf_cok_buyuk", f"Fotoğraf en çok {EN_COK_BAYT // 1024} KB olabilir")
    tur = fotograf_turu(icerik)
    if tur is None:
        raise UygulamaHatasi(415, "fotograf_turu", "Fotoğraf PNG, JPEG ya da WebP olmalı")
    bag.execute("UPDATE kullanici SET fotograf = %s, fotograf_tur = %s, fotograf_degisti = now() WHERE id = %s", (icerik, tur, hedef_id))
    surum, = bag.execute("SELECT fotograf_degisti FROM kullanici WHERE id = %s", (hedef_id,)).fetchone()
    denetim.yaz(bag, "fotograf_degisti", kullanici_id=yapan.id, kullanici_adi=yapan.kullanici_adi, nesne=f"kullanici:{hedef_id}",
                ayrinti={"kullanici_adi": hedef_ad, "tur": tur, "boyut": len(icerik), "ozet": hashlib.sha256(icerik).hexdigest()}, adres=adres)
    bag.commit()
    return {"kullaniciAdi": hedef_ad, "fotografVar": True, "fotografSurumu": surum.isoformat()}


def _fotograf_sil(bag: psycopg.Connection, hedef_id: int, hedef_ad: str, yapan: Kullanici, adres: str) -> None:
    bag.execute("UPDATE kullanici SET fotograf = NULL, fotograf_tur = NULL, fotograf_degisti = now() WHERE id = %s", (hedef_id,))
    denetim.yaz(bag, "fotograf_silindi", kullanici_id=yapan.id, kullanici_adi=yapan.kullanici_adi, nesne=f"kullanici:{hedef_id}",
                ayrinti={"kullanici_adi": hedef_ad}, adres=adres)
    bag.commit()


@yonlendirici.get("/api/kullanicilar/{kullanici_adi}/fotograf")
def fotograf(kullanici_adi: str, istek: Request, _: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> Response:
    satir = bag.execute("SELECT fotograf, fotograf_tur FROM kullanici WHERE lower(kullanici_adi) = lower(%s)", (kullanici_adi.strip(),)).fetchone()
    if satir is None or satir[0] is None:
        raise UygulamaHatasi(404, "fotograf_yok", "Fotoğraf yok")
    icerik, tur = bytes(satir[0]), satir[1]
    etiket = '"' + hashlib.sha256(icerik).hexdigest()[:32] + '"'
    if istek.headers.get("if-none-match") == etiket:
        return Response(status_code=304, headers={"ETag": etiket, "Cache-Control": "private, max-age=300"})
    return Response(icerik, media_type=tur, headers={"ETag": etiket, "Cache-Control": "private, max-age=300"})


@yonlendirici.put("/api/oturum/profil")
def kendi_profilim(govde: ProfilGovdesi, istek: Request, kullanici: Kullanici = Depends(gecerli_kullanici),
                   bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    return _profil_yaz(bag, kullanici.id, kullanici.kullanici_adi, govde, kullanici, istemci_adresi(istek))


@yonlendirici.put("/api/oturum/fotograf")
def kendi_fotografim(istek: Request, icerik: bytes | None = Body(default=None, media_type="application/octet-stream"),
                     kullanici: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    return _fotograf_yaz(bag, kullanici.id, kullanici.kullanici_adi, icerik, kullanici, istemci_adresi(istek))


@yonlendirici.delete("/api/oturum/fotograf", status_code=204)
def kendi_fotografimi_sil(istek: Request, kullanici: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> None:
    _fotograf_sil(bag, kullanici.id, kullanici.kullanici_adi, kullanici, istemci_adresi(istek))


@yonlendirici.put("/api/kullanicilar/{kullanici_adi}/profil")
def profil_degistir(kullanici_adi: str, govde: ProfilGovdesi, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                    bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    hedef_id, hedef_ad = _kullaniciyi_bul(bag, kullanici_adi)
    return _profil_yaz(bag, hedef_id, hedef_ad, govde, yonetici, istemci_adresi(istek))


@yonlendirici.put("/api/kullanicilar/{kullanici_adi}/fotograf")
def fotograf_yukle(kullanici_adi: str, istek: Request, icerik: bytes | None = Body(default=None, media_type="application/octet-stream"),
                   yonetici: Kullanici = Depends(rol_gerekli("yonetici")), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    hedef_id, hedef_ad = _kullaniciyi_bul(bag, kullanici_adi)
    return _fotograf_yaz(bag, hedef_id, hedef_ad, icerik, yonetici, istemci_adresi(istek))


@yonlendirici.delete("/api/kullanicilar/{kullanici_adi}/fotograf", status_code=204)
def fotograf_kaldir(kullanici_adi: str, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                    bag: psycopg.Connection = Depends(baglanti)) -> None:
    hedef_id, hedef_ad = _kullaniciyi_bul(bag, kullanici_adi)
    _fotograf_sil(bag, hedef_id, hedef_ad, yonetici, istemci_adresi(istek))
