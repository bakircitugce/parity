"""
Excel'e belge GÖMME (T-116 standart Excel): günün ekstreleri (PDF, e-posta .msg, metin) tablonun altında SİMGE olarak — Excel'in
"Nesne ekle → simge olarak göster"inin paket içinde yazdığının birebir aynısı (kalıplar Tuğçe'nin gerçek dosyasından). Excel burada
yok; bu yüzden Excel'in kendi işaretlemesi aşağıdaki gibi aynen üretilir. Girdi openpyxl'in yazdığı xlsx'tir (standart.py).

Her nesne için pakete eklenenler (N numaraları mevcut parçalardan devam eder; sayfanın rId'leri çakışmaz):
- xl/embeddings/oleObjectN.bin — nesnenin kendisi (ole_nesne.py: PDF → Acrobat Document, ötekiler → Packager Shell Object).
- xl/media/imageN.png — simge (simge.py, 96×72); sayfanın _rels'inden (objectPr) ve VML'nin _rels'inden aynı resme bağ.
- Sayfa XML'inde <oleObjects> (şema sırasında drawing → legacyDrawing → … → oleObjects): Excel 2010+ kalıbı —
  <mc:AlternateContent><mc:Choice Requires="x14"><oleObject progId dvAspect="DVASPECT_ICON" shapeId r:id><objectPr defaultSize="0"
  r:id><anchor moveWithCells="1"><from>…</from><to>…</to></anchor></objectPr></oleObject></mc:Choice><mc:Fallback><oleObject …/>
  </mc:Fallback></mc:AlternateContent>. Çapa: from = (sütun, sütun içi uzaklık EMU, satır, 0); to = verilen bitiş (sütun, EMU) — yoksa
  aynı sütunda sol kenar + 914400 EMU (1 inç) —, satır+4, 25400. Simgelerin yeri ve bitişi (Tuğçe'nin dizilişi, T-129) çağıranda
  hesaplanır (simge_dizilisi.py); burada yalnız yazılır.
  shapeId'ler 1025'ten artar (Excel sayfa başına 1024·k + n). Kök elemanda xmlns:r, xmlns:mc, xmlns:xdr, xmlns:x14 tanımlıdır.
- xl/drawings/vmlDrawingN.vml (+ _rels: simge resimleri) ve sayfada <legacyDrawing r:id>: her simge bir <v:shape id="_x0000_s{shapeId}"
  type="#_x0000_t75" style="position:absolute;margin-left:…pt;margin-top:…pt;width:1in;height:54pt;z-index:n"> + <v:imagedata o:relid>
  + <x:ClientData ObjectType="Pict"><x:SizeWithCells/><x:Anchor>sütun, sol px, satır, 0, bitiş sütunu, bitiş px, satır+4, 3</x:Anchor>
  <x:CF>Pict</x:CF><x:AutoPict/></x:ClientData> (px = EMU / 9525, 96 DPI; uzaklıksız simgede "sütun, 0, …, sütun, 96, …"). Kenar
  boşlukları yaklaşıktır (sütun 48 pt, satır 13 pt sayılır, sütun içi uzaklık eklenir); Excel çapadan yeniden hesaplar.
  o:idmap data = shapeId >> 10.
- xl/drawings/drawingN.xml (+ sayfada <drawing r:id>; sayfanın çizimi zaten varsa — resim — ONA eklenir): nesne başına gizli şekil,
  <mc:AlternateContent><mc:Choice Requires="a14"><xdr:twoCellAnchor editAs="oneCell"> … <xdr:sp> <xdr:cNvPr id=shapeId name="Object n"
  hidden="1"> <a14:compatExt spid="_x0000_s{shapeId}"/> … </xdr:twoCellAnchor></mc:Choice><mc:Fallback/></mc:AlternateContent>.
- [Content_Types].xml: Default png + vml (yoksa), her oleObject için Override application/vnd.openxmlformats-officedocument.oleObject,
  yeni çizim için drawing+xml Override.

Zip deterministiktir (mevcut parçalar olduğu gibi, yeni parçalar sabit tarihle); çağıran sonra excel.sabit_zip uygular. Sayfada zaten
<legacyDrawing> (yorumlar) ya da <oleObjects> varsa açık hata: üstüne sessizce yazılmaz. Nesne listesi boşsa girdi değişmeden döner.
"""

from __future__ import annotations

import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from typing import Sequence

from .ole_nesne import ACROBAT_PROGID, PAKET_PROGID, acrobat_nesnesi, paket_nesnesi
from .simge import simge_png

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
A14 = "http://schemas.microsoft.com/office/drawing/2010/main"
X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
ILISKI = R + "/"  # ilişki türleri: oleObject, image, vmlDrawing, drawing
OLE_ICERIK_TURU = "application/vnd.openxmlformats-officedocument.oleObject"
CIZIM_ICERIK_TURU = "application/vnd.openxmlformats-officedocument.drawing+xml"
VARSAYILANLAR = {"png": "image/png", "vml": "application/vnd.openxmlformats-officedocument.vmlDrawing"}
ILK_SHAPE_ID = 1025
INC_EMU, SATIR_OFSET_EMU, YUKSEKLIK_SATIR = 914400, 25400, 4  # simge 1 inç geniş, 4 satır + 2 pt yüksek
PX_EMU, PT_EMU, SATIR_OFSET_PX = 9525, 12700, 3  # VML çapasının pikseli 96 DPI'da 9525 EMU; 1 pt = 12700 EMU
SUTUN_PT, SATIR_PT = 48, 13  # VML kenar boşluğu yaklaşımı
_SONRAKI = {  # şema sırası: elemanın ARDINDAN gelebilecek kardeşler (yeni eleman ilkinin önüne konur)
    "drawing": ("legacyDrawing", "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls", "webPublishItems", "tableParts", "extLst"),
    "legacyDrawing": ("legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls", "webPublishItems", "tableParts", "extLst"),
    "oleObjects": ("controls", "webPublishItems", "tableParts", "extLst"),
}
_BILDIRIM = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_SABIT_TARIH = (1980, 1, 1, 0, 0, 0)
for _onek, _uri in (("r", R), ("mc", MC), ("xdr", XDR), ("a", A), ("a14", A14), ("x14", X14)):
    ET.register_namespace(_onek, _uri)

_OLE_OBJESI = (
    f'<mc:AlternateContent xmlns="{MAIN}" xmlns:mc="{MC}" xmlns:r="{R}" xmlns:xdr="{XDR}"><mc:Choice Requires="x14">'
    '<oleObject progId="{progId}" dvAspect="DVASPECT_ICON" shapeId="{shapeId}" r:id="{rIdO}"><objectPr defaultSize="0" r:id="{rIdI}">'
    '<anchor moveWithCells="1"><from><xdr:col>{sutun}</xdr:col><xdr:colOff>{sol_ofset}</xdr:colOff><xdr:row>{satir}</xdr:row><xdr:rowOff>0</xdr:rowOff></from>'
    f'<to><xdr:col>{{sag_sutun}}</xdr:col><xdr:colOff>{{sag_ofset}}</xdr:colOff><xdr:row>{{satir_son}}</xdr:row><xdr:rowOff>{SATIR_OFSET_EMU}</xdr:rowOff></to>'
    '</anchor></objectPr></oleObject></mc:Choice><mc:Fallback><oleObject progId="{progId}" dvAspect="DVASPECT_ICON" shapeId="{shapeId}" r:id="{rIdO}"/>'
    '</mc:Fallback></mc:AlternateContent>')
_VML_BASI = (
    '<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel">'
    '<o:shapelayout v:ext="edit"><o:idmap v:ext="edit" data="{idmap}"/></o:shapelayout>'
    '<v:shapetype id="_x0000_t75" coordsize="21600,21600" o:spt="75" o:preferrelative="t" path="m@4@5l@4@11@9@11@9@5xe" filled="f" stroked="f">'
    '<v:stroke joinstyle="miter"/><v:formulas><v:f eqn="if lineDrawn pixelLineWidth 0"/><v:f eqn="sum @0 1 0"/><v:f eqn="sum 0 0 @1"/>'
    '<v:f eqn="prod @2 1 2"/><v:f eqn="prod @3 21600 pixelWidth"/><v:f eqn="prod @3 21600 pixelHeight"/><v:f eqn="sum @0 0 1"/>'
    '<v:f eqn="prod @6 1 2"/><v:f eqn="prod @7 21600 pixelWidth"/><v:f eqn="sum @8 21600 0"/><v:f eqn="prod @7 21600 pixelHeight"/>'
    '<v:f eqn="sum @10 21600 0"/></v:formulas><v:path o:extrusionok="f" gradientshapeok="t" o:connecttype="rect"/>'
    '<o:lock v:ext="edit" aspectratio="t"/></v:shapetype>')
_VML_SEKLI = (
    '<v:shape id="_x0000_s{shapeId}" type="#_x0000_t75" style=\'position:absolute;margin-left:{sol}pt;margin-top:{ust}pt;width:1in;'
    'height:{yukseklik}pt;z-index:{z}\' filled="t" fillcolor="window [65]" stroked="t" strokecolor="windowText [64]" o:insetmode="auto">'
    '<v:fill color2="window [65]"/><v:imagedata o:relid="{rId}" o:title=""/><x:ClientData ObjectType="Pict"><x:SizeWithCells/>'
    f'<x:Anchor>{{sutun}}, {{sol_px}}, {{satir}}, 0, {{sag_sutun}}, {{sag_px}}, {{satir_son}}, {SATIR_OFSET_PX}</x:Anchor><x:CF>Pict</x:CF><x:AutoPict/>'
    '</x:ClientData></v:shape>')
_CIZIM_SEKLI = (
    f'<mc:AlternateContent xmlns:mc="{MC}" xmlns:xdr="{XDR}" xmlns:a="{A}"><mc:Choice xmlns:a14="{A14}" Requires="a14">'
    '<xdr:twoCellAnchor editAs="oneCell"><xdr:from><xdr:col>{sutun}</xdr:col><xdr:colOff>{sol_ofset}</xdr:colOff><xdr:row>{satir}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
    f'<xdr:to><xdr:col>{{sag_sutun}}</xdr:col><xdr:colOff>{{sag_ofset}}</xdr:colOff><xdr:row>{{satir_son}}</xdr:row><xdr:rowOff>{SATIR_OFSET_EMU}</xdr:rowOff></xdr:to>'
    '<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{shapeId}" name="Object {n}" hidden="1"><a:extLst>'
    '<a:ext uri="{{63B3BB69-23CF-44E3-9099-C40C66FF867C}}"><a14:compatExt spid="_x0000_s{shapeId}"/></a:ext></a:extLst></xdr:cNvPr><xdr:cNvSpPr/></xdr:nvSpPr>'
    '<xdr:spPr bwMode="auto"><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    '<a:solidFill><a:srgbClr val="FFFFFF" mc:Ignorable="a14" a14:legacySpreadsheetColorIndex="65"/></a:solidFill><a:ln w="9525"><a:solidFill>'
    '<a:srgbClr val="000000" mc:Ignorable="a14" a14:legacySpreadsheetColorIndex="64"/></a:solidFill><a:prstDash val="solid"/><a:miter lim="800000"/>'
    '<a:headEnd/><a:tailEnd type="none" w="med" len="med"/></a:ln><a:effectLst/></xdr:spPr></xdr:sp><xdr:clientData/></xdr:twoCellAnchor>'
    '</mc:Choice><mc:Fallback/></mc:AlternateContent>')


class GommeHatasi(ValueError):
    """Paket beklenen biçimde değil (sayfa yok, sayfada zaten yorum/nesne var): sessizce üstüne yazılmaz."""


@dataclass(frozen=True)
class GomulecekNesne:
    ad: str  # dosya adı (simgenin altındaki yazı ve paketin içindeki ad)
    icerik: bytes
    tur: str  # "pdf" → Acrobat Document nesnesi (PDF içerik akışı); "paket" → Packager Shell Object (her tür dosya)
    sutun: int  # simgenin sol üst köşesinin sütunu, 0 tabanlı (Excel çapası)
    satir: int  # simgenin sol üst köşesinin satırı, 0 tabanlı
    sutun_ofset: int = 0  # sol kenarın `sutun` içindeki uzaklığı, EMU (Tuğçe'nin aralıkları sütun sınırına denk gelmez)
    bitis: tuple[int, int] | None = None  # sağ kenar (sütun 0 tabanlı, EMU); yoksa aynı sütunda sol kenar + 1 inç


def _yerel(etiket: str) -> str:
    return etiket.rsplit("}", 1)[-1]


def _xml_baytlari(kok: ET.Element, varsayilan: str, ek: dict[str, str] | None = None) -> bytes:
    """Ağacı Excel'in yazdığı gibi serileştirir: `varsayilan` ad alanı önek almaz (xmlns), ötekiler kayıtlı önekleriyle kökte."""
    for e in kok.iter():
        if isinstance(e.tag, str) and e.tag.startswith("{" + varsayilan + "}"):
            e.tag = _yerel(e.tag)
    kok.set("xmlns", varsayilan)
    for ad, uri in (ek or {}).items():
        kok.set(f"xmlns:{ad}", uri)
    return _onekli_xml(kok)


def _onekli_xml(kok: ET.Element) -> bytes:
    """Çizim parçası gibi her elemanı önekli (xdr:, a:, mc:, a14:) yazılan parça; önekler kökte bildirilir."""
    return (_BILDIRIM + ET.tostring(kok, encoding="unicode")).encode("utf-8")


def _hedef_yolu(kaynak: str, hedef: str) -> str:
    return hedef.lstrip("/") if hedef.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(kaynak), hedef))


def _sayfa_yolu(parcalar: dict[str, bytes], sayfa: str) -> str:
    kitap, iliskiler = ET.fromstring(parcalar["xl/workbook.xml"]), ET.fromstring(parcalar["xl/_rels/workbook.xml.rels"])
    kimlikler = {s.get("name"): s.get(f"{{{R}}}id") for s in kitap.iter(f"{{{MAIN}}}sheet")}
    if sayfa not in kimlikler:
        raise GommeHatasi(f"çalışma kitabında sayfa yok: {sayfa!r} (olanlar: {sorted(k for k in kimlikler if k)})")
    hedefler = {i.get("Id"): i.get("Target") for i in iliskiler}
    return _hedef_yolu("xl/workbook.xml", str(hedefler[kimlikler[sayfa]]))


def _sonraki_numara(parcalar: dict[str, bytes], kalip: str) -> int:
    """`kalip` xl/drawings/drawing{}.xml gibi; mevcut en büyük numaranın bir sonrası (yoksa 1)."""
    desen = re.compile("^" + re.escape(kalip).replace(r"\{\}", r"(\d+)") + "$")
    return max((int(e.group(1)) for ad in parcalar for e in [desen.match(ad)] if e), default=0) + 1


def _rels_yukle(parcalar: dict[str, bytes], yol: str) -> ET.Element:
    return ET.fromstring(parcalar[yol]) if yol in parcalar else ET.Element(f"{{{PR}}}Relationships")


def _iliski_ekle(rels: ET.Element, tur: str, hedef: str) -> str:
    """Sayfanın ilişkilerine yeni rId (mevcutlarla çakışmaz) ekler, kimliği döner."""
    var = {i.get("Id") for i in rels}
    n = max((int(k[3:]) for k in var if k and k.startswith("rId") and k[3:].isdigit()), default=0) + 1
    while f"rId{n}" in var:
        n += 1
    ET.SubElement(rels, f"{{{PR}}}Relationship", Id=f"rId{n}", Type=ILISKI + tur, Target=hedef)
    return f"rId{n}"


def _sirali_ekle(kok: ET.Element, eleman: ET.Element) -> None:
    """Sayfa kökünde elemanı şema sırasına göre yerleştirir: ardından gelebilecek ilk kardeşin önüne, yoksa sona."""
    for i, cocuk in enumerate(kok):
        if _yerel(str(cocuk.tag)) in _SONRAKI[_yerel(str(eleman.tag))]:
            kok.insert(i, eleman)
            return
    kok.append(eleman)


def _cizim(parcalar: dict[str, bytes], sayfa_yolu: str, kok: ET.Element, rels: ET.Element) -> tuple[str, ET.Element, bool]:
    """Sayfanın çizim parçası: varsa o (yol, ağaç, False); yoksa yeni parça + <drawing r:id> (yol, ağaç, True)."""
    cizim = kok.find(f"{{{MAIN}}}drawing")
    if cizim is not None:
        hedefler = {i.get("Id"): i.get("Target") for i in rels}
        yol = _hedef_yolu(sayfa_yolu, str(hedefler[cizim.get(f"{{{R}}}id")]))
        return yol, ET.fromstring(parcalar[yol]), False
    yol = f"xl/drawings/drawing{_sonraki_numara(parcalar, 'xl/drawings/drawing{}.xml')}.xml"
    agac = ET.Element(f"{{{XDR}}}wsDr")
    _sirali_ekle(kok, ET.Element(f"{{{MAIN}}}drawing", {f"{{{R}}}id": _iliski_ekle(rels, "drawing", "../drawings/" + posixpath.basename(yol))}))
    return yol, agac, True


def _icerik_turleri(parcalar: dict[str, bytes], override: dict[str, str]) -> bytes:
    kok = ET.fromstring(parcalar["[Content_Types].xml"])
    uzantilar = {d.get("Extension") for d in kok.iter(f"{{{CT}}}Default")}
    son_default = max((i for i, c in enumerate(kok) if _yerel(str(c.tag)) == "Default"), default=-1)
    for uzanti, tur in VARSAYILANLAR.items():
        if uzanti not in uzantilar:
            son_default += 1
            kok.insert(son_default, ET.Element(f"{{{CT}}}Default", Extension=uzanti, ContentType=tur))
    for parca, tur in override.items():
        ET.SubElement(kok, f"{{{CT}}}Override", PartName="/" + parca, ContentType=tur)
    return _xml_baytlari(kok, CT)


def nesneleri_gom(xlsx: bytes, sayfa: str, nesneler: Sequence[GomulecekNesne]) -> bytes:
    """`sayfa` adlı sayfaya nesneleri simge olarak gömer; yeni xlsx baytlarını döner (aynı girdi → aynı baytlar)."""
    if not nesneler:
        return xlsx
    with zipfile.ZipFile(io.BytesIO(xlsx)) as zdosya:
        bilgiler = zdosya.infolist()
        parcalar = {b.filename: zdosya.read(b.filename) for b in bilgiler}
    sayfa_yolu = _sayfa_yolu(parcalar, sayfa)
    kok = ET.fromstring(parcalar[sayfa_yolu])
    for yasak in ("legacyDrawing", "oleObjects"):
        if kok.find(f"{{{MAIN}}}{yasak}") is not None:
            raise GommeHatasi(f"sayfada zaten <{yasak}> var ({sayfa!r}); üstüne gömme desteklenmiyor")
    if kok.get(f"{{{MC}}}Ignorable") is not None:
        raise GommeHatasi("sayfa kökünde mc:Ignorable var; yalnız openpyxl'in yazdığı sayfa desteklenir")
    rels_yolu = posixpath.join(posixpath.dirname(sayfa_yolu), "_rels", posixpath.basename(sayfa_yolu) + ".rels")
    rels = _rels_yukle(parcalar, rels_yolu)
    cizim_yolu, cizim, cizim_yeni = _cizim(parcalar, sayfa_yolu, kok, rels)
    vml_no = _sonraki_numara(parcalar, "xl/drawings/vmlDrawing{}.vml")
    vml_yolu = f"xl/drawings/vmlDrawing{vml_no}.vml"
    vml_rels = ET.Element(f"{{{PR}}}Relationships")
    ole_no, resim_no = _sonraki_numara(parcalar, "xl/embeddings/oleObject{}.bin"), _sonraki_numara(parcalar, "xl/media/image{}.png")
    yeni: dict[str, bytes] = {}
    override: dict[str, str] = {}
    ole_objeleri = ET.Element(f"{{{MAIN}}}oleObjects")
    vml_sekilleri = []
    for n, nesne in enumerate(nesneler, start=1):
        if nesne.tur not in ("pdf", "paket"):
            raise GommeHatasi(f"nesne türü pdf ya da paket olmalı: {nesne.tur!r}")
        shape_id = ILK_SHAPE_ID + n - 1
        bin_yolu, resim_yolu = f"xl/embeddings/oleObject{ole_no + n - 1}.bin", f"xl/media/image{resim_no + n - 1}.png"
        yeni[bin_yolu] = acrobat_nesnesi(nesne.icerik) if nesne.tur == "pdf" else paket_nesnesi(nesne.ad, nesne.icerik)
        yeni[resim_yolu] = simge_png(nesne.ad, nesne.tur)
        override[bin_yolu] = OLE_ICERIK_TURU
        sag_sutun, sag_ofset = nesne.bitis or (nesne.sutun, nesne.sutun_ofset + INC_EMU)
        yer = {"sutun": nesne.sutun, "satir": nesne.satir, "satir_son": nesne.satir + YUKSEKLIK_SATIR, "shapeId": shape_id,
               "sol_ofset": nesne.sutun_ofset, "sag_sutun": sag_sutun, "sag_ofset": sag_ofset}
        ole_objeleri.append(ET.fromstring(_OLE_OBJESI.format(
            progId=ACROBAT_PROGID if nesne.tur == "pdf" else PAKET_PROGID,
            rIdO=_iliski_ekle(rels, "oleObject", "../embeddings/" + posixpath.basename(bin_yolu)),
            rIdI=_iliski_ekle(rels, "image", "../media/" + posixpath.basename(resim_yolu)), **yer)))
        vml_sekilleri.append(_VML_SEKLI.format(
            rId=_iliski_ekle(vml_rels, "image", "../media/" + posixpath.basename(resim_yolu)), z=n,
            sol=f"{nesne.sutun * SUTUN_PT + nesne.sutun_ofset / PT_EMU:g}", ust=nesne.satir * SATIR_PT, yukseklik=YUKSEKLIK_SATIR * SATIR_PT + 2,
            sol_px=round(nesne.sutun_ofset / PX_EMU), sag_px=round(sag_ofset / PX_EMU), **yer))
        cizim.append(ET.fromstring(_CIZIM_SEKLI.format(n=n, **yer)))
    _sirali_ekle(kok, ET.Element(f"{{{MAIN}}}legacyDrawing", {f"{{{R}}}id": _iliski_ekle(rels, "vmlDrawing", "../drawings/" + posixpath.basename(vml_yolu))}))
    _sirali_ekle(kok, ole_objeleri)
    yeni[vml_yolu] = (_VML_BASI.format(idmap=ILK_SHAPE_ID >> 10) + "".join(vml_sekilleri) + "</xml>").encode("utf-8")
    yeni[posixpath.join("xl/drawings/_rels", posixpath.basename(vml_yolu) + ".rels")] = _xml_baytlari(vml_rels, PR)
    if cizim_yeni:
        override[cizim_yolu] = CIZIM_ICERIK_TURU
    degisen = {
        sayfa_yolu: _xml_baytlari(kok, MAIN, {"x14": X14}), rels_yolu: _xml_baytlari(rels, PR),
        cizim_yolu: _onekli_xml(cizim), "[Content_Types].xml": _icerik_turleri(parcalar, override),
    }
    cikti = io.BytesIO()
    with zipfile.ZipFile(cikti, "w", zipfile.ZIP_DEFLATED) as zyeni:
        eski = [(b.filename, b.date_time, b.compress_type) for b in bilgiler]
        tarih = bilgiler[0].date_time if bilgiler else _SABIT_TARIH
        for yol, veri in [*((ad, degisen.get(ad, parcalar[ad])) for ad, _, _ in eski),
                          *((y, v) for y, v in degisen.items() if y not in parcalar), *yeni.items()]:
            eski_bilgi = next(((t, s) for ad, t, s in eski if ad == yol), None)
            bilgi = zipfile.ZipInfo(yol, date_time=eski_bilgi[0] if eski_bilgi else tarih)
            bilgi.compress_type = eski_bilgi[1] if eski_bilgi else zipfile.ZIP_DEFLATED
            bilgi.create_system, bilgi.external_attr = 3, 0o644 << 16
            zyeni.writestr(bilgi, veri)
    return cikti.getvalue()
