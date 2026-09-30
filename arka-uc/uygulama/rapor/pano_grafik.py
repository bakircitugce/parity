"""
Günler sayfasının sütun grafiği ve kâğıt düzeni (T-69; görünüm T-57) — Excel'in kendi grafiği: veri hücrelerden okunur (Günler E
sütunu), kütüphane yok, formül yok.

- Çubuklar ekrandaki yeşil (emerald-500, DonemGrafigi.tsx); köşeler düz, çubukta çizgi/gölge yok; grafik alanı ince açık gri çerçeve
  (ekrandaki kart); ızgara ince açık gri, %25 adımlı; yazılar Calibri, eksen yazısı gri; başlık kendi yerinde, çizim alanına binmez.
  14 güne kadar çubuğun üstünde oranı (ekran da 14 günden uzun dönemde çubuk yazısını gizliyor; sık çubukta yazılar üst üste biner).
- Kategori ekseni METİN ekseni, etiket kısa tarih (GG.AA, ekrandaki gibi). 🔴 T-69 keşfi (29.09, Excel'de ölçüldü): tarih
  hücrelerinden beslenen eksende Excel kendiliğinden tarih ekseni kuruyor, hafta sonları boş yuva oluyordu (22 iş günü → 30 yuva).
- Eksenler görünür: x_axis.delete = y_axis.delete = False. 🔴 yeni Excel sürümleri eksenleri varsayılan olarak gizliyordu.
- Yer: tablonun altı, bir boş satırdan sonra (1. satır başlık, veri 2. satırdan — test_pano_rapor sabitler; üste bir şey konamaz).
  İki hücreli çapa: sol kenar A'nın solu, sağ kenar tablonun son sütununun sağı, yükseklik 15 satır. Genişliği Excel kendi sütun
  ölçüsüyle çizer; gizli sütun genişliğe girmez. 🔴 T-57 denetimi: sabit cm genişlik ekran çözünürlüğüne göre tablodan %3–7 dar kalıyordu.
- Kâğıt (kagit_plani): tablo + grafik sabit ölçekle (%100'den %80'e kadar denenir) yerleştirilir; grafik tablonun SON kâğıdındaki
  boşluğa sığıyorsa oraya konur, sayfa sonları tablonun içine elle konur (sayfalama Excel'in satır ölçüsüne kalmasın). 🔴 T-57 denetimi
  (29.09): 30 iş gününden uzun dönemde grafik her zaman kendi kâğıdına geçiyor, tekrar eden başlık bandı grafiğin üstüne tek başına
  basılıyordu; 65 günlük dönemde tablonun son kâğıdında 3 satır kalmışken grafik ayrı kâğıda gidiyordu. Hiçbir ölçekte sığmıyorsa
  (tablo tek kâğıtta, altında yer yok: 23–30 gün) grafik kendi kâğıdına geçer; tablo tek kâğıt olduğu için başlık bandı tekrarlanmaz.
"""

from __future__ import annotations

from dataclasses import dataclass

from openpyxl.chart import BarChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText, Text
from openpyxl.chart.title import Title
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.drawing.text import CharacterProperties, Font, Paragraph, ParagraphProperties, RegularTextRun
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.pagebreak import Break

from .pano_hucre import CUBUK_YESIL
from .stil import CIZGI_RENGI, GRI, YAZI_TIPI, RaporStili, satir_sayisi

KISA_TARIH = "DD.MM"
ETIKETLI_EN_COK_GUN = 14
EKSEN_CIZGISI = "CBD5E1"  # slate-300: yatay eksen çizgisi, ızgaradan biraz koyu
GRAFIK_SATIRI = 15  # grafiğin yüksekliği (satır): 15 × 14,4–15 pt ≈ 7,6–7,9 cm
# A4 yatay (595 pt) − üst/alt kenar 0,75" (2 × 54 pt) = yazılabilir yükseklik. Başlık satırı 30 pt; veri satırı üst sınırla 15 pt
# (Excel 10 punto satırı ekran çözünürlüğüne göre 14,4–15 pt çiziyor; az tahmin sayfayı taşırır, çok tahmin yalnız boşluk bırakır).
KAGIT_PT, BASLIK_PT, SATIR_PT, EN_KUCUK_OLCEK = 487, 30, 15, 80
AD_PX = 24 * 7 + 5 - 12  # onay adı sütunu (24 genişlik ≈ 173 px) − girinti ve kenar payı


@dataclass(frozen=True)
class KagitPlani:
    """Günler'in yazdırma planı: `olcek` yüzde (sabit ölçek, sığdırma yok); `kesmeler` elle sayfa sonları (0 tabanlı satır: yeni
    kâğıdın ilk satırı); `tekrar`: tablo birden çok kâğıda yayılıyor, başlık satırı her kâğıtta."""
    olcek: int
    kesmeler: tuple[int, ...]
    tekrar: bool


def gun_yukseklikleri(onay_adlari: list[tuple[str, ...]]) -> list[float]:
    """Her gün satırının tahmini yüksekliği (pt): onay adları uzunsa satır iki satıra sarılır (birden çok şirketin onaylayanı)."""
    return [SATIR_PT * max([satir_sayisi(ad, AD_PX) for ad in adlar] or [1]) for adlar in onay_adlari]


def _sayfala(yukseklikler: list[float], kapasite: float) -> list[list[int]]:
    sayfalar: list[list[int]] = [[]]
    dolu = BASLIK_PT
    for i, yukseklik in enumerate(yukseklikler):
        if sayfalar[-1] and dolu + yukseklik > kapasite:
            sayfalar.append([])
            dolu = BASLIK_PT
        sayfalar[-1].append(i)
        dolu += yukseklik
    return sayfalar


def kagit_plani(yukseklikler: list[float]) -> KagitPlani:
    """Tablo (başlık + satırlar) ve altındaki grafik için ölçek ve sayfa sonları: grafik (bir boş satır + 15 satır) tablonun son
    kâğıdındaki boşluğa sığana dek ölçek %100'den %80'e iner; sığmazsa grafik kendi kâğıdına (%100)."""
    grafik = SATIR_PT * (1 + GRAFIK_SATIRI)
    for olcek in range(100, EN_KUCUK_OLCEK - 1, -1):
        kapasite = KAGIT_PT * 100 / olcek
        sayfalar = _sayfala(yukseklikler, kapasite)
        if kapasite - BASLIK_PT - sum(yukseklikler[i] for i in sayfalar[-1]) >= grafik:
            return KagitPlani(olcek, tuple(s[0] + 1 for s in sayfalar[1:]), len(sayfalar) > 1)
    sayfalar = _sayfala(yukseklikler, KAGIT_PT)
    return KagitPlani(100, tuple(s[0] + 1 for s in sayfalar[1:]) + (len(yukseklikler) + 2,), len(sayfalar) > 1)


def _yazi(boyut: float, renk: str, kalin: bool = False) -> CharacterProperties:
    return CharacterProperties(latin=Font(typeface=YAZI_TIPI), sz=int(boyut * 100), b=kalin, solidFill=renk)


def _metin(boyut: float, renk: str) -> RichText:
    """Eksen yazılarının biçimi (yazı tipi adı açık: başka programda serif'e düşmesin)."""
    ozellik = _yazi(boyut, renk)
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=ozellik), endParaRPr=ozellik)])


def _cizgi(renk: str | None) -> GraphicalProperties:
    return GraphicalProperties(ln=LineProperties(solidFill=renk) if renk else LineProperties(noFill=True))


def gunler_grafigi(ws, gun_sayisi: int, baslik: str, stil: RaporStili, son_sutun: int) -> None:  # type: ignore[no-untyped-def]
    """Günler tablosunun (A tarih, E oran; 2..gun_sayisi+1. satırlar) altına oran grafiği."""
    grafik = BarChart()
    grafik.type, grafik.legend, grafik.roundedCorners, grafik.gapWidth = "col", None, False, 60
    ozellik = _yazi(11, stil.marka.ana, kalin=True)
    grafik.title = Title(tx=Text(rich=RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=ozellik), r=[RegularTextRun(rPr=ozellik, t=baslik)])])),
                         overlay=False)
    grafik.add_data(Reference(ws, min_col=5, min_row=1, max_row=gun_sayisi + 1), titles_from_data=True)
    grafik.set_categories(Reference(ws, min_col=1, min_row=2, max_row=gun_sayisi + 1))
    grafik.series[0].graphicalProperties = GraphicalProperties(solidFill=CUBUK_YESIL, ln=LineProperties(noFill=True))
    x, y = grafik.x_axis, grafik.y_axis
    x.delete = y.delete = False  # 🔴 yeni Excel sürümleri eksenleri varsayılan gizliyordu
    x.auto, x.axPos, x.number_format = False, "b", KISA_TARIH  # metin ekseni: hafta sonu boş yuvası yok
    y.scaling.min, y.scaling.max, y.majorUnit, y.number_format = 0, 1, 0.25, "0%"
    y.majorGridlines = ChartLines(spPr=_cizgi(CIZGI_RENGI))
    x.spPr, y.spPr = _cizgi(EKSEN_CIZGISI), _cizgi(None)
    x.txPr, y.txPr = _metin(9, GRI), _metin(9, GRI)
    if gun_sayisi <= ETIKETLI_EN_COK_GUN:
        grafik.dataLabels = DataLabelList(showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False,
                                          numFmt="0.0%", dLblPos="outEnd", txPr=_metin(8, GRI))
    grafik.graphical_properties = _cizgi(CIZGI_RENGI)
    ilk = gun_sayisi + 2  # 0 tabanlı: tablonun son satırı (1 tabanlı gun_sayisi + 1), arada bir boş satır
    # üstten 6 px: sayfa sonu grafiğin hemen üstündeyse çerçeve çizgisi önceki kâğıda taşmasın
    grafik.anchor = TwoCellAnchor(_from=AnchorMarker(col=0, row=ilk, rowOff=pixels_to_EMU(6)),
                                  to=AnchorMarker(col=son_sutun, row=ilk + GRAFIK_SATIRI))
    ws.add_chart(grafik)


def gunler_kagidi(ws, plan: KagitPlani, gun_sayisi: int, son_sutun: int) -> None:  # type: ignore[no-untyped-def]
    """Yazdırma alanı (tablo + grafik) ve planın elle sayfa sonları; ölçek ve başlık tekrarı sayfa.sayfa_duzeni'nde."""
    ws.print_area = f"A1:{get_column_letter(son_sutun)}{gun_sayisi + 2 + GRAFIK_SATIRI}"
    for kesme in plan.kesmeler:
        ws.row_breaks.append(Break(id=kesme))
