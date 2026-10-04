"""
Görüntüden okunan PDF'te rakamın yeri (T-132) — okuyucunun OCR satırındaki tutarın sözcük kutusu.

Görüntü okuyucuları (Akbank, Ziraat, VakıfBank taraması, Denizbank çıktısı) satırları ocr.oku'dan alır: kaynak = (sayfadaki OCR satırı,
sayfa). Aynı çağrı burada da yapılır (içerik özetiyle önbellekli; günün okuması az önce yaptıysa yeniden OCR edilmez): sözcükler ve
kutuları okuyucunun gördüğünün aynısıdır. Kutu, sayfa görüntüsüne göre orandır — yönü düzeltilmiş görüntüye (T-117: ters taranmış
sayfa döndürülüp okunur); resim.py de aynı görüntüyü çizer, işaret yerinde kalır.
Eşleme: satırın 1–3 ardışık sözcüğü boşluksuz birleştirilir (OCR "1.456," ve "78"i ayırabilir — yalnız bir ayraçta bölünmüş parçalar,
okuyucunun ocr.sutun_sozcukleri kuralı gibi; rakam sözcüklerinde OCR'ın karıştırdığı harfler geri çevrilir: ocr.rakamlastir) ve
tutarı birebir tutan en kısa sözcük dizileri bulunur. Tek dizi → kutusu; birbirinden ayrı
birden çok dizi → satırın tamamı ("satir"); hiç yok → "bulunamadi". OCR'ın ilk okuyuşu yanlışsa (okuyucu hücreyi yeniden okuyup
düzeltmişse) rakam bulunamaz ve işaret konmaz — satır işaretlenmez: o satırda başka bir değer (dönem kapanışı) da olabilir.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from ..okuyucular import ocr
from . import sayi
from .yer import Yer, birlesik_kutu, okunamadi

_logger = logging.getLogger("parity.rakam_yeri")
_EN_COK_SOZCUK = 3


def _metni(sozcukler) -> str:  # type: ignore[no-untyped-def]
    """Sözcüklerin boşluksuz birleşimi; rakam taşıyan sözcükte OCR'ın harfe benzettiği rakamlar geri çevrilir."""
    return "".join(ocr.rakamlastir(w.metin) if any(h.isdigit() for h in w.metin) else w.metin for w in sozcukler)


def _bitisik(sol: str, sag: str) -> bool:
    """İki sözcük AYNI sayının parçaları olabilir mi: bölünme bir ayraçta ("1.456," + "78", "-5,000" + ",000.00") ya da işaret ayrı
    ("-" + "250,50"). Ayraçsız iki sayı ("1" + "234,56": yan yana iki sütun) birleştirilmez — birleşik yazım başka bir tutar uydururdu."""
    return sol.endswith((",", ".")) or sol in ("-", "+", "−") or sag.startswith((",", "."))


def eslesen_diziler(sozcukler, deger: Decimal) -> list[tuple[int, int]]:  # type: ignore[no-untyped-def]
    """Tutarı birebir tutan en kısa, birbirine değmeyen sözcük dizileri: [bas, son) indis aralıkları, soldan sağa. Birden çok sözcüklü
    dizide her komşu çift bitişik olmalı (_bitisik: sayı bir ayraçta bölünmüş)."""
    adaylar = [(i, i + n) for i in range(len(sozcukler)) for n in range(1, _EN_COK_SOZCUK + 1)
               if i + n <= len(sozcukler) and all(_bitisik(a.metin, b.metin) for a, b in zip(sozcukler[i:i + n], sozcukler[i + 1:i + n]))
               and sayi.esitler(sayi.tutarlar(_metni(sozcukler[i:i + n])), deger)]
    en_kisa = [a for a in adaylar if not any(b != a and a[0] <= b[0] and b[1] <= a[1] for b in adaylar)]
    ayrik: list[tuple[int, int]] = []
    for a in sorted(en_kisa):
        if not ayrik or a[0] >= ayrik[-1][1]:
            ayrik.append(a)
    return ayrik


def _kutu(sozcukler, gen: int, yuk: int) -> tuple[float, float, float, float]:  # type: ignore[no-untyped-def]
    return birlesik_kutu([(w.sol / gen, w.ust / yuk, w.sag / gen, (w.ust + w.yuk) / yuk) for w in sozcukler])


def bul(icerik: bytes, sayfa: int, satir_no: int, deger: Decimal) -> Yer:
    """Okuyucunun (`satir_no`, `sayfa`) OCR satırındaki `deger` tutarının yeri."""
    try:
        goruntuler, satirlar = ocr.oku(icerik)
    except Exception as hata:  # noqa: BLE001 — okuma anında okunan belge artık okunamıyorsa (araç yok, bozuk): ekran "okunamadi" der
        _logger.warning("rakamın yeri: görüntüden okunamadı (%s)", type(hata).__name__)
        return okunamadi()
    if not 1 <= sayfa <= len(goruntuler):
        return okunamadi()
    gen, yuk = goruntuler[sayfa - 1].size
    taban = Yer("sayfa", "yok", sayfa=sayfa, sayfa_sayisi=len(goruntuler), ocr=True, kaynak_satiri=satir_no)
    hedef = next((s for s in satirlar if s.sayfa == sayfa and s.no == satir_no), None)
    if hedef is None:
        return taban.isaretsiz("okunamadi")
    diziler = eslesen_diziler(list(hedef.sozcukler), deger)
    if not diziler:
        return taban.isaretsiz("bulunamadi")
    if len(diziler) > 1:  # aynı tutar satırda birden çok kez: satırın tamamı
        return Yer("sayfa", "satir", sayfa=sayfa, sayfa_sayisi=len(goruntuler), ocr=True, kutu=_kutu(hedef.sozcukler, gen, yuk),
                   kaynak_satiri=satir_no)
    bas, son = diziler[0]
    return Yer("sayfa", "kutu", sayfa=sayfa, sayfa_sayisi=len(goruntuler), ocr=True, kutu=_kutu(hedef.sozcukler[bas:son], gen, yuk),
               kaynak_satiri=satir_no)
