"""
İade belgesinin tanınması ve okunması (T-219) — yüklemede "bu dosya ne?" ve listede "geçerli belgeleri oku".

- Tür dosya ADINA değil İÇERİĞE bakılarak bulunur (dosya_turu.bicim_bul — mutabakatla aynı biçim tespiti): Excel → SAP dökümü,
  XML → asıl fatura. PDF okunmaz (PDF'ten fatura okumak tahmindir; portaldan XML'i indirilir). Başka her şey tanınmaz.
- Tanınan ama OKUNAMAYAN dosya listeye girmez: yükleme açık hatayla reddedilir (neden cümlesiyle). Böylece geçerli listedeki her
  belge yüklendiği gün okunabilmiş belgedir.
- Yine de listeyi kurarken okuma yeniden yapılır (sonuç saklanmaz) ve okunamayan belge listeyi DÜŞÜRMEZ: "okunamayan belge" olarak
  ayrı gösterilir (okuyucu sonradan sıkılaşırsa eski belge 500 üretmesin).
- Beklenmeyen hata (bozuk Excel sayfası gibi) da okunamadı sayılır ve günlüğe yazılır (sessiz değil; dosya adı ve içerik yazılmaz).
"""

from __future__ import annotations

import io
import logging
import zipfile

from ..dosya_turu import bicim_bul
from ..okuyucular.tablo import OkumaHatasi
from . import fatura_xml, sap_dokumu
from .karsilastirma import OkunanFatura
from .saklama import Belge

_gunluk = logging.getLogger("parity.iade")
_BOM = b"\xef\xbb\xbf"
_XML_BOMLARI = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff", b"\xff\xfe", b"\xfe\xff")


class BelgeHatasi(ValueError):
    """Yüklenen dosya iade belgesi olarak alınamadı. kod: iade_pdf_okunmaz · iade_belge_taninmadi · iade_sap_okunamadi ·
    iade_fatura_okunamadi; mesaj nedenin cümlesi (kişiye gösterilir)."""

    def __init__(self, kod: str, mesaj: str) -> None:
        super().__init__(mesaj)
        self.kod = kod


def _xml_mi(icerik: bytes) -> bool:
    bas = icerik[:1000]
    for bom in _XML_BOMLARI:
        if bas.startswith(bom):
            try:
                kodlama = "utf-32" if bom in (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff") else "utf-16"
                metin = bas[len(bom):].decode(kodlama)
                return metin.lstrip().startswith("<")
            except UnicodeDecodeError:
                return False
    return bas.removeprefix(_BOM).lstrip().startswith(b"<")


def icerigi_normalize(icerik: bytes) -> bytes:
    """Tek bir XML taşıyan ZIP'i içindeki XML olarak işler; diğer dosyalara dokunmaz."""
    if not icerik.startswith(b"PK"):
        return icerik
    try:
        with zipfile.ZipFile(io.BytesIO(icerik)) as arsiv:
            adaylar = [
                arsiv.read(ad)
                for ad in arsiv.namelist()
                if not arsiv.getinfo(ad).is_dir() and ad.lower().endswith(".xml")
            ]
    except (zipfile.BadZipFile, OSError):
        return icerik
    xmller = [aday for aday in adaylar if _xml_mi(aday)]
    return xmller[0] if len(xmller) == 1 else icerik


def sap_oku(icerik: bytes) -> sap_dokumu.SapDokumu:
    """SAP dökümünü okur; okunamazsa OkumaHatasi (beklenmeyen hata da buna çevrilir ve günlüğe yazılır)."""
    try:
        return sap_dokumu.oku(icerik, bicim_bul(icerik))
    except OkumaHatasi:
        raise
    except Exception as hata:  # noqa: BLE001 — bozuk Excel sayfası tablo katmanından başka türde hata çıkarabilir (dosya_turu.py notu)
        _gunluk.warning("SAP dökümü okunurken beklenmeyen hata: %s", type(hata).__name__)
        raise OkumaHatasi("dosya", "Excel dosyası okunamadı (bozuk ya da yarım inmiş olabilir)") from None


def fatura_oku(icerik: bytes) -> fatura_xml.AsilFatura:
    """E-fatura XML'ini okur; okunamazsa FaturaHatasi (beklenmeyen hata da buna çevrilir ve günlüğe yazılır)."""
    try:
        return fatura_xml.oku(icerik)
    except fatura_xml.FaturaHatasi:
        raise
    except Exception as hata:  # noqa: BLE001 — dışarıdan gelen XML: okuyucunun öngörmediği yapı 500 üretmesin
        _gunluk.warning("e-fatura XML'i okunurken beklenmeyen hata: %s", type(hata).__name__)
        raise fatura_xml.FaturaHatasi("xml", "XML okunamadı (beklenmeyen yapı)") from None


def tur_bul(icerik: bytes) -> str:
    """Yüklenen dosyanın türü: "sap_dokumu" ya da "fatura". Tanınmayan ya da okunamayan dosyada BelgeHatasi."""
    bicim = bicim_bul(icerik)
    if bicim == "pdf":
        raise BelgeHatasi("iade_pdf_okunmaz", "PDF okunmaz; faturanın XML'i portaldan indirilip yüklenmeli")
    if bicim in sap_dokumu.BICIMLER:
        try:
            sap_oku(icerik)
        except OkumaHatasi as hata:
            raise BelgeHatasi("iade_sap_okunamadi", str(hata)) from None
        return "sap_dokumu"
    if _xml_mi(icerik):
        try:
            fatura_oku(icerik)
        except fatura_xml.FaturaHatasi as hata:
            raise BelgeHatasi("iade_fatura_okunamadi", str(hata)) from None
        return "fatura"
    raise BelgeHatasi("iade_belge_taninmadi", "Dosya tanınmadı; SAP dökümü (Excel) ya da e-fatura XML'i yüklenmeli")


def belgeleri_oku(belgeler: list[tuple[Belge, bytes]]) -> tuple[Belge | None, sap_dokumu.SapDokumu | None, str, list[OkunanFatura]]:
    """Geçerli belgeleri okur: (SAP dökümünün belgesi, okunan döküm, döküm okunamadıysa hata kodu, faturalar). Okunamayan belge
    listeyi düşürmez: döküm için hata kodu döner, fatura `hata_kodu` taşır."""
    dokum_belgesi: Belge | None = None
    dokum: sap_dokumu.SapDokumu | None = None
    dokum_hatasi = ""
    faturalar: list[OkunanFatura] = []
    for belge, icerik in belgeler:
        if belge.tur == "sap_dokumu":
            dokum_belgesi = belge  # geçerli döküm tektir (saklama.ekle); birden çok olursa sonuncusu
            try:
                dokum, dokum_hatasi = sap_oku(icerik), ""
            except OkumaHatasi as hata:
                dokum, dokum_hatasi = None, hata.kod
        else:
            try:
                faturalar.append(OkunanFatura(belge.id, belge.ad, fatura=fatura_oku(icerik)))
            except fatura_xml.FaturaHatasi as hata:
                faturalar.append(OkunanFatura(belge.id, belge.ad, hata_kodu=hata.kod))
    return dokum_belgesi, dokum, dokum_hatasi, faturalar
