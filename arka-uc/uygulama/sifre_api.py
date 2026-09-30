"""
Şifre değiştirme (T-56) — PUT /api/oturum/sifre: oturumdaki kişi MEVCUT şifresini vererek yenisini koyar.

- Mevcut şifre yanlışsa 422 sifre_hatali (kişi zaten oturumda; giriş kilidi sayacına girmez). Yeni şifre eskisiyle aynıysa
  422 sifre_ayni; kurala uymuyorsa 422 sifre_kurali (sifre.py: en az 12 karakter, en çok 72 bayt).
- Başarıda kişinin DİĞER oturumları düşer (bu tarayıcıdaki kalır), sifre_degisti güncellenir, denetim kaydına şifresiz
  "sifre_degisti" satırı yazılır. Şifre ne cevapta ne günlükte ne denetim kaydında görünür.
- Yöneticinin başkasının şifresini sıfırlaması yonetim.py'de (PUT /api/kullanicilar/{ad}/sifre).
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import denetim
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .oturum import CEREZ, _ozet, gecerli_kullanici, istemci_adresi
from .sifre import SifreHatasi, sifre_dogru_mu, sifre_ozeti
from .veritabani import baglanti

yonlendirici = APIRouter()


class SifreDegisikligi(BaseModel):
    eskiSifre: str = Field(min_length=1, max_length=512)
    yeniSifre: str = Field(min_length=1, max_length=512)


@yonlendirici.put("/api/oturum/sifre", status_code=204)
def sifremi_degistir(govde: SifreDegisikligi, istek: Request, kullanici: Kullanici = Depends(gecerli_kullanici),
                     bag: psycopg.Connection = Depends(baglanti)) -> None:
    maliyet = istek.app.state.ayarlar.sifre_maliyeti
    mevcut = bag.execute("SELECT sifre_ozeti FROM kullanici WHERE id = %s", (kullanici.id,)).fetchone()[0]
    if not sifre_dogru_mu(govde.eskiSifre, mevcut, maliyet):
        raise UygulamaHatasi(422, "sifre_hatali", "Mevcut şifre yanlış")
    if govde.yeniSifre == govde.eskiSifre:
        raise UygulamaHatasi(422, "sifre_ayni", "Yeni şifre eskisiyle aynı olamaz")
    try:
        ozet = sifre_ozeti(govde.yeniSifre, maliyet)
    except SifreHatasi as hata:
        raise UygulamaHatasi(422, "sifre_kurali", str(hata)) from None
    bag.execute("UPDATE kullanici SET sifre_ozeti = %s, sifre_degisti = now() WHERE id = %s", (ozet, kullanici.id))
    bag.execute("DELETE FROM oturum WHERE kullanici_id = %s AND belirtec_ozeti <> %s",
                (kullanici.id, _ozet(istek.cookies.get(CEREZ, ""))))
    denetim.yaz(bag, "sifre_degisti", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"kullanici:{kullanici.id}", adres=istemci_adresi(istek))
    bag.commit()
