"""
İşlem mutabakatı sayfaları (T-42) — günün raporuna, YALNIZ işlem mutabakatı açıkken (ISLEM_MUTABAKATI; veri.islemler doluyken) üç
sayfa: "Investment (Vadeli)", "Loan (Kredi)", "FX (Döviz)". Adlar her dilde aynı (Tuğçe'nin şablonundaki adlar ve sırası, Daily
Transactions'tan sonra). Bayrak kapalıyken hiçbir sayfa eklenmez: rapor bugünkü raporun bayt bayt aynısıdır.

- Investment (Vadeli): vadeli_sayfasi.py (T-Base listesi + kontrol + banka girişi karşılaştırması).
- Loan (Kredi) ve FX (Döviz): bu sürümde kaynak dosya yok (T-Base'in bu iki listesi beş günde de boştu, Tuğçe yalnız boş ekranın
  resmini koyuyor). Sayfa şablonun başlıklarını ve TEK durum satırını gösterir: "işlem yok" beyanı (beyan eden, Türkiye saatiyle zaman)
  ya da "kontrol edilmedi" (liste de beyan da yok). Beyan eden KULLANICI ADIYLA yazılır: ad soyad profilden değişir, rapor sonradan
  değişmesin (veri.py'deki T-57 kuralı). Tuğçe'nin FX sayfasındaki "FX Conversion" kontrol sütunu yazılmaz: bu sürümde döviz için hiçbir
  denetim yapılmıyor, başlığı denetim varmış gibi okunurdu.
- Bilinmeyen durum kodu kodunun kendisiyle, gri görünür (sessizce "işlem yok"a dönmez).
- Yazdırma ayarı excel.py'deki ortak döngüde (sayfa.sayfa_duzeni): buradan her sayfanın tekrar eden başlık satırı, kimlik sütunları ve
  kâğıt eni döner.
"""

from __future__ import annotations

import math

from openpyxl import Workbook

from .islem_etiketleri import DOVIZ_KOLONLARI, DOVIZ_SAYFASI, ISLEM, KREDI_KOLONLARI, KREDI_SAYFASI, VADELI_SAYFASI
from .islem_ortak import BASLIK_SATIRI, baslik_blogu, durum_satiri, saat_yazisi, tablo_basligi
from .stil import RaporStili, genislikler, yazi_genisligi
from .vadeli_sayfasi import vadeli_sayfasi
from .veri import RaporVerisi

_LISTE_KOLONLARI = {"kredi": KREDI_KOLONLARI, "doviz": DOVIZ_KOLONLARI}
# Kimlik ve uzun yazı sütunlarının genişliği; ötekiler başlığın uzunluğundan (9–16, sarmalı başlık)
_OZEL_GENISLIK = {"Account No": 29, "Explanation": 24, "Description": 24, "Bank": 16, "Corr. Bank": 16, "Transaction No": 14}
_DURUM_KODU = {"islem_yok_beyani": "islem_yok_beyani", "yuklenmedi": "liste_yuklenmedi"}
_DURUM_SUTUNU = 3  # A–B her kâğıtta tekrar eder; cümle C'den başlar


def _genislik(baslik: str) -> float:
    if baslik in _OZEL_GENISLIK:
        return _OZEL_GENISLIK[baslik]
    return min(max(9, math.ceil((yazi_genisligi(baslik) * 1.1 + 12) / 7)), 16)


def _liste_durumu(bilgi: dict[str, object], liste: str, m: dict[str, str]) -> tuple[str, str]:
    """Kredi / döviz listesinin durum cümlesi ve renk kodu."""
    durum, ad = str(bilgi["durum"]), m[f"liste_{liste}"]
    if durum == "islem_yok_beyani":
        beyan: dict[str, object] = bilgi["beyan"]  # type: ignore[assignment]
        return m["islem_yok_beyani"].format(liste=ad, kisi=beyan["kullanici"], zaman=saat_yazisi(beyan["zaman"])), _DURUM_KODU[durum]
    if durum == "yuklenmedi":
        return m["liste_yuklenmedi"].format(liste=ad), _DURUM_KODU[durum]
    return m["bilinmeyen_durum"].format(kod=durum), ""


def _liste_sayfasi(ws, veri: RaporVerisi, dil: str, stil: RaporStili, logo: bytes | None, liste: str) -> None:  # type: ignore[no-untyped-def]
    m, basliklar = ISLEM[dil], ("#", *_LISTE_KOLONLARI[liste])
    genislikler(ws, 5, *(_genislik(b) for b in basliklar[1:]))
    baslik_blogu(ws, veri, m[f"baslik_{liste}"], stil, logo)
    tablo_basligi(ws, basliklar, stil)
    metin, kod = _liste_durumu(veri.islemler[liste], liste, m)  # type: ignore[index]
    durum_satiri(ws, BASLIK_SATIRI + 1, metin, kod, _DURUM_SUTUNU, len(basliklar), stil)
    ws.freeze_panes = ws.cell(row=BASLIK_SATIRI + 1, column=_DURUM_SUTUNU)


def islem_sayfalari(kitap: Workbook, veri: RaporVerisi, dil: str, stil: RaporStili,
                    logo: bytes | None) -> list[tuple[object, str, str, tuple[int, int]]]:
    """İşlem mutabakatı açıkken üç sayfayı kitaba ekler ve yazdırma ayarlarını döner: (sayfa, tekrar eden başlık satırı, her kâğıtta
    tekrar eden kimlik sütunları, (kâğıt eni, boyu)). Kapalıyken (veri.islemler None) hiçbir şey eklemez, boş liste döner."""
    if veri.islemler is None:
        return []
    vadeli, kredi, doviz = (kitap.create_sheet(ad) for ad in (VADELI_SAYFASI, KREDI_SAYFASI, DOVIZ_SAYFASI))
    vadeli_sayfasi(vadeli, veri, dil, stil, logo)
    _liste_sayfasi(kredi, veri, dil, stil, logo, "kredi")
    _liste_sayfasi(doviz, veri, dil, stil, logo, "doviz")
    tekrar = f"{BASLIK_SATIRI}:{BASLIK_SATIRI}"
    # Vadeli 26 sütun: üç kâğıt enine, # · Active · Bank her kâğıtta; kredi ve döviz 22 sütun: iki kâğıt, # ve ilk sütun her kâğıtta
    return [(vadeli, tekrar, "A:C", (3, 0)), (kredi, tekrar, "A:B", (2, 0)), (doviz, tekrar, "A:B", (2, 0))]
