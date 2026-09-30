"""
PDF ekstre okuyucuları (T-34e, T-53) — PDF'lerin ortak kapısı. Önce metin katmanı: satırlara çevrilir (pdf_metin), bankaya özel
metin okuyucularından tanıyan okur. Hiçbiri tanımazsa görüntüden okuma (ocr.py; Tesseract): metin katmanı olmayan (Ziraat tarama)
ya da anlamsız olan (Akbank kodlu yazı tipi) belgeler OCR okuyucularına gider. Tanıma ve okuma aynı listeleri kullanır (tespit
"ekstre" diyorsa okuyucu vardır). Hiçbiri tanımazsa `okuyucu_yok`; OCR aracı yoksa bu da açıkça söylenir.
Her metin okuyucusu metni hangi kipte istediğini söyler (`duzen`): düz akış (Yapı Kredi, Vakıf, Garanti döviz) ya da yerleşime göre
(Citi — düz akışta satırları birbirine yapışıyor).
"""

from __future__ import annotations

from typing import Protocol

from . import ocr, pdf_metin
from .ekstre import Ekstre
from .tablo import OkumaHatasi


class PdfOkuyucu(Protocol):
    ad: str
    surum: int
    duzen: bool  # metin yerleşime göre mi (pdf_metin.satirlar(duzen=True)) düz akışla mı çıkarılsın

    def uygun_mu(self, satirlar: list[pdf_metin.Satir]) -> bool: ...

    def oku(self, satirlar: list[pdf_metin.Satir]) -> list[Ekstre]: ...


class OcrOkuyucu(Protocol):
    ad: str
    surum: int

    def uygun_mu(self, satirlar: list[ocr.OcrSatir]) -> bool: ...

    def oku(self, goruntuler: list, satirlar: list[ocr.OcrSatir]) -> list[Ekstre]: ...  # type: ignore[type-arg]


def okuyucular() -> tuple[PdfOkuyucu, ...]:
    from .citi import CITI  # döngüsel içe aktarma olmasın diye burada
    from .garanti_doviz import GARANTI_DOVIZ
    from .qnb import QNB
    from .vakifbank import VAKIFBANK
    from .yapikredi import YAPIKREDI

    return (YAPIKREDI, VAKIFBANK, CITI, GARANTI_DOVIZ, QNB)


def ocr_okuyucular() -> tuple[OcrOkuyucu, ...]:
    from .akbank import AKBANK  # döngüsel içe aktarma olmasın diye burada
    from .ziraat import ZIRAAT

    return (AKBANK, ZIRAAT)


def _metinler(icerik: bytes) -> dict[bool, list[pdf_metin.Satir]]:
    """Her kip bir kez çıkarılır."""
    return {kip: pdf_metin.satirlar(icerik, duzen=kip) for kip in sorted({o.duzen for o in okuyucular()})}


def taniyor_mu(icerik: bytes) -> bool:
    """Belge türü tespiti için: PDF'i bir metin ya da OCR okuyucusu tanıyor mu? (Açılamayan PDF: hayır.)"""
    try:
        metinler = _metinler(icerik)
    except OkumaHatasi:
        return False
    if any(o.uygun_mu(metinler[o.duzen]) for o in okuyucular()):
        return True
    if not ocr.kullanilabilir():
        return False
    try:
        _, satirlar = ocr.oku(icerik)
    except OkumaHatasi:
        return False
    return any(o.uygun_mu(satirlar) for o in ocr_okuyucular())


def oku(icerik: bytes) -> list[Ekstre]:
    metinler = _metinler(icerik)
    for okuyucu in okuyucular():
        satirlar = metinler[okuyucu.duzen]
        if okuyucu.uygun_mu(satirlar):
            ekstreler = okuyucu.oku(satirlar)
            if not ekstreler:
                raise OkumaHatasi("deger", f"{okuyucu.ad} belgede ekstre bulamadı")
            return ekstreler
    metin_var = any(metinler.values())
    if not ocr.kullanilabilir():
        raise OkumaHatasi("okuyucu_yok", "PDF düzeni metin katmanından tanınmadı" + ("" if metin_var else " (metin katmanı yok)")
                                         + "; görüntüden okuma aracı (Tesseract) kurulu değil")
    goruntuler, ocr_satirlari = ocr.oku(icerik)
    if not ocr_satirlari:
        raise OkumaHatasi("okuyucu_yok", "PDF'te metin katmanı yok ve görüntüde yazı bulunamadı (boş sayfa?)")
    for ocr_okuyucu in ocr_okuyucular():
        if ocr_okuyucu.uygun_mu(ocr_satirlari):
            ekstreler = ocr_okuyucu.oku(goruntuler, ocr_satirlari)
            if not ekstreler:
                raise OkumaHatasi("deger", f"{ocr_okuyucu.ad} belgede ekstre bulamadı")
            return ekstreler
    raise OkumaHatasi("okuyucu_yok", "PDF düzeni tanınmadı (metin katmanı ve görüntü; bilinen bir banka ekstresi değil)")
