"""
PDF ekstre okuyucuları (T-34e, T-53) — PDF'lerin ortak kapısı. Önce metin katmanı: satırlara çevrilir (pdf_metin), bankaya özel
metin okuyucularından tanıyan okur. Hiçbiri tanımazsa görüntüden okuma (ocr.py; Tesseract): metin katmanı olmayan (Ziraat tarama)
ya da anlamsız olan (Akbank kodlu yazı tipi) belgeler OCR okuyucularına gider. Tanıma ve okuma aynı listeleri kullanır (tespit
"ekstre" diyorsa okuyucu vardır). Hiçbiri tanımazsa `okuyucu_yok`; OCR aracı yoksa bu da açıkça söylenir.
Her metin okuyucusu metni hangi kipte istediğini söyler (`duzen`): düz akış (Yapı Kredi, Vakıf, Garanti döviz) ya da yerleşime göre
(Citi — düz akışta satırları birbirine yapışıyor).
Çok hesaplı okuyucu (Akbank, VakıfBank taraması) hesap başına kısmi sonuç döndürebilir (ekstre.OkumaSonucu, T-122): bu dosya yalnız
dönüşü tek biçime getirir (ekstre.sonuclastir); okuyucu listeleri ve tanıma değişmez.
"Yalnız metinsiz" görüntü okuyucusu (`yalniz_metinsiz = True`; Denizbank, T-130) metin katmanı OLAN belgeye bakmaz: aynı düzenin metinli
çıktısının kararını metin okuyucusu verir. 🔴 T-130: metin okuyucusunun bilerek tanımadığı Denizbank belgesi (bakiye cümlesi yok, T-115)
görüntüden yeniden okunup başka kurala (T-118 yer tutucusu) bağlanıyordu.
"""

from __future__ import annotations

from typing import Protocol

from . import ocr, pdf_metin
from .ekstre import Ekstre, OkumaSonucu, sonuclastir, yalniz_ekstreler
from .tablo import OkumaHatasi


class PdfOkuyucu(Protocol):
    ad: str
    surum: int
    duzen: bool  # metin yerleşime göre mi (pdf_metin.satirlar(duzen=True)) düz akışla mı çıkarılsın

    def uygun_mu(self, satirlar: list[pdf_metin.Satir]) -> bool: ...

    def oku(self, satirlar: list[pdf_metin.Satir]) -> list[Ekstre] | OkumaSonucu: ...


class OcrOkuyucu(Protocol):
    ad: str
    surum: int

    def uygun_mu(self, satirlar: list[ocr.OcrSatir]) -> bool: ...

    def oku(self, goruntuler: list, satirlar: list[ocr.OcrSatir]) -> list[Ekstre] | OkumaSonucu: ...  # type: ignore[type-arg]


def okuyucular() -> tuple[PdfOkuyucu, ...]:
    from .akbank_hareketler import AKBANK_HAREKETLER  # döngüsel içe aktarma olmasın diye burada
    from .citi import CITI
    from .citi_londra import CITI_LONDRA
    from .denizbank import DENIZBANK
    from .garanti_doviz import GARANTI_DOVIZ
    from .isbankasi_pdf import ISBANKASI_PDF
    from .qnb import QNB
    from .vakifbank import VAKIFBANK
    from .yapikredi import YAPIKREDI
    from .yapikredi_hareket_detay import YAPIKREDI_HAREKET_DETAY
    from .ziraat_pdf import ZIRAAT_PDF

    # Akbank "HESAP HAREKETLERİ" dökümü (T-121) METİNLİ bir PDF'tir ("HESAP HAREKETLERİ" + "B/A" başlığı); Akbank'ın günlük özeti kodlu yazı
    # tipiyle metin vermez ve OCR listesindeki AKBANK'a gider — ikisi aynı bankanın ayrı belgeleridir, listeleri de ayrıdır
    # Ziraat "Müşteri Hesap Ekstresi" (T-152) metinli PDF'tir; Ziraat'ın görüntü belgesi OCR listesindeki ZIRAAT'a gider
    return (YAPIKREDI, VAKIFBANK, CITI, GARANTI_DOVIZ, QNB, DENIZBANK, CITI_LONDRA, ISBANKASI_PDF, YAPIKREDI_HAREKET_DETAY, AKBANK_HAREKETLER,
            ZIRAAT_PDF)


def ocr_okuyucular() -> tuple[OcrOkuyucu, ...]:
    from .akbank import AKBANK  # döngüsel içe aktarma olmasın diye burada
    from .denizbank_ocr import DENIZBANK_OCR
    from .vakifbank_ocr import VAKIFBANK_OCR
    from .ziraat import ZIRAAT

    # VakıfBank taraması (T-117): 180° ters gelir, yönünü ocr.py düzeltir. Denizbank (T-130): Inter-Vision ekranının "Microsoft Print to
    # PDF" çıktısı — metinli çıktısını DENIZBANK (yukarıdaki liste) okur, metin katmanı olmayanı burası
    return (AKBANK, ZIRAAT, VAKIFBANK_OCR, DENIZBANK_OCR)


def _ocr_adaylari(metin_var: bool) -> tuple[OcrOkuyucu, ...]:
    """Bu belgeye bakabilecek görüntü okuyucuları: metin katmanı varsa "yalnız metinsiz" okuyucular dışarıda (bkz. dosya başı)."""
    return tuple(o for o in ocr_okuyucular() if not (metin_var and getattr(o, "yalniz_metinsiz", False)))


def _metinler(icerik: bytes) -> dict[bool, list[pdf_metin.Satir]]:
    """Her kip bir kez çıkarılır."""
    return {kip: pdf_metin.satirlar(icerik, duzen=kip) for kip in sorted({o.duzen for o in okuyucular()})}


def taniyor_mu(icerik: bytes) -> bool:
    """Belge türü tespiti için: PDF'i bir metin ya da OCR okuyucusu tanıyor mu? (Açılamayan PDF: hayır.) Görüntüden yalnız belgenin
    başı okunur (ocr.tanima_satirlari, T-58): tanıma kuralları ondan fazlasına bakmaz; tanınan belgenin asıl okuması bütün sayfaları okur."""
    try:
        metinler = _metinler(icerik)
    except OkumaHatasi:
        return False
    if any(o.uygun_mu(metinler[o.duzen]) for o in okuyucular()):
        return True
    if not ocr.kullanilabilir():
        return False
    try:
        satirlar = ocr.tanima_satirlari(icerik)
    except OkumaHatasi:
        return False
    return any(o.uygun_mu(satirlar) for o in _ocr_adaylari(any(metinler.values())))


def okuma_sonucu(icerik: bytes) -> OkumaSonucu:
    """PDF'in ekstreleri ve (çok hesaplı belgede) okunamayan hesapları (T-122). Tanıyan ilk okuyucu okur; hiç ekstre okunamadıysa
    OkumaHatasi (ekstre.sonuclastir)."""
    metinler = _metinler(icerik)
    for okuyucu in okuyucular():
        satirlar = metinler[okuyucu.duzen]
        if okuyucu.uygun_mu(satirlar):
            return sonuclastir(okuyucu.ad, okuyucu.oku(satirlar))
    metin_var = any(metinler.values())
    if not ocr.kullanilabilir():
        raise OkumaHatasi("okuyucu_yok", "PDF düzeni metin katmanından tanınmadı" + ("" if metin_var else " (metin katmanı yok)")
                                         + "; görüntüden okuma aracı (Tesseract) kurulu değil")
    goruntuler, ocr_satirlari = ocr.oku(icerik)
    if not ocr_satirlari:
        raise OkumaHatasi("okuyucu_yok", "PDF'te metin katmanı yok ve görüntüde yazı bulunamadı (boş sayfa?)")
    for ocr_okuyucu in _ocr_adaylari(metin_var):
        if ocr_okuyucu.uygun_mu(ocr_satirlari):
            return sonuclastir(ocr_okuyucu.ad, ocr_okuyucu.oku(goruntuler, ocr_satirlari))
    raise OkumaHatasi("okuyucu_yok", "PDF düzeni tanınmadı (metin katmanı ve görüntü; bilinen bir banka ekstresi değil)")


def oku(icerik: bytes) -> list[Ekstre]:
    """PDF'in ekstreleri, katı biçimde: bir hesabı bile okunamayan belge OKUNAMADI (ekstre.yalniz_ekstreler). Günün okuması
    `okuma_sonucu`yu kullanır."""
    return yalniz_ekstreler(okuma_sonucu(icerik))
