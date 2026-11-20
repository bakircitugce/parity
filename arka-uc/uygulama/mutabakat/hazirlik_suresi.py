"""
Hazırlık süresi (T-207 parça 12; yeni tasarım) — bir günün İLK DOSYASINDAN HAZIRLAYANIN ONAYINA geçen süre, dakika olarak; dönem
analizinin (GET /api/pano/donem) `hazirlik` bölümü. Yalnız YENI_TASARIM açıkken eklenir (pano_donem.pano_donemi).

Neyi ölçer, neyi ölçmez (ekran da aynısını söyler):
- Ölçülen iki denetim kaydı arasındaki SAAT FARKIDIR: günün ilk "güne dosya eklendi" kaydı ile ondan sonraki ilk "hazırlayan onayladı"
  kaydı. Çalışılan süre DEĞİLDİR: beklenen ekstre, toplantı, öğle arası da içindedir.
- Yalnız iki kayıt AYNI yerel günde ise ölçülür (Türkiye saati). Dosyalar akşam yüklenip onay ertesi sabah verildiyse gece de süreye
  girerdi: o gün "ölçülemedi" sayılır (neden: baska_gun); yaklaşık bir değer uydurulmaz (AGENTS kural 9). Hazırlayanın onayı henüz yoksa
  (onay_yok) ya da günün dosya kaydı bulunamıyorsa (dosya_kaydi_yok) gün yine ölçülemez — ortalamaya girmez, sayısı ayrıca söylenir.
- Kaynak denetim kaydıdır (yalnız eklenir): gün sıfırlansa, dosya çıkarılsa ya da gün yeniden açılsa da ilk kayıtlar durur. İlk onay
  sayılır: geri gönderilip yeniden onaylanan günde sonraki onaylar süreyi uzatmaz.
- Kazanılan süre YALNIZ el işinin günlük süresi ayarla verildiyse (EL_ISI_DAKIKA) hesaplanır: ölçülen her gün için (el işi − ölçülen),
  işaretiyle toplanır (el işinden uzun süren gün eksi yazar). Ayar yoksa alan da yoktur: doğrulanmamış bir varsayımla rakam üretilmez.
- Yalnız TEK şirketlik kapsamda ölçülür: aynı kişi aynı sabah birden çok şirketi hazırlarsa süreler üst üste biner, toplamak yanlış olur
  (çok şirketli kapsamda bölüm {"kapsam": "cok_sirket"} döner).

Saf çekirdek (`sure_olc`, `olcumler`) veritabanına dokunmaz; `hazirlik_blogu` kayıtları okuyup ona verir.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta, timezone

import psycopg

from ..rapor.stil import TURKIYE_SAATI
from ..sirketler import Sirket

DOSYA_EKLENDI, ONAY_VERILDI = "gune_dosya_eklendi", "onay_verildi"
NEDENLER = ("dosya_kaydi_yok", "onay_yok", "baska_gun")
EL_ISI_EN_COK_DAKIKA = 24 * 60

_KAYITLAR = (
    "SELECT ayrinti ->> 'tarih', eylem, zaman FROM denetim_kaydi "
    "WHERE zaman >= %s AND eylem IN ('gune_dosya_eklendi', 'onay_verildi') AND ayrinti ->> 'sirket' = %s AND ayrinti ->> 'tarih' = ANY(%s) "
    "AND (eylem = 'gune_dosya_eklendi' OR ayrinti ->> 'kademe' = 'hazirlayan') ORDER BY zaman, id"
)


def sure_olc(ilk_dosya: datetime | None, onay: datetime | None) -> tuple[int | None, str | None]:
    """(dakika, None) ya da (None, neden). Dakika en yakın tam dakikaya (yarım yukarı); iki an aynı yerel günde değilse ölçülmez."""
    if ilk_dosya is None:
        return None, "dosya_kaydi_yok"
    if onay is None or onay < ilk_dosya:
        return None, "onay_yok"
    if ilk_dosya.astimezone(TURKIYE_SAATI).date() != onay.astimezone(TURKIYE_SAATI).date():
        return None, "baska_gun"
    return (int((onay - ilk_dosya).total_seconds()) + 30) // 60, None


def _iso(an: datetime | None) -> str | None:
    """Zaman damgası UTC olarak (veritabanı oturumunun saat dilimi ne olursa olsun aynı metin); ekran kendi saat dilimine çevirir."""
    return an.astimezone(timezone.utc).isoformat() if an else None


def olcumler(kayitlar: Iterable[tuple[str, str, datetime]], gunler: Sequence[date], el_isi_dakika: int | None) -> dict[str, object]:
    """Dönemin `hazirlik` bölümü. `kayitlar`: (günün ISO tarihi, eylem, zaman) — ZAMAN SIRASIYLA; `gunler`: dönemin karşılaştırılan günleri.
    Her gün için ilk dosya kaydı ve ONDAN SONRAKİ ilk hazırlayan onayı alınır (dosyadan önceki bir onay başka bir turun onayıdır)."""
    ilk_dosya: dict[str, datetime] = {}
    ilk_onay: dict[str, datetime] = {}
    for gun, eylem, zaman in kayitlar:
        if eylem == DOSYA_EKLENDI:
            ilk_dosya.setdefault(gun, zaman)
        elif eylem == ONAY_VERILDI and gun in ilk_dosya and zaman >= ilk_dosya[gun]:
            ilk_onay.setdefault(gun, zaman)
    satirlar: list[dict[str, object]] = []
    dakikalar: list[int] = []
    for gun in gunler:
        anahtar = gun.isoformat()
        baslangic, bitis = ilk_dosya.get(anahtar), ilk_onay.get(anahtar)
        dakika, neden = sure_olc(baslangic, bitis)
        if dakika is not None:
            dakikalar.append(dakika)
        satirlar.append({"tarih": anahtar, "ilkDosya": _iso(baslangic), "hazirlayanOnayi": _iso(bitis), "dakika": dakika, "neden": neden})
    olculen = len(dakikalar)
    # Ortalama tam dakikaya, yarım yukarı (tam sayı aritmetiği: kayan nokta yok)
    ortalama = (sum(dakikalar) * 2 + olculen) // (2 * olculen) if olculen else None
    govde: dict[str, object] = {"kapsam": "tek_sirket", "gunSayisi": len(satirlar), "olculenGun": olculen, "ortalamaDakika": ortalama,
                                "gunler": satirlar}
    if el_isi_dakika is not None:
        govde["elIsiDakika"] = el_isi_dakika
        govde["kazanilanDakika"] = sum(el_isi_dakika - d for d in dakikalar)
    return govde


def hazirlik_blogu(bag: psycopg.Connection, sirketler: Sequence[Sirket], gunler: Sequence[date], el_isi_dakika: int | None) -> dict[str, object]:
    """Dönem analizinin `hazirlik` bölümü: tek şirketlik kapsamda ölçümler, çok şirketlide yalnız nedenini söyleyen işaret."""
    if len(sirketler) != 1:
        return {"kapsam": "cok_sirket"}
    if not gunler:
        return olcumler((), (), el_isi_dakika)
    # Günün dosyası o günden önce eklenemez: en erken günün yerel gece yarısından itibaren bakmak yeter (zaman dizini kullanılır)
    esik = datetime.combine(min(gunler), time.min, tzinfo=TURKIYE_SAATI).astimezone(timezone.utc) - timedelta(days=1)
    kayitlar = bag.execute(_KAYITLAR, (esik, sirketler[0].kod, [g.isoformat() for g in gunler])).fetchall()
    return olcumler(kayitlar, gunler, el_isi_dakika)
