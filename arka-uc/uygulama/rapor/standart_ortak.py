"""
Standart Excel'in (T-116) sayfa dosyalarının ortak parçaları: sayfa adları, tabloların ilk satırı, T-Base yazımı (TL, dörtlü boşluklu
IBAN), tutar hücresi, örnek satırın biçimini kopyalama, koşullu biçimin aralığını değiştirme, resmi hücreye çapalama.

Neden ayrı: standart.py (düzen, Daily Transactions, resimler, gömme) ve standart_islem.py (Investment / FX hücreleri) ikisi de bunları
kullanır; ikisi birbirini içe aktarmasın diye tek kaynak burada (T-129'da standart.py 300 satırı aşınca bölündü). ekran_resmi.py de
resme yazdığı hücreleri sayfayla aynı yazımla buradan alır; talimat_belgesi.py (T-217) talimat resimlerini resim_ekle ile koyar.
"""

from __future__ import annotations

import io
from copy import copy

from openpyxl.drawing.image import Image as Resim
from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor
from openpyxl.formatting.formatting import ConditionalFormattingList
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.worksheet import Worksheet

from .stil import tutar_degeri

EKRAN, GUNLUK, VADELI, KREDI, DOVIZ = ("Daily Transactions - Screen", "Daily Transactions", "Investment (Vadeli)", "Loan (Kredi)",
                                       "FX (Döviz)")
SAYFALAR = (EKRAN, GUNLUK, VADELI, KREDI, DOVIZ)
ILK_SATIR = 6  # her tabloda veri 6. satırdan başlar (5. satır başlık); şablonun 6. satırı biçim örneği


def tbase_para_birimi(pb: str) -> str:
    """T-Base'in yazımı: TRY → TL; ötekiler olduğu gibi (Tuğçe'nin SUMIF'leri 'TL' arar)."""
    return "TL" if pb == "TRY" else pb


def iban_bosluklu(iban: str) -> str:
    """T-Base dökümündeki yazım: dörtlü gruplar boşlukla (TR12 3456 …)."""
    duz = (iban or "").replace(" ", "")
    return " ".join(duz[i:i + 4] for i in range(0, len(duz), 4))


def sayi(deger: object) -> object:
    """Tutar metni ("1234.56") → sayı hücresi; boş → boş hücre."""
    if deger in (None, ""):
        return None
    return tutar_degeri(str(deger))


def ornek_bicimi_kopyala(ws: Worksheet, satir: int, sutunlar: range) -> None:
    """Şablonun örnek satırının (6) biçimini `satir`ın `sutunlar`ına kopyalar (6. satırın kendisine dokunmaz)."""
    if satir == ILK_SATIR:
        return
    for sutun in sutunlar:
        ws.cell(row=satir, column=sutun)._style = copy(ws.cell(row=ILK_SATIR, column=sutun)._style)  # noqa: SLF001


def resim_ekle(ws: Worksheet, png: bytes, hucre: str, ofset: tuple[int, int] = (0, 0)) -> None:
    """PNG'yi gerçek piksel boyutuyla hücrenin sol üst köşesine (+ ofset: sütun, satır içi EMU) çapalar (sayfa.logo_ekle deseni;
    çapa openpyxl'in hücre adresinden kurduğuyla aynı, yalnız uzaklık eklenir)."""
    resim = Resim(io.BytesIO(png))
    satir, sutun = coordinate_to_tuple(hucre)
    capa = OneCellAnchor()
    capa._from.row, capa._from.col = satir - 1, sutun - 1  # noqa: SLF001
    capa._from.colOff, capa._from.rowOff = ofset  # noqa: SLF001
    capa.ext.width, capa.ext.height = pixels_to_EMU(resim.width), pixels_to_EMU(resim.height)
    resim.anchor = capa
    ws.add_image(resim)


def kosullu_bicimi_uzat(ws: Worksheet, eski: str, yeni: str) -> None:
    """Şablondaki kuralın aralığını (ör. S6:T37) satır sayısına göre değiştirir; kural ve biçimi aynen kalır."""
    liste = ConditionalFormattingList()
    for cf in ws.conditional_formatting:
        aralik = yeni if str(cf.sqref) == eski else str(cf.sqref)
        for kural in cf.rules:
            liste.add(aralik, kural)
    ws.conditional_formatting = liste
