"""
Sabah kartının durumu ve gün klasörlerinin yeri (T-135 eki; ürün sahibi onayı 04.10.2026). İki uç, ikisi de YALNIZ ayar SABAH_TEK_TUS
açıkken (kapalıyken 404 bulunamadi, oturum denetiminden önce — api.py ile aynı kapı) ve yalnız sabahı başlatabilen rollere (hazırlayan,
yönetici; öteki roller 403 — api.py YAZAN):

  GET /api/gunler/{tarih}/sabah   kartın durumu: bu gün sabah en son ne zaman başarıyla çalıştı (sonKontrol; yoksa null) ve gün
                                  klasörlerinin kökü (klasor: {yol, secildi}; secildi false iken ekran sabahtan önce yerini sorar)
  PUT /api/sabah/klasor {yol}     kökün yerini seçer ya da değiştirir (kok.py dener ve kalıcı yapar; denetim kaydı gun_klasoru_secildi)
  POST /api/sabah/klasor/sec {baslangic}  T-162: Windows'un klasör seçme penceresini açar (klasor_secici.py; yalnız ayar KLASOR_SECICI
                                  açıkken, değilse 404) ve seçilen yolu döner ({yol}; vazgeçilirse null). Hiçbir şey kaydetmez: ekran
                                  yolu alana yazar, kaydetmek PUT'un işidir (denetim kaydı orada).

- "Sabah çalıştı mı"nın kaynağı denetim kaydındaki sabah_baslatildi'dir (akis.py: yalnız BAŞARILI çalışmanın sonunda, işin kendi
  işleminde yazılır; başarısız deneme sabah_baslatilamadi'dır). Neden bu, dosya.kaynak='posta' değil: e-postaların henüz gelmediği bir
  sabah da çalışmış sabahtır — o gün posta kaynaklı hiç dosya olmayabilir. Denetim kaydı yalnız eklenir: sayfa yenilense de sunucu
  yeniden başlasa da aynıdır. Ekran düğmenin adını buna göre seçer ("E-postaları yeniden kontrol et").
- Gün o sabahtan SONRA sıfırlandıysa (gun_sifirlandi) o sabah sayılmaz: sıfırlanan günde e-postalar yeniden yüklenir (secim.py
  "yeniden"); "önceden alınanları ikinci kez almaz" sözü o gün için doğru olmazdı — düğme yine "Mutabakata başla" der.
- Durum ucu günün iş günü olmasını aramaz (öteki gün uçlarından farkı; gunu_coz yerine yalnız şirket): Bugün sayfası seçilen her gün için
  sorar. Hafta sonu seçilince başlatma düğmesi zaten nedeniyle kapalıdır, ama kart klasörün seçilip seçilmediğini yine bilmeli. İş günü
  olmayan günde sabah hiç çalışamaz (başlatma ucu reddeder): sonKontrol null — hata değil, doğru cevap.
- Ayar kapalıyken iki uç da yoktur; oturum, gün ve öteki gövdeler bugünküyle aynıdır (AGENTS kural 8).
"""

from __future__ import annotations

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..mutabakat.gun import Gun
from ..oturum import istemci_adresi
from ..sirketler import Sirket, secili_sirket
from ..veritabani import baglanti
from . import klasor_secici, kok
from .api import YAZAN, sabah_acik

yonlendirici = APIRouter()


class KlasorIstegi(BaseModel):
    yol: str = Field(max_length=4000)  # asıl sınır kok.EN_UZUN (kendi koduyla 422); bu yalnız aşırı büyük gövdeyi baştan keser


def secici_acik(istek: Request) -> None:
    """Bağımlılık (T-162): ayar KLASOR_SECICI kapalıyken uç yok (404) — sabah_acik gibi oturum ve rol denetiminden önce."""
    if not getattr(istek.app.state.ayarlar, "klasor_secici", False):
        raise UygulamaHatasi(404, "bulunamadi", "Klasör seçme penceresi bu kurulumda yok (ayar KLASOR_SECICI)")


class SecimIstegi(BaseModel):
    baslangic: str = Field(default="", max_length=4000)  # pencerenin açılacağı klasör (ekranın alanındaki yol); boşsa Windows seçer


def son_kontrol(bag: psycopg.Connection, gun: Gun) -> str | None:
    """Günün son başarılı sabah çalışmasının zamanı (ISO); hiç yoksa ya da gün ondan sonra sıfırlandıysa None (bkz. dosya başı)."""
    satir = bag.execute(
        "SELECT zaman FROM denetim_kaydi WHERE nesne = %(n)s AND eylem = 'sabah_baslatildi' AND id > COALESCE("
        "(SELECT max(id) FROM denetim_kaydi WHERE nesne = %(n)s AND eylem = 'gun_sifirlandi'), 0) ORDER BY id DESC LIMIT 1",
        {"n": gun.etiket}).fetchone()
    return satir[0].isoformat() if satir else None


@yonlendirici.get("/api/gunler/{tarih}/sabah", dependencies=[Depends(sabah_acik), Depends(YAZAN)])
def sabah_durumu(tarih: date, istek: Request, sirket: Sirket = Depends(secili_sirket),
                 bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Kartın durumu (bkz. dosya başı). Yalnız okur."""
    gun = Gun(sirket.id, sirket.kod, tarih)  # iş günü aranmaz (bkz. dosya başı)
    return {**gun.disari(), "sonKontrol": son_kontrol(bag, gun), "klasor": kok.etkin_kok(bag, istek.app.state.ayarlar).disari()}


@yonlendirici.put("/api/sabah/klasor", dependencies=[Depends(sabah_acik)])
def klasoru_sec(govde: KlasorIstegi, istek: Request, kullanici: Kullanici = Depends(YAZAN),
                bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Gün klasörlerinin yeri: önce denenir (kok.dogrula), sonra kalıcı olur (kok.kaydet); cevap GET'teki "klasor" biçiminde."""
    yeni = kok.dogrula(govde.yol)
    sonuc = kok.kaydet(bag, istek.app.state.ayarlar, yeni, kullanici, istemci_adresi(istek))
    bag.commit()
    return sonuc.disari()


@yonlendirici.post("/api/sabah/klasor/sec", dependencies=[Depends(sabah_acik), Depends(secici_acik), Depends(YAZAN)])
def klasoru_pencereden_sec(govde: SecimIstegi) -> dict[str, object]:
    """T-162: klasör seçme penceresi (bkz. dosya başı ve klasor_secici.py). Ayar kapalıyken 404 (secici_acik); seçilen yol ya da null."""
    return {"yol": klasor_secici.sec(govde.baslangic)}
