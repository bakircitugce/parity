"""
İade faturası modülünün uçları (T-219) — ayar IADE_MODULU kapalıyken hepsi 404 (oturum ve şirket denetiminden ÖNCE; sabah/api.py deseni).

GET    /api/iade                 şirketin iade çalışması: belgeler, kalemler, portala yazılacaklar (gorunum.py)
POST   /api/iade/belgeler        tek belge yükler: gövde ham bayt, ad `X-Dosya-Adi` başlığında (dosyalar.py ile aynı kural). Tür
                                 içerikten bulunur (okuma.py): SAP dökümü (Excel) ya da asıl fatura (e-fatura XML'i). Yeni ise 201;
                                 aynı içerik listedeyse 200 ve `tekrar: true`. Yeni SAP dökümü eskisinin yerine geçer.
DELETE /api/iade/belgeler/{no}   belgeyi listeden çıkarır (silmez); güncel çalışma döner
DELETE /api/iade/belgeler        listeyi temizler; güncel (boş) çalışma döner

- Şirket: `X-Sirket` başlığı ya da tek şirketli kişinin şirketi (sirketler.secili_sirket — mutabakatla aynı yetki denetimi).
- Okuma: şirketi görebilen her oturumlu kişi. Yazma: hazırlayan ve yönetici (mutabakatta dosya yükleyen roller).
- Her yazma aynı işlemde denetim kaydına: iade_belge_yuklendi · iade_belge_tekrar · iade_belge_kaldirildi · iade_liste_temizlendi.
  Reddedilen yükleme de kayda geçer (iade_belge_reddedildi: dosya adı ve kod; içerik değil) — reddin kendisi de kanıttır.
- Portala DOKUNMAZ, SAP'e yazmaz: bu uçlar yalnız Parity'nin kendi veritabanına belge ekler ve oradan okur.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Body, Depends, Request, Response

from .. import denetim
from ..dosyalar import _ad as dosya_adi
from ..dosyalar import boyutu_denetle
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import istemci_adresi, rol_gerekli
from ..sirketler import Sirket, secili_sirket
from ..veritabani import baglanti
from . import gorunum, okuma, saklama
from .form import KurumSabitleri

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")


def modul_acik(istek: Request) -> None:
    """Bağımlılık: ayar kapalıysa adres yok (404) — oturum ve şirket denetiminden önce."""
    if not istek.app.state.ayarlar.iade_modulu:
        raise UygulamaHatasi(404, "bulunamadi", "İade faturası modülü kapalı (ayar IADE_MODULU)")


def _calisma(istek: Request, bag: psycopg.Connection, sirket: Sirket) -> dict[str, object]:
    return gorunum.govde(saklama.gecerli(bag, sirket.id), KurumSabitleri.ayardan(istek.app.state.ayarlar))


def _ret(hata: okuma.BelgeHatasi) -> UygulamaHatasi:
    """Okuma katmanının reddi → uç hatası. Kodlar burada AÇIK yazılır: ekranın sözlük denetimi (hataKodlari.test.ts) kaynağı tarar."""
    if hata.kod == "iade_pdf_okunmaz":
        return UygulamaHatasi(422, "iade_pdf_okunmaz", str(hata))
    if hata.kod == "iade_sap_okunamadi":
        return UygulamaHatasi(422, "iade_sap_okunamadi", str(hata))
    if hata.kod == "iade_fatura_okunamadi":
        return UygulamaHatasi(422, "iade_fatura_okunamadi", str(hata))
    return UygulamaHatasi(422, "iade_belge_taninmadi", str(hata))


@yonlendirici.get("/api/iade", dependencies=[Depends(modul_acik)])
def iade_calismasi(istek: Request, sirket: Sirket = Depends(secili_sirket), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Şirketin iade çalışması; sonuç her istekte geçerli belgelerden yeniden kurulur (saklanmaz)."""
    return _calisma(istek, bag, sirket)


@yonlendirici.post("/api/iade/belgeler", dependencies=[Depends(modul_acik)])
def belge_yukle(
    istek: Request, cevap: Response,
    icerik: bytes | None = Body(default=None, media_type="application/octet-stream"),
    kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket), bag: psycopg.Connection = Depends(baglanti),
) -> dict[str, object]:
    """Tek belgeyi alır: yeni ise 201, aynı içerik geçerli listedeyse 200 ve `tekrar: true`."""
    boyutu_denetle(icerik, istek.app.state.ayarlar.dosya_en_cok_mb)
    veri = icerik or b""
    veri = okuma.icerigi_normalize(veri)
    ad, adres = dosya_adi(istek), istemci_adresi(istek)
    kim = {"kullanici_id": kullanici.id, "kullanici_adi": kullanici.kullanici_adi, "adres": adres}
    try:
        tur = okuma.tur_bul(veri)
    except okuma.BelgeHatasi as hata:
        denetim.yaz(bag, "iade_belge_reddedildi", nesne=f"sirket:{sirket.kod}", ayrinti={"ad": ad, "kod": hata.kod}, **kim)
        bag.commit()
        raise _ret(hata) from None
    saklama.kilitle(bag, sirket.id)
    belge_id, yeni, eskiler = saklama.ekle(bag, sirket.id, tur, ad, veri, kullanici.id)
    denetim.yaz(bag, "iade_belge_yuklendi" if yeni else "iade_belge_tekrar", nesne=f"iade_belge:{belge_id}",
                ayrinti={"sirket": sirket.kod, "ad": ad, "tur": tur, **({"yerineGecti": eskiler} if eskiler else {})}, **kim)
    bag.commit()
    if yeni:
        cevap.status_code = 201
    return {"id": belge_id, "tur": tur, "ad": ad, "tekrar": not yeni, "yerineGecti": len(eskiler)}


@yonlendirici.delete("/api/iade/belgeler/{belge_no}", dependencies=[Depends(modul_acik)])
def belge_kaldir(belge_no: int, istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
                 bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Belgeyi listeden çıkarır (kayıt ve içerik durur); başka şirketin ya da çıkarılmış belge için 404."""
    saklama.kilitle(bag, sirket.id)
    if not saklama.kaldir(bag, sirket.id, belge_no, kullanici.id):
        raise UygulamaHatasi(404, "iade_belge_yok", "Belge bu şirketin iade listesinde yok (daha önce çıkarılmış olabilir)")
    denetim.yaz(bag, "iade_belge_kaldirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"iade_belge:{belge_no}", ayrinti={"sirket": sirket.kod}, adres=istemci_adresi(istek))
    bag.commit()
    return _calisma(istek, bag, sirket)


@yonlendirici.delete("/api/iade/belgeler", dependencies=[Depends(modul_acik)])
def listeyi_temizle(istek: Request, kullanici: Kullanici = Depends(YAZAN), sirket: Sirket = Depends(secili_sirket),
                    bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Şirketin geçerli bütün iade belgelerini listeden çıkarır (kayıtlar ve içerikler durur)."""
    saklama.kilitle(bag, sirket.id)
    cikarilan = saklama.temizle(bag, sirket.id, kullanici.id)
    denetim.yaz(bag, "iade_liste_temizlendi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"sirket:{sirket.kod}", ayrinti={"belgeler": cikarilan}, adres=istemci_adresi(istek))
    bag.commit()
    return _calisma(istek, bag, sirket)
