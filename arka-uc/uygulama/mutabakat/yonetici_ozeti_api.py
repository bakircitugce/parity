"""
Yönetici özeti taslağı adresi (T-194) — ayar YONETICI_OZETI açıkken; kapalıyken adres yok gibidir (404 bulunamadi, öteki denetimlerden
önce — eksik_ekstre_api.py deseni).

  GET /api/gunler/{tarih}/yonetici-ozeti.eml?dil=tr|en&sirket=KOD   günün yönetici özeti (.eml, X-Unsent: 1; ek: standart Excel)

- İçerik ekranın gördüğü kaynaklardan (ozet_api.ozet_girdileri, sorgular.sonuc_satirlari, islem_sorgular.gun_islemleri, onaylar.onay_durumu);
  kurulum mutabakat/yonetici_ozeti.py'de (saf). Günün geçerli çalıştırması yoksa 404 calisma_yok.
- Alıcılar ayardan (YONETICI_OZETI_ALICILAR, virgülle); boşsa taslak alıcısız açılır. Parity e-posta GÖNDERMEZ.
- Yetki: oturum + günün şirketi (gunu_coz); rol sınırı yok (standart Excel'i indirebilen taslağı da indirir).
- Her indirme denetim kaydına yazılır (yonetici_ozeti_indirildi: dil, alıcı sayısı, içeriğin özeti); rapor indirmeleri gibi kanıt
  paketinin denetim bölümüne girmez (rapor/veri.py denetim_satirlari).
"""

from __future__ import annotations

import hashlib

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from .. import denetim, islem_ayari, yonetici_ozeti_ayari
from ..aciklama import dil_sec
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import gecerli_kullanici, istemci_adresi
from ..rapor.standart import standart_olustur
from ..rapor.veri import gomulecek_dosyalar, topla
from ..sirketler import gunu_coz, sirket_bul
from ..veritabani import baglanti
from .eksik_ekstre_api import EML, _ek_basligi
from .gun import Gun
from .islem_sorgular import gun_islemleri
from .onaylar import onay_durumu
from .ozet_api import ozet_girdileri
from .yonetici_ozeti import taslak

yonlendirici = APIRouter()


def ozet_acik() -> None:
    """Bağımlılık: ayar kapalıysa adres yok (404) — oturum ve şirket denetiminden önce."""
    if not yonetici_ozeti_ayari.acik_mi():
        raise UygulamaHatasi(404, "bulunamadi", "Yönetici özeti taslağı açık değil (ayar YONETICI_OZETI)")


def _alicilar(istek: Request) -> list[str]:
    return [a.strip() for a in str(istek.app.state.ayarlar.yonetici_ozeti_alicilar or "").split(",") if a.strip()]


@yonlendirici.get("/api/gunler/{tarih}/yonetici-ozeti.eml", dependencies=[Depends(ozet_acik)])
def yonetici_ozeti_indir(istek: Request, dil: str = "tr", gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
                         bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Günün yönetici özeti taslağı; imza oturumdaki kişinin adı; ek günün standart Excel'i. İndirme denetim kaydında."""
    dil = dil_sec(dil)
    calisma, metin, satirlar, _ = ozet_girdileri(istek, bag, gun, dil)
    islemler = gun_islemleri(bag, gun, calisma, dil) if islem_ayari.acik_mi() else None
    veri = topla(bag, gun, "tr", islem_mutabakati=istek.app.state.ayarlar.islem_mutabakati)
    ek = None
    if veri is not None:
        ek = (f"{gun.tarih:%d%m%Y} {gun.sirket_kodu} Daily Bank Reconcilation.xlsx",
              standart_olustur(veri, gomulecek_dosyalar(bag, int(veri.calisma["id"])), arsiv_baglantisi=istek.app.state.ayarlar.standart_arsiv_baglantisi))
    alicilar = _alicilar(istek)
    konu, icerik, ad = taslak(gun.tarih, gun.sirket_kodu, sirket_bul(bag, gun.sirket_id).ad, metin, satirlar, islemler,
                              onay_durumu(bag, calisma), kullanici.ad_soyad or kullanici.kullanici_adi, dil, alicilar, ek)  # adı yoksa kullanıcı adı (boş imza olmasın)
    denetim.yaz(bag, "yonetici_ozeti_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"calisma:{calisma}",
                ayrinti={**gun.denetim(), "dil": dil, "alici_sayisi": len(alicilar), "konu": konu, "ozet": hashlib.sha256(icerik).hexdigest()},
                adres=istemci_adresi(istek))
    bag.commit()
    return Response(icerik, media_type=EML, headers={"Content-Disposition": _ek_basligi(ad), "Cache-Control": "no-store"})
