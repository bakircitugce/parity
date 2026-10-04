"""
Eski Excel (.xls, BIFF) okuma — T-Base'in "Export to Excel" çıktısı ve bazı bankaların e-posta ekleri (İş Bankası hesap
özeti) bu biçimde gelir (gerçek akış, docs/gercek-akis.md). İlk sayfa satır satır hücre değerlerine çevrilir:
metin olduğu gibi, sayı float (tablo.excel_sayisi yolu: kuruştan küçük hane ya da 10^13 üstü açık hata), tarih datetime,
hata hücresi (#N/A vb.) "#HATA" metni (boş SANILMAZ; tutar istenirse açık hata verir). BIFF formül sonucunu her zaman
saklar, "hesaplanmamış formül" durumu yoktur. Ham yazım (xlsx'teki gibi) BIFF'te yoktur: sayı hücresi ikili sayı olarak
gelir ve tutar olarak yalnız kesin okunabiliyorsa kabul edilir.
"""

from __future__ import annotations

import xlrd

from .teknik_hata import teknik_hata


def satirlar(icerik: bytes) -> list[list[object]]:
    """İlk sayfanın satırları (hücre değerleri listesi). Açılamazsa OkumaHatasi("dosya")."""
    try:
        kitap = xlrd.open_workbook(file_contents=icerik, on_demand=True)
        sayfa = kitap.sheet_by_index(0)
    except Exception as hata:  # bozuk ya da BIFF olmayan dosya (xlrd birçok özel hata türü fırlatır)
        raise teknik_hata("xls_acilamadi", hata) from None  # T-102: istisnanın adı günlükte, cümlede değil
    cikti: list[list[object]] = []
    for r in range(sayfa.nrows):
        satir: list[object] = []
        for c in range(sayfa.ncols):
            hucre = sayfa.cell(r, c)
            if hucre.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                satir.append(None)
            elif hucre.ctype == xlrd.XL_CELL_DATE:
                satir.append(xlrd.xldate_as_datetime(hucre.value, kitap.datemode))
            elif hucre.ctype == xlrd.XL_CELL_NUMBER:
                deger = float(hucre.value)
                satir.append(int(deger) if deger.is_integer() else deger)  # openpyxl ile aynı: tam sayı int gelir
            elif hucre.ctype == xlrd.XL_CELL_BOOLEAN:
                satir.append(bool(hucre.value))
            elif hucre.ctype == xlrd.XL_CELL_ERROR:
                satir.append("#HATA")
            else:
                satir.append(hucre.value)
        cikti.append(satir)
    return cikti


def sayfa_adi(icerik: bytes) -> str:
    """İlk sayfanın adı (T-Base dışa aktarımında tarih taşır); açılamazsa ""."""
    try:
        return str(xlrd.open_workbook(file_contents=icerik, on_demand=True).sheet_names()[0])
    except Exception:  # noqa: BLE001
        return ""
