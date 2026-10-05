"""
İşaretli sayfa görüntüsü (T-132) — rakamın bulunduğu PDF sayfası PNG olarak, yeri belirgin çerçeve ve yarı saydam dolguyla işaretli.

- Metinli PDF: sayfa PDFium ile çizilir (ÇİZİM_ÖLÇEĞİ: 144 dpi; döndürme ve kırpma çizimde uygulanır, kutunun oranı da aynı düzlemde —
  pdf_yeri.py). Görüntüden okunan PDF: OCR'ın gördüğü, yönü düzeltilmiş görüntü (ocr.oku; önbellekli) aynı çözünürlüğe küçültülür —
  kutu o görüntüye göre orandır (ocr_yeri.py). Ters taranmış sayfa böylece düz görünür ve işaret yerinde kalır.
- İşaret yalnız kutu varsa çizilir (yer.isaret "kutu" ya da "satir"); işaretsiz yerde sayfa olduğu gibi döner (ekran nedenini yazar).
  Çerçeve kutunun PAY kadar dışından geçer: rakamın üstünü örtmez. Renk tek ve doygun (ISARET_RENGI): belgede bu renkte yazı yok
  sayılır; testler işaret piksellerini bu renkten tanır (kutunun içinde var, dışında yok).
- Çizilemeyen sayfa (bozuk PDF, OCR aracı yok) SayfaCizilemedi verir; adres bunu açık hata koduna çevirir (sessiz değil).
"""

from __future__ import annotations

import io
import logging

from PIL import Image, ImageDraw

from ..okuyucular import ocr, pdfium_kilidi
from .yer import Yer

_logger = logging.getLogger("parity.rakam_yeri")
CIZIM_OLCEGI = 2.0  # PDF noktası başına piksel (144 dpi): A4 ≈ 1190 × 1684
ISARET_RENGI = (234, 88, 12)  # turuncu (çerçeve); dolgu aynı renk, yarı saydam
DOLGU_SAYDAMLIGI = 72  # 0–255
CERCEVE = 3  # piksel
PAY = 5  # piksel: çerçeve kutunun bu kadar dışından


class SayfaCizilemedi(RuntimeError):
    """Sayfa görüntüye çevrilemedi (ayrıntı günlükte)."""


def _sayfa(icerik: bytes, yer: Yer) -> Image.Image:
    assert yer.sayfa is not None
    try:
        if yer.ocr:
            goruntu = ocr.oku(icerik)[0][yer.sayfa - 1]
            oran = CIZIM_OLCEGI * 72 / ocr.DPI
            return goruntu.resize((max(1, round(goruntu.width * oran)), max(1, round(goruntu.height * oran)))).convert("RGB")
        # T-166: PDFium tek kilit ve tek kapı (pdfium_kilidi.py); görüntüden okunan sayfa (yukarısı) kilidini ocr içinde alır.
        # Sayfa belgede yoksa liste boş: IndexError (eskiden de belge[sayfa - 1] IndexError'dı) → SayfaCizilemedi.
        return pdfium_kilidi.sayfa_resimleri(icerik, CIZIM_OLCEGI, "RGB", yer.sayfa)[0]
    except Exception as hata:  # noqa: BLE001 — bozuk PDF ya da OCR aracı yok: açık hata (adres koda çevirir)
        _logger.warning("rakamın yeri: sayfa %s çizilemedi (%s)", yer.sayfa, type(hata).__name__)
        raise SayfaCizilemedi(type(hata).__name__) from None


def isaret_kutusu(yer: Yer, genislik: int, yukseklik: int) -> tuple[int, int, int, int] | None:
    """İşaretin piksel kutusu (çerçevenin dış kenarı dahil), görüntü sınırında kırpılmış; kutu yoksa None."""
    if yer.kutu is None:
        return None
    x0, y0, x1, y1 = yer.kutu
    return (max(0, round(x0 * genislik) - PAY - CERCEVE), max(0, round(y0 * yukseklik) - PAY - CERCEVE),
            min(genislik - 1, round(x1 * genislik) + PAY + CERCEVE), min(yukseklik - 1, round(y1 * yukseklik) + PAY + CERCEVE))


def ciz(icerik: bytes, yer: Yer) -> bytes:
    """Sayfanın PNG'si; kutu varsa işaretli. PDFium çağrıları tek kilitle (okuyucular/pdfium_kilidi.py, T-166) — kilit yalnız
    çizimi kapsar: görüntüden okuma (Tesseract) ve işaretleme dışarıda, başka isteklerin çizimini bekletmez."""
    resim = _sayfa(icerik, yer)
    kutu = isaret_kutusu(yer, resim.width, resim.height)
    if kutu is not None:
        x0, y0, x1, y1 = kutu
        katman = Image.new("RGBA", resim.size, (0, 0, 0, 0))
        ciz_ = ImageDraw.Draw(katman)
        ciz_.rectangle((x0, y0, x1, y1), fill=(*ISARET_RENGI, DOLGU_SAYDAMLIGI))
        ciz_.rectangle((x0, y0, x1, y1), outline=(*ISARET_RENGI, 255), width=CERCEVE)
        resim = Image.alpha_composite(resim.convert("RGBA"), katman).convert("RGB")
    tampon = io.BytesIO()
    resim.save(tampon, format="PNG", optimize=False)
    return tampon.getvalue()
