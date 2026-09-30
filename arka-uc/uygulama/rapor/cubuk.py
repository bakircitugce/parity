"""
Veri çubuklarını düz dolgulu yapar (T-57) — Excel 2010'un koşullu biçim uzantısı (x14) sayfa XML'ine eklenir.

Neden: openpyxl 3.1.5 veri çubuğunu yalnız Excel 2007 biçiminde yazar; Excel onu sağa doğru beyaza solan geçişli renk olarak
çizer, ucu belirsizdir ("eski Excel" görünümü — T-57 denetimi, 29.09). Excel 2010 ve sonrası, kuralın yanına eklenen x14 uzantısını
okuyup çubuğu düz renkle (geçişsiz, çerçevesiz) çizer; uzantıyı tanımayan program 2007 kuralıyla çizmeye devam eder (bozulmaz).
Yeni bağımlılık yok: kaydedilmiş xlsx'in sayfa XML'i düz metin olarak işlenir (openpyxl'in yazdığı biçim sabit ve tek satırdır).

- Her 2007 veri çubuğu kuralına x14 kimliği (<x14:id>) eklenir; sayfanın sonuna aynı kimlikle x14 kuralı yazılır: aynı eşikler
  (cfvo), aynı en kısa / en uzun boy, gradient="0" (düz dolgu), çerçevesiz. Renk 2007 kuralındaki renktir.
- Eksen yok (axisPosition="none"): değerler hiç eksi değil (sayı, oran). 🔴 T-57 son denetimi (29.09): bütün sayılar 0 olan
  tabloda (ör. son günde açık kalem yok) Excel otomatik ekseni hücrelerin ortasından siyah kesikli çizgi olarak çiziyordu.
- Kimlikler sayfa ve kural sırasından türetilir: aynı girdi → aynı bayt (kanıt kuralı; sabit_zip'ten önce çalışır).
- Veri çubuğu olmayan sayfaya dokunulmaz.
"""

from __future__ import annotations

import io
import re
import zipfile

_KURAL = re.compile(r'<conditionalFormatting sqref="([^"]+)"><cfRule type="dataBar" priority="(\d+)">'
                    r'<dataBar( [^>]*)?>(.*?)</dataBar></cfRule></conditionalFormatting>', re.S)
_ESIK = re.compile(r'<cfvo type="(\w+)"(?: val="([^"]*)")? ?/>')
_BOY = re.compile(r'(minLength|maxLength)="(\d+)"')
_X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
_XM = "http://schemas.microsoft.com/office/excel/2006/main"
_KURAL_URI, _SAYFA_URI = "{B025F937-C7B1-47D3-B67F-A62EFF666E3E}", "{78C0D931-6437-407d-A8EE-F0AAD7539E65}"


def _kimlik(sayfa: int, sira: int) -> str:
    return f"{{00000000-0000-4000-8000-{sayfa:04X}{sira:08X}}}"


def _x14_esik(tur: str, deger: str) -> str:
    """2007 eşiği (<cfvo type val>) → x14 eşiği; değeri olmayan eşik ("max") değersiz kalır."""
    return f'<x14:cfvo type="{tur}"><xm:f>{deger}</xm:f></x14:cfvo>' if deger != "" else f'<x14:cfvo type="{tur}"/>'


def _sayfa(xml: str, sayfa: int) -> str:
    """Bir sayfa XML'i: 2007 veri çubuklarına x14 kimliği + sayfa sonuna x14 kuralları."""
    ekler: list[str] = []

    def degistir(e: re.Match[str]) -> str:
        kimlik = _kimlik(sayfa, len(ekler) + 1)
        boy = dict(_BOY.findall(e.group(3) or ""))
        esikler = "".join(_x14_esik(t, v) for t, v in _ESIK.findall(e.group(4)))
        ekler.append(f'<x14:conditionalFormatting xmlns:xm="{_XM}"><x14:cfRule type="dataBar" id="{kimlik}">'
                     f'<x14:dataBar minLength="{boy.get("minLength", "10")}" maxLength="{boy.get("maxLength", "90")}" gradient="0" axisPosition="none">'
                     f'{esikler}<x14:negativeFillColor rgb="FFC70036"/><x14:axisColor rgb="FF000000"/></x14:dataBar></x14:cfRule>'
                     f'<xm:sqref>{e.group(1)}</xm:sqref></x14:conditionalFormatting>')
        return (f'<conditionalFormatting sqref="{e.group(1)}"><cfRule type="dataBar" priority="{e.group(2)}">'
                f'<dataBar{e.group(3) or ""}>{e.group(4)}</dataBar><extLst><ext uri="{_KURAL_URI}" xmlns:x14="{_X14}">'
                f'<x14:id>{kimlik}</x14:id></ext></extLst></cfRule></conditionalFormatting>')

    xml = _KURAL.sub(degistir, xml)
    if not ekler:
        return xml
    uzanti = (f'<extLst><ext uri="{_SAYFA_URI}" xmlns:x14="{_X14}"><x14:conditionalFormattings>{"".join(ekler)}'
              f'</x14:conditionalFormattings></ext></extLst>')
    return xml.replace("</worksheet>", uzanti + "</worksheet>", 1)


def duz_cubuklar(icerik: bytes) -> bytes:
    """xlsx baytları → veri çubukları düz dolgulu xlsx baytları (öteki parçalar olduğu gibi)."""
    cikti = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(icerik)) as giris, zipfile.ZipFile(cikti, "w", zipfile.ZIP_DEFLATED) as yeni:
        for sira, parca in enumerate(giris.infolist(), start=1):
            veri = giris.read(parca.filename)
            if parca.filename.startswith("xl/worksheets/sheet") and b'type="dataBar"' in veri:
                veri = _sayfa(veri.decode("utf-8"), sira).encode("utf-8")
            yeni.writestr(parca, veri)
    return cikti.getvalue()
