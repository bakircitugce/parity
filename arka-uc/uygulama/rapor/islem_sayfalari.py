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
from copy import copy
from decimal import Decimal

from openpyxl import Workbook

from .islem_etiketleri import DOVIZ_KOLONLARI, DOVIZ_SAYFASI, ISLEM, KREDI_KOLONLARI, KREDI_SAYFASI, VADELI_SAYFASI
from .islem_ortak import BASLIK_SATIRI, baslik_blogu, durum_satiri, saat_yazisi, tablo_basligi
from .stil import tutar_degeri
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
    """Kredi / döviz listesinin durum cümlesi ve renk kodu. T-42c: çalıştırma listeye baktıysa (`liste` alanı) listenin durumu; liste
    yüklenmemişse beyan cümlesi (bugünkü)."""
    durum, ad = str(bilgi["durum"]), m[f"liste_{liste}"]
    kod = str(bilgi.get("liste", "yuklenmedi"))
    if kod != "yuklenmedi":
        dosya = str((bilgi.get("dosya") or {}).get("ad", ""))  # type: ignore[union-attr]
        hatali = len(bilgi.get("hatalar") or [])  # type: ignore[arg-type]
        eki = m["liste_hatali_eki"].format(sayi=hatali) if hatali else ""
        if kod == "satirlar":
            return m["liste_satirlar"].format(liste=ad, dosya=dosya, sayi=len(bilgi.get("satirlar") or []), hatali=eki), ""  # type: ignore[arg-type]
        if kod == "bos":
            return m["liste_bos"].format(liste=ad, dosya=dosya, hatali=eki), ""
        if kod == "okunamadi":
            return m["liste_okunamadi"].format(liste=ad, dosya=dosya), _DURUM_KODU["yuklenmedi"]
        if kod == "birden_cok_liste":
            return m["liste_birden_cok"].format(liste=ad), _DURUM_KODU["yuklenmedi"]
        return m["bilinmeyen_durum"].format(kod=kod), ""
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
    satirlar: list[dict[str, object]] = veri.islemler[liste].get("satirlar") or []  # type: ignore[index,union-attr]
    if satirlar:
        _liste_satirlari(ws, satirlar, basliklar, m, stil)
    ws.freeze_panes = ws.cell(row=BASLIK_SATIRI + 1, column=_DURUM_SUTUNU)


def _talimat_yazisi(talimat: dict[str, object] | None, m: dict[str, str]) -> str:
    if talimat is None:
        return ""
    durum = str(talimat["durum"])
    if durum == "tutmuyor":
        alanlar = ", ".join(m.get(f"talimat_alan_{a}", str(a)) for a in talimat.get("tutmayan", []))  # type: ignore[union-attr]
        return m["talimat_tutmuyor"].format(alanlar=alanlar)
    anahtar = durum if durum == "talimat_yok" else f"talimat_{durum}"  # etiket adı: talimat_yok (başına talimat_ eklenmez)
    return m.get(anahtar, m["bilinmeyen_durum"].format(kod=durum))


def _liste_satirlari(ws, satirlar: list[dict[str, object]], basliklar: tuple[str, ...], m: dict[str, str], stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """T-42c: T-Base'in satırları hücre hücre dosyadaki yazıyla (Amount, Corr. Amount, Rate sayı); sonda talimat sütunu
    (TALIMAT_KONTROLU açıkken satırda `talimat` varsa). Başlık biçimi komşu başlıktan kopyalanır."""
    talimatli = any("talimat" in s for s in satirlar)
    son = len(basliklar) + 1
    if talimatli:
        kaynak, hedef = ws.cell(row=BASLIK_SATIRI, column=son - 1), ws.cell(row=BASLIK_SATIRI, column=son, value=m["talimat_sutunu"])
        hedef.font, hedef.fill, hedef.alignment, hedef.border = copy(kaynak.font), copy(kaynak.fill), copy(kaynak.alignment), copy(kaynak.border)
        ws.column_dimensions[hedef.column_letter].width = 28
    for i, s in enumerate(satirlar):
        satir = BASLIK_SATIRI + 2 + i
        alan = {str(b): str(y) for b, y in s.get("alanlar") or []}  # type: ignore[union-attr]
        ws.cell(row=satir, column=1, value=int(s["satirNo"])).font = stil.govde  # type: ignore[call-overload]
        for sutun, baslik in enumerate(basliklar[1:], start=2):
            deger: object = alan.get(baslik, "")
            if baslik == "Amount":
                deger = tutar_degeri(str(s["tutar"]))
            elif baslik == "Corr. Amount":
                deger = tutar_degeri(str(s["karsiTutar"]))
            elif baslik == "Rate":
                deger = Decimal(str(s["kur"]))
            ws.cell(row=satir, column=sutun, value=deger).font = stil.govde
        if talimatli:
            ws.cell(row=satir, column=son, value=_talimat_yazisi(s.get("talimat"), m)).font = stil.govde  # type: ignore[arg-type]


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
