"""
Rapor adresleri (T-18) — oturum açmış herkes indirebilir; her indirme denetim kaydına yazılır.

  GET /api/gunler/{tarih}/rapor.xlsx?dil=tr|en&sirket=KOD   günün mutabakat raporu (Excel)
  GET /api/gunler/{tarih}/standart.xlsx?sirket=KOD          günün standart Excel'i (T-116): kurumun alışılmış düzeni (rapor/standart.py)
  GET /api/gunler/{tarih}/kanit.zip?sirket=KOD              kanıt paketi (rapor, sonuç CSV, kaynak dosyalar, denetim kaydı, özetler)
  GET /api/pano/donem/rapor.xlsx?bas&son&dil&sirket=KOD    pano dönem raporu (T-69): ekrandaki dönem analiziyle aynı sayılar, logolu
  GET /api/aylar/{ay}/rapor?dil=tr|en&sirket=KOD           ay raporu (T-90): Aylık mutabakat sayfasıyla aynı gövde (ay_veri.py), logolu

İşlem mutabakatı (T-42) açıkken (ayar ISLEM_MUTABAKATI) günün raporuna ve paketteki rapora Investment / Loan / FX sayfaları
girer. Gün için geçerli çalıştırma yoksa 404 calisma_yok. Dosya adı: mutabakat_PMPS_2026-09-25.xlsx / kanit_PMPS_2026-09-25.zip.
İndirme bağlantı olduğu için şirket başlıkla değil `?sirket=KOD` ile gelir (tek şirketli kullanıcıda gerekmez).
Marka (T-57): logo ve renkler MARKA_KLASORU'ndan (logo.png, marka.json) her indirmede okunur — günün raporu, kanıt paketi ve
pano raporu; marka dosyası değişirse rapor baytları da değişir (aynı marka + aynı çalıştırma → aynı dosya).
Standart Excel (T-116): Tuğçe'nin günlük dosyasının düzeni — Daily Transactions, Investment, Loan ve FX sayfaları, T-Base sütunları
ve kontrol formülleri; karşılaştırmada kullanılan ekstreler ve banka e-postaları tablonun altında simge olarak gömülü (veri.gomulecek_dosyalar, T-176); dil
parametresi yok (düzen T-Base'in diliyle). Dosya adı onun alışkanlığıyla "25092026 PMPS Daily Bank Reconcilation.xlsx" ("Reconcilation"
yazımı bilerek: kendi dosyasındaki gibi). T-217: satıra bağlanan hazine talimatlarının sayfa resmi Investment (vadeli) ve FX (döviz)
sayfalarında, asılları kanıt paketinin kaynak/'ında (rapor/talimat_belgesi.py). Investment / Loan / FX'teki "Attachment File" köprüsü ayar STANDART_ARSIV_BAGLANTISI'ndan
(kurumun ağ arşiv klasörü; boşsa köprü yok). Denetim kaydında iki Excel de "rapor_indirildi" eylemidir; ayrıntıdaki `bicim` ayırır:
"genis" (mutabakat raporu) / "standart".
Ayrıntılı Excel yetkisi (T-116 2. adım; müdür: "çok şeffaf, denetçi uğraştırır"): ayar genis_excel_yalniz_yonetici (göç 0025,
PUT /api/ayarlar, varsayılan kapalı) açıkken rapor.xlsx'i yalnız yönetici indirir; başkasına 403 genis_excel_yalniz_yonetici ve
denetim kaydına "rapor_indirme_reddedildi" (bicim genis). standart.xlsx ve kanit.zip bu ayardan etkilenmez. Bayrağı ekran da gün
gövdesinden okur (mutabakat/api.py) ve kartı gizler; iki yer aynı sorguyu kullanır (mutabakat/sorgular.genis_excel_yalniz_yonetici).
Eski kapanış (T-106): üç gün indirmesi de `?calisma=N` alır — yalnız o günün (aynı şirket) KAPANMIŞ çalıştırması; değilse 404 kapanis_yok
(mutabakat/kapanislar.kapanisi_bul). İçerik o çalıştırmanın kendi sonuçlarından ve kullandığı dosyalardan, denetim satırları kapanış kaydına
kadar (rapor/veri.py): kapanışta inen dosyayla aynı baytlar (aynı marka ve sürümle). Verilmezse bugünkü gibi günün geçerli çalıştırması.
İndirmenin denetim kaydı ?calisma ile istendiğinde ayrıntıda "istenen_calisma" taşır (verilmezse kayıt bugünküyle aynı).
Ay raporu (T-90): şirket ve ay ay ucuyla (GET /api/aylar/{ay}) aynı çözülür — sıra oturum → şirket → ay (ay_api.ayi_coz: 422
ay_gecersiz); oturum açmış herkes kendi şirketleri için indirir, ayar yok (pano raporu gibi; ayrıntılı Excel yetkisi bu rapora
uygulanmaz). Aynı veri → bayt bayt aynı dosya (iç zaman veriden). Denetim kaydı "ay_raporu_indirildi", nesne "ay:KOD:YYYY-AA"; ayrıntıda
"tarih" YOK: olsaydı ay sonu gününün kanıt paketinin denetim satırlarına girer, kapanışta inen paketle tutmazdı (veri.denetim_satirlari).
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date
from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..mutabakat.ay_api import ayi_coz
from ..mutabakat.gun import Gun
from ..mutabakat.kapanislar import Kapanis, kapanisi_bul
from ..mutabakat.sorgular import ay_raporu_yalniz_yonetici, genis_excel_yalniz_yonetici
from ..oturum import gecerli_kullanici, istemci_adresi
from ..pano_donem import donem_analizi, donemi_coz
from ..sirketler import Sirket, gorunen_sirketler, gunu_coz, secili_sirket
from ..veritabani import baglanti
from .ay_excel import ay_excel_olustur
from .ay_veri import ay_raporu_verisi
from .etiketler import dil_sec
from .excel import excel_olustur
from .paket import paket_olustur
from .pano_excel import pano_excel_olustur
from .standart import standart_olustur
from .stil import Marka, marka_coz
from .talimat_belgesi import gomulecek_talimatlar
from .veri import denetim_satirlari, donem_onaylari, donem_tek_kademe_mi, gomulecek_dosyalar, kaynak_dosyalar, topla

yonlendirici = APIRouter()
gunluk = logging.getLogger("parity.rapor")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _veri(istek: Request, bag: psycopg.Connection, gun: Gun, dil: str = "tr", kapanis: Kapanis | None = None):  # type: ignore[no-untyped-def]
    """Raporun bilgisi; işlem mutabakatı (T-42) ayar ISLEM_MUTABAKATI açıkken eklenir (kapalıyken rapor bugünküyle aynı).
    `kapanis` (T-106): ?calisma=N ile istenen kapanmış çalıştırma (kapanisi_bul doğruladı)."""
    veri = topla(bag, gun, dil, islem_mutabakati=istek.app.state.ayarlar.islem_mutabakati, kapanis=kapanis)
    if veri is None:
        raise UygulamaHatasi(404, "calisma_yok", "Bu gün için henüz mutabakat çalıştırılmadı")
    return veri


def _kapanis(bag: psycopg.Connection, gun: Gun, calisma: int | None) -> Kapanis | None:
    """?calisma=N verildiyse o kapanış (değilse 404 kapanis_yok); verilmediyse None — bugünkü yol."""
    return None if calisma is None else kapanisi_bul(bag, gun, calisma)


def _dosya_idleri(veri, kapanis: Kapanis | None) -> list[int] | None:  # type: ignore[no-untyped-def]
    """Eski kapanışta o çalıştırmanın dosyaları (veri.dosyalar: görüntüden ya da günden); bugünkü yolda None (günün dosyaları)."""
    return None if kapanis is None else [int(d["id"]) for d in veri.dosyalar]


def _istenen(kapanis: Kapanis | None) -> dict[str, object]:
    """İndirme kaydının ek ayrıntısı: ?calisma ile istendiyse numarası; değilse boş (kayıt bugünküyle aynı)."""
    return {} if kapanis is None else {"istenen_calisma": kapanis.calisma}


def _indir(icerik: bytes, ad: str, tur: str) -> Response:
    return Response(icerik, media_type=tur, headers={"Content-Disposition": f'attachment; filename="{ad}"', "Cache-Control": "no-store"})


def _marka_dosyasi(istek: Request, ad: str) -> bytes | None:
    """MARKA_KLASORU'ndaki dosya (logo.png, marka.json). Klasör tanımsız ya da dosya yoksa None; okunamazsa günlüğe yazılır
    (sessiz değil) ve rapor markasız (varsayılan renk, logosuz) yine iner."""
    klasor = istek.app.state.ayarlar.marka_klasoru
    if not klasor:
        return None
    yol = Path(klasor) / ad
    try:
        return yol.read_bytes() if yol.is_file() else None
    except OSError as hata:
        gunluk.warning("marka dosyası okunamadı (%s): %s", yol, hata)
        return None


def _logo(istek: Request) -> bytes | None:
    """Kurum logosu (MARKA_KLASORU/logo.png) — günün raporunda Özet (sağ üst) ve Daily Transactions (T-41), pano Özet'inde (sol üst)."""
    return _marka_dosyasi(istek, "logo.png")


def _marka(istek: Request) -> Marka:
    """Raporun renkleri (MARKA_KLASORU/marka.json → renkler; T-57 beyaz etiket): ekranla aynı dosya, kod değişmeden değişir."""
    return marka_coz(_marka_dosyasi(istek, "marka.json"))


@yonlendirici.get("/api/gunler/{tarih}/rapor.xlsx")
def rapor(istek: Request, dil: str = "tr", calisma: int | None = None, gun: Gun = Depends(gunu_coz),
          kullanici: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Günün mutabakat raporu (ayrıntılı / geniş Excel). Ayar açıkken yönetici olmayana 403 (T-116 2. adım); ret de kanıttır:
    denetim kaydı hata işleyici işlemi geri alsa bile dursun diye hatadan ÖNCE kaydedilir (dosyalar._guvenli_bagla deseni).
    `calisma` (T-106): o kapanmış çalıştırmanın raporu."""
    if kullanici.rol != "yonetici" and genis_excel_yalniz_yonetici(bag):
        denetim.yaz(bag, "rapor_indirme_reddedildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                    ayrinti={**gun.denetim(), "bicim": "genis", "dil": dil_sec(dil)}, adres=istemci_adresi(istek))
        bag.commit()
        raise UygulamaHatasi(403, "genis_excel_yalniz_yonetici", "Ayrıntılı Excel'i yalnız yönetici indirebilir")
    kapanis = _kapanis(bag, gun, calisma)
    veri = _veri(istek, bag, gun, dil_sec(dil), kapanis)
    icerik = excel_olustur(veri, dil_sec(dil), _logo(istek), _marka(istek))
    denetim.yaz(bag, "rapor_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"calisma:{veri.calisma['id']}",
                ayrinti={**gun.denetim(), "bicim": "genis", "dil": dil_sec(dil), "ozet": hashlib.sha256(icerik).hexdigest(), **_istenen(kapanis)},
                adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"mutabakat_{gun.sirket_kodu}_{gun.tarih.isoformat()}.xlsx", XLSX)


@yonlendirici.get("/api/gunler/{tarih}/standart.xlsx")
def standart(istek: Request, calisma: int | None = None, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
             bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Günün standart Excel'i (T-116): kurumun alışılmış düzeni, aynı çalıştırmanın sonuçlarıyla; karşılaştırmada kullanılan ekstreler
    ve banka e-postaları gömülü (T-176: başka şirketin ekstresi, seçilmeyen kopya girmez); "Attachment File" köprüsü ayardan. Dil parametresi yok (düzen T-Base'in diliyle). Dosya adı Tuğçe'nin alışkanlığıyla.
    `calisma` (T-106): o kapanmış çalıştırmanın standart Excel'i, o çalıştırmanın belgeleri gömülü."""
    kapanis = _kapanis(bag, gun, calisma)
    veri = _veri(istek, bag, gun, kapanis=kapanis)
    calisma_id = int(veri.calisma["id"])
    # T-217: satıra bağlanan talimatların sayfa resmi (vadeli → Investment, döviz → FX); işlem sayfaları yoksa resim de yok
    talimatlar = [*gomulecek_talimatlar(bag, calisma_id), *gomulecek_talimatlar(bag, calisma_id, "doviz")] if veri.islemler is not None else []
    icerik = standart_olustur(veri, gomulecek_dosyalar(bag, calisma_id), arsiv_baglantisi=istek.app.state.ayarlar.standart_arsiv_baglantisi,
                              talimatlar=talimatlar)
    denetim.yaz(bag, "rapor_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"calisma:{veri.calisma['id']}",
                ayrinti={**gun.denetim(), "bicim": "standart", "ozet": hashlib.sha256(icerik).hexdigest(), **_istenen(kapanis)},
                adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"{gun.tarih:%d%m%Y} {gun.sirket_kodu} Daily Bank Reconcilation.xlsx", XLSX)


@yonlendirici.get("/api/gunler/{tarih}/kanit.zip")
def kanit_paketi(istek: Request, calisma: int | None = None, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
                 bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Günün kanıt paketi. `calisma` (T-106): o kapanmış çalıştırmanın paketi — kendi dosyalarıyla, denetim satırları kapanış kaydına kadar."""
    kapanis = _kapanis(bag, gun, calisma)
    veri = _veri(istek, bag, gun, kapanis=kapanis)
    icerik = paket_olustur(veri, kaynak_dosyalar(bag, gun, int(veri.calisma["id"]), _dosya_idleri(veri, kapanis)),
                           denetim_satirlari(bag, gun, veri, kapanis.denetim_sonu if kapanis else None), _logo(istek), _marka(istek))
    denetim.yaz(bag, "kanit_paketi_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"calisma:{veri.calisma['id']}", ayrinti={**gun.denetim(), "ozet": hashlib.sha256(icerik).hexdigest(), **_istenen(kapanis)},
                adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"kanit_{gun.sirket_kodu}_{gun.tarih.isoformat()}.zip", "application/zip")


@yonlendirici.get("/api/pano/donem/rapor.xlsx")
def pano_raporu(istek: Request, bas: date | None = None, son: date | None = None, dil: str = "tr",
                sirketler: list[Sirket] = Depends(gorunen_sirketler), kullanici: Kullanici = Depends(gecerli_kullanici),
                bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Pano dönem analizinin Excel raporu (T-69). Dönem ve şirket kapsamı GET /api/pano/donem ile aynı çözülür; sayılar aynı
    kaynaktan (pano_donem.donem_analizi) gelir, burada yeniden hesaplanmaz; logo ve renkler marka klasöründen (T-57); dönemin bütün
    çalıştırmaları tek kademe onaylıysa Günler'in boş kalacak iki onay sütunu gizlenir (T-57). Her indirme denetim kaydına yazılır."""
    dil = dil_sec(dil)
    idler = [s.id for s in sirketler]
    bas, son = donemi_coz(bag, idler, bas, son)
    donem = donem_analizi(bag, sirketler, bas, son, dil)
    icerik = pano_excel_olustur(donem, sirketler, donem_onaylari(bag, idler, bas, son), dil, _logo(istek), marka=_marka(istek),
                                tek_kademe=donem_tek_kademe_mi(bag, idler, bas, son))
    kapsam = "+".join(s.kod for s in sirketler)
    denetim.yaz(bag, "pano_raporu_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"donem:{kapsam}:{bas.isoformat()}:{son.isoformat()}",
                ayrinti={"sirketler": [s.kod for s in sirketler], "bas": bas.isoformat(), "son": son.isoformat(), "dil": dil,
                         "ozet": hashlib.sha256(icerik).hexdigest()}, adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"pano_{kapsam}_{bas.isoformat()}_{son.isoformat()}.xlsx", XLSX)


@yonlendirici.get("/api/aylar/{ay}/rapor")
def ay_raporu(ay: str, istek: Request, dil: str = "tr", sirket: Sirket = Depends(secili_sirket),
              kullanici: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Ayın Excel raporu (T-90): Özet · Ay sonu · Günler · Açık hesaplar; sayılar ve metinler Aylık mutabakat sayfasının aynı
    gövdesinden ve ay sonu gününün sonuç satırlarından (ay_veri.py). Şirket bağımlılıkta çözülür (oturum → şirket), ay burada (→ ay);
    her indirme denetim kaydına yazılır (dosya başı). T-155: ayar ay_raporu_yalniz_yonetici açıkken yönetici olmayana 403; ret de
    kanıttır, hatadan ÖNCE kaydedilir (günün geniş Excel'iyle aynı)."""
    yil, ay_no = ayi_coz(ay)
    dil = dil_sec(dil)
    if kullanici.rol != "yonetici" and ay_raporu_yalniz_yonetici(bag):
        denetim.yaz(bag, "rapor_indirme_reddedildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                    nesne=f"ay:{sirket.kod}:{yil:04d}-{ay_no:02d}", ayrinti={"bicim": "ay", "sirket": sirket.kod, "dil": dil},
                    adres=istemci_adresi(istek))
        bag.commit()
        raise UygulamaHatasi(403, "ay_raporu_yalniz_yonetici", "Ay raporunu yalnız yönetici indirebilir")
    veri = ay_raporu_verisi(bag, sirket, yil, ay_no, dil)
    icerik = ay_excel_olustur(veri, dil, _logo(istek), _marka(istek))
    denetim.yaz(bag, "ay_raporu_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"ay:{sirket.kod}:{veri.ay_metni}",
                ayrinti={"sirket": sirket.kod, "ay": veri.ay_metni, "dil": dil, "ozet": hashlib.sha256(icerik).hexdigest()},
                adres=istemci_adresi(istek))
    bag.commit()
    return _indir(icerik, f"aylik_mutabakat_{sirket.kod}_{veri.ay_metni}.xlsx", XLSX)
