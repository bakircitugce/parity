"""
İki raporun Özet sayfalarındaki ortak parçalar (T-57) — günün raporu (gun_ozet.py) ve pano dönem raporu (pano_ozet.py) aynı
görünsün, bir düzeltme ikisini birden düzeltsin (aynı tablonun iki ayrı çizimi = iki ayrı hata):
- bölümler arasında nefes satırı;
- "Sonuç sayıları" tablosu: sonuç adı ve sayısı ekrandaki durum renginde kalın, solda durum renginde şerit (zemin boyanmaz:
  B sütunu geniş olunca dolgu çubuk gibi duruyordu — önizlemede görüldü), altta Toplam (üst çizgi, açık zemin, kalın). Sayılar
  sütunlarında ortalı, başlık da ortalı: 🔴 T-57 denetimi (29.09) — günün Özet'inde B sütunu geniş olduğu için başlık ortada, sayılar
  en sağdaydı; ad ile sayı arasında büyük boşluk kalıyordu. Bölüm çizgisi sayfanın bölüm genişliğinde (`genislik`), bant yalnız tablonun
  iki sütununda.

Makinece okunan düzen korunur (test_rapor, test_pano_rapor, kabul/belge_denetimi.py): sonuç adı A'da, sayısı aynı satırın B'sinde;
yalnız sıfır olmayan sonuçlar, SONUC sırasıyla; "Toplam" bir kez.
"""

from __future__ import annotations

from collections.abc import Mapping

from .etiketler import SONUC
from .stil import ORTA, SOL, RaporStili, baslik_bandi, bolum_basligi, rozet, satir_bicimle, serit, toplam_satiri


def bosluk(ws, satir: int, yukseklik: float) -> int:  # type: ignore[no-untyped-def]
    """Bölümler arasında nefes: boş, alçak satır. Sonraki satırın numarasını döner."""
    ws.row_dimensions[satir].height = yukseklik
    return satir + 1


def sonuc_sayilari(ws, satir: int, basliklar: tuple[str, str, str, str], sayilar: Mapping[str, int], toplam: int,  # type: ignore[no-untyped-def]
                   dil: str, stil: RaporStili, genislik: int = 2) -> int:
    """`basliklar`: (bölüm başlığı, "Sonuç", sayı sütununun adı, "Toplam"); `sayilar`: sonuç kodu → sayı; `toplam`: Toplam satırının
    sayısı (günde hesap sayısı, dönemde hesap-gün); `genislik`: bölüm çizgisinin sütun sayısı. Tablodan sonraki satırı döner."""
    bolum, sonuc, adet, toplam_etiketi = basliklar
    satir = bosluk(ws, satir, 12)
    bolum_basligi(ws, satir, bolum, genislik, stil)
    satir = bosluk(ws, satir + 1, 4)
    ws.cell(row=satir, column=1, value=sonuc)
    ws.cell(row=satir, column=2, value=adet)
    baslik_bandi(ws, satir, 2, stil, yukseklik=22)
    for kod, ad in SONUC[dil].items():
        if sayilar.get(kod):
            satir += 1
            ws.cell(row=satir, column=1, value=ad)
            ws.cell(row=satir, column=2, value=sayilar[kod])
            satir_bicimle(ws, satir, "ma", stil)
            rozet(ws.cell(row=satir, column=1), kod, zeminli=False, hiza=SOL)
            rozet(ws.cell(row=satir, column=2), kod, zeminli=False, hiza=ORTA)
            serit(ws.cell(row=satir, column=1), kod)
    satir += 1
    ws.cell(row=satir, column=1, value=toplam_etiketi)
    ws.cell(row=satir, column=2, value=toplam)
    satir_bicimle(ws, satir, "ma", stil)
    toplam_satiri(ws, satir, 2, stil)
    ws.cell(row=satir, column=2).alignment = ORTA
    return satir + 1
