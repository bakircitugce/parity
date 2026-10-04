"""
İşlem mutabakatının adresleri (T-42a) — kredi ve döviz için "bugün işlem yok" beyanı; günün ve sonucun gövdelerine eklenen alanlar.

  POST   /api/gunler/{tarih}/islem-beyani?sirket=KOD          {"liste": "kredi" | "doviz"} → 201 ve günün güncel "islemler"i
                                                              (beyan zaten varsa 200: yeni satır da kayıt da yok — çift tıklama iz bırakmaz)
  DELETE /api/gunler/{tarih}/islem-beyani/{liste}?sirket=KOD   beyanı geri alır → 204 (geri alma da bir satırdır; beyan yoksa iz yok)

- İşlem mutabakatı kapalıyken (ayar ISLEM_MUTABAKATI) adresler yok gibidir: 404 bulunamadi; gün ve sonuç gövdeleri bugünküyle aynı.
- Yetki dosya yüklemeyle AYNI: günün şirketinde çalışabilen (gunu_coz) hazırlayan ya da yönetici. Kapanmış gün 409 gun_kapali — günü
  değiştiren öteki yollar gibi önce kilit, sonra denetim (T-28).
- Beyan için günün İŞLEM MUTABAKATIYLA yapılmış geçerli çalıştırması gerekir, yoksa 409 calisma_yok: cevap o çalıştırmanın "islemler"idir
  (beyan ekranda da sonucun işlem kartından verilir). Geri alma çalıştırma istemez (cevabı gövdesizdir).
- Her beyan ve geri alma denetim kaydına yazılır (islem_beyani_verildi / islem_beyani_geri_alindi; nesne günün kendisi: raporun ve kanıt
  paketinin denetim bölümüne girer). Beyan günü bozmaz, OK'leri ve onayları düşürmez. Olağan günde işlem sonucu kapanışı engellemez (yalnız
  gösterim); ay sonu gününde (T-107) son onay işlem denkliğine bakar: beyansız kredi ya da döviz "kontrol edilmedi" sayılır (ay_sonu_islem.py).
"""

from __future__ import annotations

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from .. import denetim, islem_ayari
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import istemci_adresi, rol_gerekli
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .gun import Gun
from .gun_durumu import GunKapali, gecerli_calisma, kapaliysa_dur
from .islem_saklama import beyan_yaz, islemli_mi
from .islem_sorgular import gun_islemleri

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")  # dosya yüklemeyle aynı yetki (dosyalar.py, api.py)


class BeyanIstegi(BaseModel):
    liste: Literal["kredi", "doviz"]


def islem_acik() -> None:
    """Bağımlılık: işlem mutabakatı kapalıysa adres yok (404) — öteki denetimlerden önce."""
    if not islem_ayari.acik_mi():
        raise UygulamaHatasi(404, "bulunamadi", "İşlem mutabakatı açık değil (ayar ISLEM_MUTABAKATI)")


def gun_govdesine_ekle(govde: dict[str, object]) -> dict[str, object]:
    """GET /api/gunler/{tarih} gövdesi: açıkken "islemMutabakati": true (ekranın Yükle adımındaki vadeli listesi notu); kapalıyken alan
    HİÇ yok — gövde bugünküyle birebir aynı (ekran yokluğu "kapalı" sayar)."""
    if islem_ayari.acik_mi():
        govde["islemMutabakati"] = True
    return govde


def sonuc_govdesine_ekle(bag: psycopg.Connection, gun: Gun, calisma_id: int, dil: str, govde: dict[str, object]) -> dict[str, object]:
    """Sonuç (ve çalıştırma) gövdesi: açıkken ve çalıştırma işlem mutabakatıyla yapıldıysa "islemler". İşlem mutabakatı kapalıyken
    yapılmış çalıştırmada alan yok: o çalıştırma listeye bakmamıştır, "yüklenmedi" demek yanlış olur (yeniden çalıştırılınca gelir)."""
    if islem_ayari.acik_mi():
        islemler = gun_islemleri(bag, gun, calisma_id, dil)
        if islemler is not None:
            govde["islemler"] = islemler
    return govde


def _kapaliysa_409(bag: psycopg.Connection, gun: Gun) -> None:
    try:
        kapaliysa_dur(bag, gun)  # önce kilit (işlem sonuna kadar), sonra kapalı gün denetimi
    except GunKapali as hata:
        raise UygulamaHatasi(409, "gun_kapali", str(hata)) from None


def _denetim(bag: psycopg.Connection, eylem: str, gun: Gun, liste: str, kullanici: Kullanici, istek: Request) -> None:
    denetim.yaz(bag, eylem, kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "liste": liste}, adres=istemci_adresi(istek))


@yonlendirici.post("/api/gunler/{tarih}/islem-beyani", status_code=201, dependencies=[Depends(islem_acik)])
def beyan_ver(govde: BeyanIstegi, istek: Request, cevap: Response, dil: str = "tr", gun: Gun = Depends(gunu_coz),
              kullanici: Kullanici = Depends(YAZAN), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """"Bugün işlem yok" beyanı. Cevap commit'ten önce, gün kilitliyken kurulur (günü sıfırlamadaki gibi: araya giren yazma cevabı
    başka bir güne çevirmesin)."""
    _kapaliysa_409(bag, gun)
    calisma = gecerli_calisma(bag, gun)
    if calisma is None or not islemli_mi(bag, calisma):
        raise UygulamaHatasi(409, "calisma_yok",
                             "Bu günün işlem mutabakatıyla çalıştırılmış sonucu yok; önce karşılaştırma çalıştırılmalı")
    if beyan_yaz(bag, gun, govde.liste, "islem_yok", kullanici):
        _denetim(bag, "islem_beyani_verildi", gun, govde.liste, kullanici, istek)
    else:
        cevap.status_code = 200
    islemler = gun_islemleri(bag, gun, calisma, dil)
    bag.commit()
    return {**gun.disari(), "islemler": islemler}


@yonlendirici.delete("/api/gunler/{tarih}/islem-beyani/{liste}", status_code=204, dependencies=[Depends(islem_acik)])
def beyan_geri_al(liste: Literal["kredi", "doviz"], istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                  bag: psycopg.Connection = Depends(baglanti)) -> None:
    _kapaliysa_409(bag, gun)
    if beyan_yaz(bag, gun, liste, "geri_alindi", kullanici):
        _denetim(bag, "islem_beyani_geri_alindi", gun, liste, kullanici, istek)
    bag.commit()
