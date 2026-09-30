"""
Raporların sayfa düzeyindeki görünümü (T-57) — yazdırma ayarı, kurum logosu, tutarların koşullu rengi, dosya özellikleri. Hücre
düzeyi (renk, yazı, bant, çizgi) stil.py'de; iki rapor da (excel.py, pano_excel.py) ikisini kullanır.

- Yazdırma: A4; ızgarasız, %100; dar kenar. Dar sayfalar kâğıt genişliğine sığar (1 × serbest). 🔴 T-57 denetimi (29.09, Excel'in
  kendi PDF'i): 15 sütunlu Sonuçlar ve Daily Transactions tek kâğıt enine sığdırılınca yaklaşık %52 ölçekle basılıyordu (gövde 5,2 pt,
  kâğıtta ve PDF'te okunmuyordu). Bu sayfalar iki kâğıt enine basılır (~%95, yazı ~9,5 pt): kimlik sütunu (hesap / sıra ve banka) her
  kâğıtta tekrar eder, kâğıt sırası önce yana sonra aşağı (bir satırın iki yarısı art arda gelir). A3 seçilmedi: bürodaki yazıcılar A4.
- Üst / alt bilgi belgeyle ölçeklenmez (sabit 8 punto). 🔴 T-57 denetimi: ölçekle küçülünce geniş sayfada 4 puntoya düşüyordu.
- Üst bilgi solda rapor · şirket · tarih, sağda sayfa no; alt bilgi ortada Parity · yalnız iç kullanım. Kullanıcıdan gelen yazıdaki "&"
  Excel'in kodu sayılmasın diye ikilenir. Çalışma anına bağlı alan yazılmaz: aynı çalıştırma → bayt bayt aynı dosya.
- Logo: kurum logosu, 60 px yüksekliğe oranlı (iki raporda aynı ölçek, kararlar T-69).
- Tutarların koşullu rengi — hücrenin değeri ve sayı biçimi değişmez, yalnız görünüm: eksi tutar kırmızı (muhasebe alışkanlığı),
  fark sütununda sıfır soluk gri (asıl fark göze çarpsın; T-57 denetimi: OK satırlarında her fark sütununda 0,00 tekrar ediyordu).
  Koşullu biçimin karşılaştırma sabiti ("0") hücre formülü değildir; raporda hesap yapılmaz kuralı bozulmaz.
"""

from __future__ import annotations

import io
from datetime import datetime

from openpyxl.drawing.image import Image as Resim
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.page import PageMargins

from .stil import GRI, SOLUK, YAZI_TIPI, durum_rengi

LOGO_YUKSEKLIK = 60  # iki raporda aynı ölçek (kararlar, T-69)
UST_ALT_PUNTO = 8


def sayfa_duzeni(ws, *, sekme: str, yatay: bool, ust_bilgi: str, sayfa_no: str, alt_bilgi: str,  # type: ignore[no-untyped-def]
                 tekrar: str | None = None, tekrar_sutun: str | None = None, sigdir: tuple[int, int] | None = (1, 0),
                 olcek: int | None = None) -> None:
    """Izgarasız, %100; A4, dar kenar; başlık satırı (`tekrar`, ör. "1:1") ve kimlik sütunu (`tekrar_sutun`, ör. "A:A") her
    kâğıtta; üst bilgi solda rapor · şirket · tarih, sağda sayfa no; alt bilgi ortada, belgeyle ölçeklenmez. `sigdir`: (en, boy)
    kâğıt sayısı, 0 = serbest; en > 1 ise kâğıt sırası önce yana. `sigdir=None` + `olcek`: sabit ölçek (elle sayfa sonu varken —
    Excel "sığdır" seçiliyken elle konan sayfa sonunu yok sayar; pano Günler). Üst bilgi Excel'in 255 karakter sınırına göre kısalır."""
    ws.sheet_view.showGridLines, ws.sheet_view.zoomScale = False, 100
    ws.sheet_properties.tabColor = sekme
    ws.page_setup.orientation, ws.page_setup.paperSize = ("landscape" if yatay else "portrait"), ws.PAPERSIZE_A4
    if sigdir:
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = sigdir
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        if sigdir[0] > 1:
            ws.page_setup.pageOrder = "overThenDown"
    elif olcek:
        ws.page_setup.scale = olcek
    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.75, bottom=0.75, header=0.3, footer=0.3)
    if tekrar:
        ws.print_title_rows = tekrar
    if tekrar_sutun:
        ws.print_title_cols = tekrar_sutun
    ws.HeaderFooter.scaleWithDoc = False
    for parca, metin in ((ws.oddHeader.left, ust_bilgi[:150].replace("&", "&&")), (ws.oddHeader.right, sayfa_no),
                         (ws.oddFooter.center, alt_bilgi)):
        parca.text, parca.size, parca.font, parca.color = metin, UST_ALT_PUNTO, f"{YAZI_TIPI},Regular", GRI


def tutar_renkleri(ws, eksi: str, sifir: str = "") -> None:  # type: ignore[no-untyped-def]
    """Koşullu renk: `eksi` aralık(lar)ında sıfırdan küçük tutar kırmızı (FARK rengi), `sifir` aralık(lar)ında (fark sütunları) 0
    soluk gri. Aralıklar boşlukla ayrılır ("G2:I9" ya da "I6:I20 K6:K20"); satır yoksa çağrılmaz."""
    ws.conditional_formatting.add(eksi, CellIsRule(operator="lessThan", formula=["0"], font=Font(color=durum_rengi("fark")[0])))
    if sifir:
        ws.conditional_formatting.add(sifir, CellIsRule(operator="equal", formula=["0"], font=Font(color=SOLUK)))


def piksel(ws, sutun: int) -> int:  # type: ignore[no-untyped-def]
    """Sütun genişliği (karakter) → piksel (Calibri 11'in rakam genişliği 7 px; Excel'in hesabıyla yaklaşık, 96 dpi)."""
    return int((ws.column_dimensions[get_column_letter(sutun)].width or 8.43) * 7)


def logo_ekle(ws, logo: bytes | None, sag_sutun: int | None = None,  # type: ignore[no-untyped-def]
              ortala: tuple[int, float] | None = None) -> None:
    """Kurum logosu, 60 px yüksekliğe oranlı. Varsayılan A1'in sol üstü (Daily Transactions); `sag_sutun` verilirse logonun sağ
    kenarı o sütunun sağ kenarına hizalanır (günün Özet'i: sağ üst); `ortala=(sütun sayısı, yükseklik pt)` verilirse logo ilk o
    kadar sütunun ve üstteki o yükseklikteki bandın ortasında (pano Özet'i: başlık bloğunun solundaki marka alanı). Sütun
    genişlikleri ve satır yükseklikleri önce verilmiş olmalı."""
    if not logo:
        return
    resim = Resim(io.BytesIO(logo))
    oran = LOGO_YUKSEKLIK / resim.height if resim.height else 1
    resim.width, resim.height = int(resim.width * oran), LOGO_YUKSEKLIK
    if sag_sutun is None and ortala is None:
        resim.anchor = "A1"
    else:
        son = ortala[0] if ortala else sag_sutun
        alan = sum(piksel(ws, s) for s in range(1, son + 1))  # type: ignore[operator]
        x, y = ((alan - resim.width) // 2, max(int(ortala[1] * 96 / 72 - resim.height) // 2, 0)) if ortala else (alan - resim.width - 4, 4)
        sutun = 1
        while sutun < son and x >= piksel(ws, sutun):  # type: ignore[operator]
            x, sutun = x - piksel(ws, sutun), sutun + 1
        resim.anchor = OneCellAnchor(_from=AnchorMarker(col=sutun - 1, colOff=pixels_to_EMU(max(x, 0)), row=0, rowOff=pixels_to_EMU(y)),
                                     ext=XDRPositiveSize2D(pixels_to_EMU(resim.width), pixels_to_EMU(resim.height)))
    ws.add_image(resim)


def belge_ozellikleri(kitap, baslik: str, konu: str, zaman: datetime) -> None:  # type: ignore[no-untyped-def]
    """Dosya özellikleri: üreten Parity, başlık ve konu (rapor adı, şirket, gün/dönem); oluşturma ve değişiklik zamanı çalıştırmanın
    zamanı (şimdiki saat değil — aynı çalıştırma, aynı bayt)."""
    kitap.properties.creator, kitap.properties.title, kitap.properties.subject = "Parity", baslik, konu
    kitap.properties.created = kitap.properties.modified = zaman.replace(tzinfo=None)
