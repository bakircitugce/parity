"""
Metinli PDF'te rakamın yeri (T-132) — okuyucunun satırındaki tutarın sayfadaki kutusu.

Okuyucular metni pypdf ile satır satır okur (pdf_metin.satirlar; kipi okuyucu söyler: düz akış ya da yerleşim); kaynak = (sayfadaki
satır numarası, sayfa). pypdf yazının kutusunu vermez; kutu PDFium'un karakter kutularından gelir (pypdfium2 — sayfayı görüntüye
çeviren aynı kitaplık, yeni bağımlılık yok). İki çıkarıcının satırları aynı olmak zorunda değildir; bu yüzden eşleme sıkı:
1. Okuyucunun satırında tutarı birebir tutan yazımlar (sayi.py). Hiç yoksa → "bulunamadi" (rakam bu satırda bu haliyle yazmıyor).
2. Tek yazım: aynı yazım PDFium'un sayfa metninde aranır (rakamın ortasından başlamayan, rakamla bitmeyen yerler). Aday, PDFium
   satırı okuyucunun satırıyla boşluksuz aynıysa güçlüdür; tek güçlü aday → kutu. Güçlü yoksa PDFium satırının okuyucununkini içine
   aldığı ya da onun harf de taşıyan bir parçası olduğu yerler (tek başına duran bir rakam satırı kanıt sayılmaz); o da yoksa okuyucunun
   satırındaki ÖTEKİ tutarları (hareket satırında tutar, bakiye) en çok taşıyan tek PDFium satırı — 🔴 gerçek QNB dökümleri (03.10
   yoklaması): PDFium satırı açıklamanın bir parçasıyla tutar ve bakiyeyi ayrı satıra alıyor, kapanış özet satırında da yazıyor; o da
   yoksa yazım iki çıkarıcıda da sayfada TEK kez (sayının parçası olarak değil) geçiyorsa o yerdir. Birden çok aday kalırsa → "belirsiz".
3. Aynı tutar satırda birden çok kez: yalnız satırla birebir aynı tek PDFium satırı varsa satırın tamamı ("satir"); yoksa "belirsiz".
Kutu, karakterlerin gevşek kutularının (yazı tipinin üst-alt payı) birleşimidir; köşeler PDFium'un kendi dönüşümüyle (FPDF_PageToDevice)
görüntü düzlemine çevrilir: sayfa döndürme (/Rotate) ve kırpma kutusu (CropBox) çizimdeki gibi hesaba katılır. Oran sol üst köşeden.
"""

from __future__ import annotations

import ctypes
import logging
from decimal import Decimal

from ..okuyucular import pdf_metin, pdfium_kilidi
from . import sayi
from .yer import Yer, birlesik_kutu, okunamadi

_logger = logging.getLogger("parity.rakam_yeri")
_HASSASLIK = 100  # sanal görüntü: sayfa noktası başına 100 piksel (oran 0,0001'den ince)


def _pdfium():  # type: ignore[no-untyped-def]
    import pypdfium2 as pdfium  # noqa: PLC0415 — ağır bağımlılık yalnız gerektiğinde (ocr.py gibi)
    import pypdfium2.raw as pdfium_c  # noqa: PLC0415

    return pdfium, pdfium_c


def sayfa_sayisi(icerik: bytes) -> int | None:
    """PDF'in sayfa sayısı; açılamazsa None. PDFium tek kilitle (okuyucular/pdfium_kilidi.py, T-166)."""
    with pdfium_kilidi.KILIT:
        return _sayfa_sayisi(icerik)


def _sayfa_sayisi(icerik: bytes) -> int | None:
    pdfium, _ = _pdfium()
    try:
        belge = pdfium.PdfDocument(icerik)
    except Exception as hata:  # noqa: BLE001 — bozuk PDF: sayfa bilinmez (çağıran "okunamadi" der)
        _logger.warning("rakamın yeri: PDF açılamadı (%s)", type(hata).__name__)
        return None
    try:
        return len(belge)
    finally:
        belge.close()


def _satirlari(harfler: str) -> list[tuple[int, int]]:
    """PDFium'un sayfa metnindeki satırlar: [bas, son) harf aralıkları (satır sonu harfleri hariç)."""
    satirlar, bas = [], 0
    for i, harf in enumerate(harfler + "\n"):
        if harf in "\r\n":
            if i > bas:
                satirlar.append((bas, i))
            bas = i + 1
    return satirlar


def _yerleri(harfler: str, yazi: str) -> list[int]:
    """Yazımın sayfa metnindeki başlangıçları; başka bir sayının parçası olan yerler hariç."""
    yerler, i = [], harfler.find(yazi)
    while i >= 0:
        once = harfler[i - 1] if i > 0 else " "
        sonra = harfler[i + len(yazi)] if i + len(yazi) < len(harfler) else " "
        if not (once.isdigit() or once in ".,") and not sonra.isdigit():
            yerler.append(i)
        i = harfler.find(yazi, i + 1)
    return yerler


class _Sayfa:
    """Bir PDF sayfasının PDFium metni: harfler (indisle birebir), satırları ve karakter kutusunun görüntü oranı."""

    def __init__(self, sayfa, metin_sayfasi, pdfium_c) -> None:  # type: ignore[no-untyped-def]
        self.sayfa, self.metin, self.c = sayfa, metin_sayfasi, pdfium_c
        adet = metin_sayfasi.count_chars()
        # Harf harf (FPDFText_GetUnicode): metnin indisi karakter indisiyle birebir kalsın — kutu indisten alınır
        self.harfler = "".join(chr(pdfium_c.FPDFText_GetUnicode(metin_sayfasi.raw, i)) for i in range(adet))
        self.satirlar = _satirlari(self.harfler)
        gen, yuk = sayfa.get_size()  # görüntüdeki (döndürülmüş) ölçü
        self.gen, self.yuk = max(1, round(gen * _HASSASLIK)), max(1, round(yuk * _HASSASLIK))

    def satiri(self, i: int) -> str:
        return next((self.harfler[b:s] for b, s in self.satirlar if b <= i < s), "")

    def _nokta(self, x: float, y: float) -> tuple[float, float]:
        dx, dy = ctypes.c_int(), ctypes.c_int()
        self.c.FPDF_PageToDevice(self.sayfa.raw, 0, 0, self.gen, self.yuk, 0, ctypes.c_double(x), ctypes.c_double(y),
                                 ctypes.byref(dx), ctypes.byref(dy))
        return dx.value / self.gen, dy.value / self.yuk

    def kutu(self, bas: int, son: int) -> tuple[float, float, float, float]:
        """[bas, son) harflerinin (boşluklar hariç) görüntüdeki birleşik kutusu, oran olarak."""
        kutular = []
        for i in range(bas, son):
            if self.harfler[i].isspace():
                continue
            sol, alt, sag, ust = self.metin.get_charbox(i, loose=True)
            koseler = [self._nokta(x, y) for x, y in ((sol, alt), (sag, alt), (sol, ust), (sag, ust))]
            kutular.append((min(k[0] for k in koseler), min(k[1] for k in koseler), max(k[0] for k in koseler), max(k[1] for k in koseler)))
        x0, y0, x1, y1 = birlesik_kutu(kutular)
        return (max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1))


def _ortak_tutar(satir: str, digerleri: set[str]) -> int:
    """PDFium satırında okuyucunun satırındaki ÖTEKİ tutar yazımlarından kaçı (sayının parçası olarak değil, kendisi olarak) geçiyor."""
    return sum(1 for d in digerleri if _yerleri(satir, d))


def _tek_yazim(pdf_sayfasi: _Sayfa, satir_metni: str, sayfa_metinleri: list[str], yazi: str) -> tuple[int, int] | str:
    """Tek yazımın PDFium'daki yeri (bas, son) ya da neden (bulunamadi · belirsiz) — dosya başındaki adım 2."""
    yerler = _yerleri(pdf_sayfasi.harfler, yazi)
    if not yerler:
        return "bulunamadi"  # PDFium metninde bu yazım yok (iki çıkarıcı rakamı farklı yazıyor): yer tahmin edilmez
    hedef = sayi.bosluksuz(satir_metni)
    adaylar = [i for i in yerler if sayi.bosluksuz(pdf_sayfasi.satiri(i)) == hedef]
    if not adaylar:  # PDFium satırı okuyucununkini içine alıyor ya da onun harfli bir parçası (yalnız rakamdan oluşan parça kanıt sayılmaz)
        adaylar = [i for i in yerler if (p := sayi.bosluksuz(pdf_sayfasi.satiri(i))) and (hedef in p or (p in hedef and any(h.isalpha() for h in p)))]
    if not adaylar:  # okuyucunun satırındaki öteki tutarları en çok taşıyan TEK PDFium satırı (eşitlikte karar verilmez)
        digerleri = {p.yazi for p in sayi.tutarlar(satir_metni) if p.yazi != yazi}
        puanlar = {i: _ortak_tutar(pdf_sayfasi.satiri(i), digerleri) for i in yerler}
        en_cok = max(puanlar.values())
        adaylar = [i for i, puan in puanlar.items() if puan == en_cok] if en_cok > 0 else []
    if not adaylar and len(yerler) == 1 and sum(len(_yerleri(m, yazi)) for m in sayfa_metinleri) == 1:
        adaylar = yerler  # iki çıkarıcı da sayfada bu yazımı tek kez görüyor: okuyucunun okuduğu yer odur
    if len(adaylar) != 1:
        return "belirsiz"
    return adaylar[0], adaylar[0] + len(yazi)


def bul(icerik: bytes, sayfa: int, satir_no: int, duzen: bool, deger: Decimal) -> Yer:
    """Okuyucunun (`satir_no`, `sayfa`) satırındaki `deger` tutarının yeri. `duzen`: okuyucunun metin kipi (pdf_metin.satirlar).
    PDFium tek kilitle (okuyucular/pdfium_kilidi.py, T-166): belgenin açılışından kapanışına kadar. Okuyucunun metni (pypdf, saf
    Python; büyük belgede saniyeler) kilitten ÖNCE çıkarılır: o sırada süreçteki sayfa çizimleri (Oku, Toplama) beklemesin."""
    try:
        satirlar = [s for s in pdf_metin.satirlar(icerik, duzen=duzen) if s.sayfa == sayfa]
    except Exception as hata:  # noqa: BLE001 — okuma anında okunan belge artık okunmuyorsa yer gösterilemez: ekran "okunamadi" der
        _logger.warning("rakamın yeri: PDF açılamadı (%s)", type(hata).__name__)
        return okunamadi()
    with pdfium_kilidi.KILIT:
        return _bul(icerik, sayfa, satir_no, satirlar, deger)


def _bul(icerik: bytes, sayfa: int, satir_no: int, satirlar: list[pdf_metin.Satir], deger: Decimal) -> Yer:
    pdfium, pdfium_c = _pdfium()
    try:
        belge = pdfium.PdfDocument(icerik)
    except Exception as hata:  # noqa: BLE001 — okuma anında açılan belge artık açılmıyorsa yer gösterilemez: ekran "okunamadi" der
        _logger.warning("rakamın yeri: PDF açılamadı (%s)", type(hata).__name__)
        return okunamadi()
    try:
        if not 1 <= sayfa <= len(belge):
            return okunamadi()
        taban = Yer("sayfa", "yok", sayfa=sayfa, sayfa_sayisi=len(belge), kaynak_satiri=satir_no)
        hedef = next((s for s in satirlar if s.no == satir_no), None)
        if hedef is None:
            return taban.isaretsiz("okunamadi")
        esitler = sayi.esitler(sayi.tutarlar(hedef.metin), deger)
        if not esitler:
            return taban.isaretsiz("bulunamadi")
        pdf_sayfa = belge[sayfa - 1]
        pdf_sayfasi = _Sayfa(pdf_sayfa, pdf_sayfa.get_textpage(), pdfium_c)
        if len(esitler) > 1:  # aynı tutar satırda birden çok kez: yalnız satırın kendisi, o da birebir aynı tek satırsa
            ayni = [(b, s) for b, s in pdf_sayfasi.satirlar if sayi.bosluksuz(pdf_sayfasi.harfler[b:s]) == sayi.bosluksuz(hedef.metin)]
            if len(ayni) != 1:
                return taban.isaretsiz("belirsiz")
            return Yer("sayfa", "satir", sayfa=sayfa, sayfa_sayisi=len(belge), kutu=pdf_sayfasi.kutu(*ayni[0]), kaynak_satiri=satir_no)
        yer = _tek_yazim(pdf_sayfasi, hedef.metin, [s.metin for s in satirlar], esitler[0].yazi)
        if isinstance(yer, str):
            return taban.isaretsiz(yer)
        return Yer("sayfa", "kutu", sayfa=sayfa, sayfa_sayisi=len(belge), kutu=pdf_sayfasi.kutu(*yer), kaynak_satiri=satir_no)
    finally:
        belge.close()  # sayfa ve metin sayfası belgeyle birlikte kapanır
