"""
Oturum — giriş, çıkış, "ben kimim"; korumalı yönlendiriciler için kullanıcı ve rol bağımlılıkları.

- Oturum belirteci rastgele üretilir (32 bayt) ve tarayıcıya HttpOnly + SameSite=Strict çerezle verilir;
  veritabanında yalnız SHA-256 özeti tutulur (veritabanı sızsa bile oturum çalınamaz).
- Hatalı şifre ve olmayan kullanıcı aynı cevabı alır (401 hatali_giris): kullanıcı adı tahmin edilemesin.
- Art arda `kilit_esigi` hatalı denemede AD `kilit_suresi_dk` dakika kilitlenir (429 hesap_kilitli) — hesap var olsun
  olmasın aynı kural, kilit cevabı da hesabın varlığını ele vermez (giris_denemesi.py; GPT incelemesi R5).
- İşlemin geldiği adres yalnız kapının (nginx) yazdığı X-Real-IP'den alınır; istemcinin gönderdiği X-Forwarded-For
  güvenilmez (GPT incelemesi R3). Arka uca yalnız kapı ulaşabilir (iç ağ; kutu/dogrula.ps1 denetler).
- Giriş, hatalı giriş, kilitli deneme ve çıkış denetim kaydına yazılır. Hatalı denemenin sayacı ve kaydı,
  cevap hata olsa bile kalıcıdır (hata fırlatılmadan önce açıkça kaydedilir).
"""

from __future__ import annotations

import hashlib
import secrets

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from . import denetim, giris_denemesi, kullanicilar
from .ayarlar import Ayarlar
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .sabah import ayar as sabah_ayar
from .sifre import sifre_dogru_mu
from .veritabani import baglanti

CEREZ = "parity_oturum"

yonlendirici = APIRouter()


class GirisIstegi(BaseModel):
    kullaniciAdi: str = Field(min_length=1, max_length=120)
    sifre: str = Field(min_length=1, max_length=512)


def _ozet(belirtec: str) -> str:
    return hashlib.sha256(belirtec.encode("utf-8")).hexdigest()


def istemci_adresi(istek: Request) -> str:
    """Kapının (nginx) gerçek bağlantıdan yazdığı adres (X-Real-IP); yoksa doğrudan bağlanan adres.
    🔴 X-Forwarded-For'un ilk değeri istemcinin kendi yazdığı olabilir; kullanılmaz (GPT incelemesi R3)."""
    kapidan = istek.headers.get("x-real-ip", "").strip()
    return kapidan or (istek.client.host if istek.client else "")


def gecerli_kullanici(istek: Request, bag: psycopg.Connection = Depends(baglanti)) -> Kullanici:
    """Geçerli oturumun kullanıcısı; oturum yoksa, süresi dolmuşsa ya da kullanıcı kapatılmışsa 401 oturum_yok."""
    belirtec = istek.cookies.get(CEREZ)
    if not belirtec:
        raise UygulamaHatasi(401, "oturum_yok", "Oturum açın")
    satir = bag.execute(
        "SELECT k.id, k.kullanici_adi, k.ad_soyad, k.rol, k.etkin FROM oturum o JOIN kullanici k ON k.id = o.kullanici_id "
        "WHERE o.belirtec_ozeti = %s AND o.bitis > now() AND k.etkin",
        (_ozet(belirtec),),
    ).fetchone()
    if satir is None:
        raise UygulamaHatasi(401, "oturum_yok", "Oturum açın")
    return kullanicilar.sirketleri_yukle(bag, Kullanici(*satir))


def rol_gerekli(*roller: str):
    """Yalnız verilen rollerin geçebildiği bağımlılık; diğerleri 403 yetki_yok."""

    def _denetle(kullanici: Kullanici = Depends(gecerli_kullanici)) -> Kullanici:
        if kullanici.rol not in roller:
            raise UygulamaHatasi(403, "yetki_yok", "Bu işlem için yetkiniz yok")
        return kullanici

    return _denetle


@yonlendirici.post("/api/oturum/giris")
def giris(govde: GirisIstegi, istek: Request, cevap: Response, bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Kullanıcı adı ve şifreyle oturum açar; başarılıysa oturum çerezi verir ve kullanıcıyı döner."""
    ayar = istek.app.state.ayarlar
    adres = istemci_adresi(istek)
    ad = govde.kullaniciAdi.strip()

    # Kilit adın kendisine bağlıdır: hesap var olsun olmasın aynı cevap (hesabın varlığı ele verilmez)
    if giris_denemesi.kilitli_mi(bag, ad):
        denetim.yaz(bag, "giris_kilitli", kullanici_adi=ad, adres=adres)
        bag.commit()
        raise UygulamaHatasi(429, "hesap_kilitli", "Çok fazla hatalı deneme; hesap geçici olarak kilitli")

    kayit = kullanicilar.giris_kaydi_bul(bag, ad)
    if not sifre_dogru_mu(govde.sifre, kayit.sifre_ozeti if kayit else None, ayar.sifre_maliyeti):
        kilitlendi = giris_denemesi.hatali_isle(bag, ad, ayar.kilit_esigi, ayar.kilit_suresi_dk)
        denetim.yaz(bag, "giris_hatali", kullanici_id=kayit.kullanici.id if kayit else None, kullanici_adi=ad,
                    adres=adres, ayrinti={"kilitlendi": kilitlendi})
        bag.commit()
        raise UygulamaHatasi(401, "hatali_giris", "Kullanıcı adı veya şifre hatalı")

    kullanici = kayit.kullanici
    if not kullanici.etkin:
        denetim.yaz(bag, "giris_kapali_hesap", kullanici_id=kullanici.id, kullanici_adi=ad, adres=adres)
        bag.commit()
        raise UygulamaHatasi(403, "hesap_kapali", "Hesap kapalı")

    giris_denemesi.basarili_isle(bag, ad)
    belirtec = secrets.token_urlsafe(32)
    bag.execute(
        "INSERT INTO oturum (belirtec_ozeti, kullanici_id, bitis, istemci) VALUES (%s, %s, now() + make_interval(mins => %s), %s)",
        (_ozet(belirtec), kullanici.id, ayar.oturum_suresi_dk, istek.headers.get("user-agent", "")[:200]),
    )
    denetim.yaz(bag, "giris", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, adres=adres)
    bag.commit()
    cevap.set_cookie(CEREZ, belirtec, max_age=ayar.oturum_suresi_dk * 60, httponly=True, samesite="strict",
                     secure=ayar.cerez_guvenli, path="/")
    return oturum_govdesi(kullanici, ayar)


@yonlendirici.post("/api/oturum/cikis", status_code=204)
def cikis(istek: Request, cevap: Response, bag: psycopg.Connection = Depends(baglanti)) -> None:
    """Oturumu sunucuda siler ve çerezi temizler. Oturum yoksa 401 (arayüz bunu "zaten çıkılmış" sayar)."""
    kullanici = gecerli_kullanici(istek, bag)
    bag.execute("DELETE FROM oturum WHERE belirtec_ozeti = %s", (_ozet(istek.cookies[CEREZ]),))
    denetim.yaz(bag, "cikis", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, adres=istemci_adresi(istek))
    bag.commit()
    cevap.delete_cookie(CEREZ, path="/", httponly=True, samesite="strict", secure=istek.app.state.ayarlar.cerez_guvenli)


@yonlendirici.get("/api/oturum/ben")
def ben(istek: Request, bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Oturumdaki kullanıcı; oturum yoksa 401. Gövde girişinkiyle aynı (oturum_govdesi).
    T-207 parça 10: açılış perdesi ve giriş ekranı kimse içeride değilken çizilir; yeni tasarım açıksa (ayar YENI_TASARIM) ekran bunu
    oturumsuz cevabın ek alanından öğrenir ("yeniTasarim": true — hatalar.py'nin ek alan düzeni). Kapalıyken 401 gövdesi bugünküyle
    aynıdır: yalnız {kod, mesaj}. Alan yalnız görünüşü söyler; kimlik, yetki ya da veri taşımaz."""
    ayar: Ayarlar = istek.app.state.ayarlar
    try:
        kullanici = gecerli_kullanici(istek, bag)
    except UygulamaHatasi as hata:
        if hata.durum == 401 and ayar.yeni_tasarim:
            raise UygulamaHatasi(401, hata.kod, hata.mesaj, yeniTasarim=True) from None
        raise
    return oturum_govdesi(kullanici, ayar)


def oturum_govdesi(kullanici: Kullanici, ayar: Ayarlar) -> dict[str, object]:
    """Girişin ve "ben"in kullanıcı gövdesi (ikisi aynı). T-135: sabah tek tuş açıkken "sabahTekTus" (sabah/ayar.py). T-154: fotoğraf
    zorunluyken (ayar FOTOGRAF_ZORUNLU) yönetici dışındaki kişide "fotografZorunlu": true — ekran fotoğrafı olmayana önce yükleme
    sayfasını açar (kapı ekrandadır: fotoğraf bir güvenlik denetimi değil, kimin ne yaptığını göstermek içindir). Kapalıyken gövde aynen.
    T-200: gün sonu hatırlatması açıkken "gunSonuHatirlatmasi": true — ekran yalnız bu varsa /api/hatirlatma'yı sorar (kapalı kurulumda
    fazladan istek yok). T-207: yeni tasarım açıkken (ayar YENI_TASARIM) "yeniTasarim": true — ekran taşınmış parçaları yeni görünüşle
    çizer; kapalıyken alan HİÇ yok (gövde bugünküyle aynı, ekran değişmez)."""
    govde = sabah_ayar.oturuma_ekle(kullanici.disari(), ayar)
    if ayar.fotograf_zorunlu and kullanici.rol != "yonetici":
        govde["fotografZorunlu"] = True
    if ayar.gun_sonu_hatirlatmasi:
        govde["gunSonuHatirlatmasi"] = True
    if ayar.talimat_klasoru:  # T-201: ekran Yükle adımında "Talimatları klasörden al" kartını yalnız bu varsa çizer
        govde["talimatKlasoru"] = True
    if ayar.yeni_tasarim:  # T-207: yalnız görünüş; sunucunun davranışı aynı
        govde["yeniTasarim"] = True
    if ayar.iade_modulu:  # T-219: yan menüde "İade faturası" sekmesi yalnız bu varsa çizilir; kapalıyken alan HİÇ yok
        govde["iadeModulu"] = True
        if ayar.iade_portal:  # T-220: "Portalda doldur" yalnız bu varsa çizilir (modül de açık olmalı); kapalıyken alan HİÇ yok
            govde["iadePortal"] = True
            if ayar.iade_toplu:  # T-223: "Toplu kesim" yalnız bu varsa çizilir (modül ve portal da açık olmalı); kapalıyken alan HİÇ yok
                govde["iadeToplu"] = True
    return govde
