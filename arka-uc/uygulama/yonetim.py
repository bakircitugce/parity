"""
Yönetim — yalnız yönetici rolünün erişebildiği adresler: kullanıcı listesi ve yeni kullanıcı.

- Yeni kullanıcı: ad, ad soyad, rol (hazırlayan · kontrol · onaylayan · yönetici) ve ilk şifre. Şifre kuralı sifre.py'de
  (en az 12 karakter, bcrypt sınırı); şifre ne cevapta ne denetim kaydında görünür.
- Aynı kullanıcı adı (büyük/küçük harf farkı gözetmeden) ikinci kez açılamaz. Her ekleme denetim kaydına yazılır.
- Şirket bağı (T-36): yönetici dışındaki roller en az bir şirkete bağlanır (`sirketler`: hesap listesindeki şirket kodları);
  PUT /api/kullanicilar/{ad}/sirketler bağı değiştirir. Bilinmeyen kod 422 sirket_yok, boş liste 422 sirket_gerekli.
- T-56 (Kullanıcılar ekranı): PUT …/{ad}/rol rolü değiştirir (yönetici dışındaki role geçen kişinin şirketi olmalı);
  PUT …/{ad}/etkin kapatır (açık oturumları düşer, giriş yapamaz) ya da yeniden açar; PUT …/{ad}/sifre yeni şifre verir
  (bütün oturumları düşer, giriş kilidi kalkar). Üçü de kişinin KENDİ hesabı için yapılamaz (422 kendi_hesabi): işlemi yapan
  etkin bir yönetici olduğundan sistemde her an en az bir etkin yönetici kalır. Kişinin kendi şifresi: sifre_api.py.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import denetim, giris_denemesi, kullanicilar
from .hatalar import UygulamaHatasi
from .kullanicilar import ROLLER, Kullanici
from .oturum import istemci_adresi, rol_gerekli
from .sifre import SifreHatasi, sifre_ozeti
from .veritabani import baglanti

yonlendirici = APIRouter()


class YeniKullanici(BaseModel):
    kullaniciAdi: str = Field(min_length=3, max_length=120)
    adSoyad: str = Field(default="", max_length=200)
    rol: str
    sifre: str = Field(min_length=1, max_length=512)
    sirketler: list[str] = Field(default_factory=list, max_length=50)  # bağlanacağı şirket kodları (yönetici dışındakilere zorunlu)


class SirketAtamasi(BaseModel):
    sirketler: list[str] = Field(max_length=50)


class RolDegisikligi(BaseModel):
    rol: str


class EtkinlikDegisikligi(BaseModel):
    etkin: bool


class SifreSifirlama(BaseModel):
    sifre: str = Field(min_length=1, max_length=512)


def _sirketleri_denetle(rol: str, sirketler: list[str]) -> None:
    """Yönetici dışındaki roller en az bir şirkete bağlanır: şirketsiz kullanıcı hiçbir günde çalışamaz (T-36)."""
    if rol != "yonetici" and not [s for s in sirketler if s.strip()]:
        raise UygulamaHatasi(422, "sirket_gerekli", "Bu rol için en az bir şirket seçilmeli")


@yonlendirici.get("/api/kullanicilar")
def kullanici_listesi(
    _: Kullanici = Depends(rol_gerekli("yonetici")), bag: psycopg.Connection = Depends(baglanti)
) -> list[dict[str, object]]:
    """Bütün kullanıcılar (şifre özeti ve iç kimlik olmadan)."""
    return [{**k.disari(), "etkin": k.etkin} for k in kullanicilar.listele(bag)]


@yonlendirici.post("/api/kullanicilar", status_code=201)
def kullanici_ekle(govde: YeniKullanici, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                   bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Yeni kullanıcı açar; aynı ad varsa 409, şifre kuralı tutmazsa 422, şirket eksik ya da bilinmiyorsa 422."""
    if govde.rol not in ROLLER:
        raise UygulamaHatasi(422, "rol_gecersiz", "Rol: " + ", ".join(ROLLER))
    _sirketleri_denetle(govde.rol, govde.sirketler)
    if bag.execute("SELECT 1 FROM kullanici WHERE lower(kullanici_adi) = lower(%s)", (govde.kullaniciAdi.strip(),)).fetchone():
        raise UygulamaHatasi(409, "kullanici_var", "Bu kullanıcı adı zaten var")
    try:
        yeni = kullanicilar.olustur(bag, govde.kullaniciAdi, govde.adSoyad, govde.rol, govde.sifre, istek.app.state.ayarlar.sifre_maliyeti,
                                    govde.sirketler)
    except SifreHatasi as hata:
        raise UygulamaHatasi(422, "sifre_kurali", str(hata)) from None
    except kullanicilar.BilinmeyenSirket as hata:
        raise UygulamaHatasi(422, "sirket_yok", str(hata)) from None
    denetim.yaz(bag, "kullanici_olusturuldu", kullanici_id=yonetici.id, kullanici_adi=yonetici.kullanici_adi, nesne=f"kullanici:{yeni.id}",
                ayrinti={"kullanici_adi": yeni.kullanici_adi, "rol": yeni.rol, "sirketler": list(yeni.sirketler)}, adres=istemci_adresi(istek))
    bag.commit()
    return yeni.disari()


@yonlendirici.put("/api/kullanicilar/{kullanici_adi}/sirketler")
def sirketleri_degistir(kullanici_adi: str, govde: SirketAtamasi, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                        bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Kullanıcının şirketlerini verilen listeyle değiştirir (T-36); yönetici dışındaki role boş liste verilemez."""
    satir = bag.execute("SELECT id, rol FROM kullanici WHERE lower(kullanici_adi) = lower(%s)", (kullanici_adi.strip(),)).fetchone()
    if satir is None:
        raise UygulamaHatasi(404, "kullanici_yok", "Kullanıcı bulunamadı")
    kimlik, rol = satir
    _sirketleri_denetle(rol, govde.sirketler)
    try:
        kodlar = kullanicilar.sirketleri_ata(bag, kimlik, govde.sirketler)
    except kullanicilar.BilinmeyenSirket as hata:
        raise UygulamaHatasi(422, "sirket_yok", str(hata)) from None
    denetim.yaz(bag, "kullanici_sirketleri_degisti", kullanici_id=yonetici.id, kullanici_adi=yonetici.kullanici_adi, nesne=f"kullanici:{kimlik}",
                ayrinti={"kullanici_adi": kullanici_adi.strip(), "sirketler": list(kodlar)}, adres=istemci_adresi(istek))
    bag.commit()
    return {"kullaniciAdi": kullanici_adi.strip(), "sirketler": list(kodlar)}


def _kullanici_bul(bag: psycopg.Connection, kullanici_adi: str) -> Kullanici:
    """Adıyla (büyük/küçük harf farkı gözetmeden) kullanıcı; yoksa 404 kullanici_yok."""
    satir = bag.execute("SELECT id, kullanici_adi, ad_soyad, rol, etkin FROM kullanici WHERE lower(kullanici_adi) = lower(%s)",
                        (kullanici_adi.strip(),)).fetchone()
    if satir is None:
        raise UygulamaHatasi(404, "kullanici_yok", "Kullanıcı bulunamadı")
    return kullanicilar.sirketleri_yukle(bag, Kullanici(*satir))


def _baskasi_olmali(hedef: Kullanici, yonetici: Kullanici) -> None:
    """Yönetici kendi rolünü değiştiremez, kendini kapatamaz, kendi şifresini buradan sıfırlayamaz (kendi şifresi: sifre_api.py).
    İşlemi yapan etkin bir yönetici olduğundan bu kural sistemde her an en az bir etkin yönetici bırakır."""
    if hedef.id == yonetici.id:
        raise UygulamaHatasi(422, "kendi_hesabi", "Bu işlemi kendi hesabınız için yapamazsınız")


def _cikti(kullanici: Kullanici) -> dict[str, object]:
    return {**kullanici.disari(), "etkin": kullanici.etkin}


@yonlendirici.put("/api/kullanicilar/{kullanici_adi}/rol")
def rolu_degistir(kullanici_adi: str, govde: RolDegisikligi, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                  bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Rolü değiştirir; yönetici dışındaki role geçen kişinin en az bir şirketi olmalı (T-36). Yeni rol bir sonraki istekte geçerli."""
    if govde.rol not in ROLLER:
        raise UygulamaHatasi(422, "rol_gecersiz", "Rol: " + ", ".join(ROLLER))
    hedef = _kullanici_bul(bag, kullanici_adi)
    _baskasi_olmali(hedef, yonetici)
    _sirketleri_denetle(govde.rol, list(hedef.sirketler))
    if govde.rol != hedef.rol:
        bag.execute("UPDATE kullanici SET rol = %s WHERE id = %s", (govde.rol, hedef.id))
        denetim.yaz(bag, "kullanici_rolu_degisti", kullanici_id=yonetici.id, kullanici_adi=yonetici.kullanici_adi, nesne=f"kullanici:{hedef.id}",
                    ayrinti={"kullanici_adi": hedef.kullanici_adi, "once": hedef.rol, "sonra": govde.rol}, adres=istemci_adresi(istek))
        bag.commit()
    return _cikti(_kullanici_bul(bag, kullanici_adi))


@yonlendirici.put("/api/kullanicilar/{kullanici_adi}/etkin")
def etkinligi_degistir(kullanici_adi: str, govde: EtkinlikDegisikligi, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                       bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Kapatır (açık oturumları düşer, giriş 403 hesap_kapali) ya da yeniden açar. Geçmiş kayıtları kişiye bağlı kalır: silme yok."""
    hedef = _kullanici_bul(bag, kullanici_adi)
    _baskasi_olmali(hedef, yonetici)
    if govde.etkin != hedef.etkin:
        bag.execute("UPDATE kullanici SET etkin = %s WHERE id = %s", (govde.etkin, hedef.id))
        if not govde.etkin:
            bag.execute("DELETE FROM oturum WHERE kullanici_id = %s", (hedef.id,))
        denetim.yaz(bag, "kullanici_acildi" if govde.etkin else "kullanici_kapatildi", kullanici_id=yonetici.id,
                    kullanici_adi=yonetici.kullanici_adi, nesne=f"kullanici:{hedef.id}", ayrinti={"kullanici_adi": hedef.kullanici_adi},
                    adres=istemci_adresi(istek))
        bag.commit()
    return _cikti(_kullanici_bul(bag, kullanici_adi))


@yonlendirici.put("/api/kullanicilar/{kullanici_adi}/sifre")
def sifreyi_sifirla(kullanici_adi: str, govde: SifreSifirlama, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                    bag: psycopg.Connection = Depends(baglanti)) -> dict[str, str]:
    """Yeni şifre verir: kişinin bütün oturumları düşer, giriş kilidi kalkar. Şifre ne cevapta ne denetim kaydında ne günlükte."""
    hedef = _kullanici_bul(bag, kullanici_adi)
    _baskasi_olmali(hedef, yonetici)
    try:
        ozet = sifre_ozeti(govde.sifre, istek.app.state.ayarlar.sifre_maliyeti)
    except SifreHatasi as hata:
        raise UygulamaHatasi(422, "sifre_kurali", str(hata)) from None
    bag.execute("UPDATE kullanici SET sifre_ozeti = %s, sifre_degisti = now() WHERE id = %s", (ozet, hedef.id))
    bag.execute("DELETE FROM oturum WHERE kullanici_id = %s", (hedef.id,))
    giris_denemesi.basarili_isle(bag, hedef.kullanici_adi)
    denetim.yaz(bag, "sifre_sifirlandi", kullanici_id=yonetici.id, kullanici_adi=yonetici.kullanici_adi, nesne=f"kullanici:{hedef.id}",
                ayrinti={"kullanici_adi": hedef.kullanici_adi}, adres=istemci_adresi(istek))
    bag.commit()
    return {"kullaniciAdi": hedef.kullanici_adi}
