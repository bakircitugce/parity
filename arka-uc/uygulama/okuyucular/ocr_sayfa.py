"""
Görüntüden okumanın sayfa düzeni ve süreç içi sayfa önbelleği (T-58) — ocr.py'nin yardımcısı. PDF sayfa SAYFA çizilir ve okunur;
okunan sayfa süreç içinde paylaşılır: tür tespiti (pdf.taniyor_mu) belgenin yalnız BAŞINI okur, asıl okuma (pdf.okuma_sonucu) o
sayfaları yeniden okumaz, kalanları okur. Okuyucular aynı satırları ve görüntüleri alır (sayfa okuyucu başına ayrıca okunmaz).

- Tespit için baş (`satir_esigi`): sayfalar sırayla okunur; toplam TANIMA_SATIRI OCR satırına ulaşınca ya da sayfalar bitince durulur.
  Görüntü okuyucularının tanıma kuralları (uygun_mu) belgenin yalnız ilk TANIMA_SATIRI satırına (Akbank, Ziraat) ya da ilk dolu
  sayfasına (VakıfBank, Denizbank) bakar; baştan bu kadarı okununca karar bütün belge okunmuş gibi AYNIDIR (sayfalar birbirinden
  bağımsız okunur; testler/test_ocr_sayfa.py ölçer). Bu kurala uymayan bir tanıma kuralı yazılırsa o test kırmızı olur.
  🔴 Gerçek Eylül verisi (04.10, ana oturumun ölçümü): metinsiz ~10 MB'lık bir PDF yalnız tespitte 115 sn sürdü ve "bilinmiyor" çıktı —
  bütün sayfaları görüntüden okunuyordu; kutuda yükleme kapının 120 sn sınırını aşıp 504 verdi.
- Önbellek: (içerik özeti, sayfa no) → (yönü düzeltilmiş görüntü, satırlar), en çok _EN_COK_SAYFA sayfa (300 dpi gri sayfa ~9 MB;
  eskiden 64 belgenin bütün sayfaları tutuluyordu). Okunurken araç hata verdiyse (ocr_araci sayacı arttıysa — ör. yön tespiti yutuldu)
  sayfa önbelleğe girmez: bir sonraki okuma aracı yeniden dener, eksik sonuç kalıcı okuma önbelleğine de sızmaz.
- Sayfa çizimi, satır okuma ve yön tespiti ocr.py'den parametre olarak gelir (ocr_yon.py'deki gibi: döngüsel içe aktarma yok).
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import TYPE_CHECKING

from . import ocr_araci, ocr_yon

if TYPE_CHECKING:
    from .ocr import OcrSatir

TANIMA_SATIRI = 40  # görüntü okuyucularının tanıma kuralının baktığı en çok satır (akbank.py, ziraat.py bu sabiti kullanır)
_EN_COK_SAYFA = 24
_kilit = threading.Lock()
# (özet, sayfa no) → (görüntü, satırlar); None: o numarada sayfa yok (belgenin sonu)
_onbellek: OrderedDict[tuple[str, int], tuple[object, tuple[OcrSatir, ...]] | None] = OrderedDict()


def bosalt() -> None:
    """Süreç içi sayfa önbelleğini boşaltır (testler taze okuma ölçerken)."""
    with _kilit:
        _onbellek.clear()


def _sayfa(ozet: str, icerik: bytes, no: int, ciz: Callable[[bytes, int], list], oku: Callable[[object, int], list[OcrSatir]],
           osd: Callable[[object], str]) -> tuple[object, tuple[OcrSatir, ...]] | None:
    anahtar = (ozet, no)
    with _kilit:
        if anahtar in _onbellek:
            _onbellek.move_to_end(anahtar)
            return _onbellek[anahtar]
    once = ocr_araci.sayac()
    goruntuler = ciz(icerik, no)  # [] ya da [görüntü]; çizilemezse OkumaHatasi (sayılır, yukarı gider)
    sayfa = None
    if goruntuler:
        resim, satirlar = ocr_yon.yonu_duzelt(goruntuler[0], oku(goruntuler[0], no), no, oku, osd)  # T-117: ters tarama
        sayfa = (resim, tuple(satirlar))
    if ocr_araci.sayac() == once:  # araç hatasıyla geçen okuma önbelleğe girmez (dosya başı)
        with _kilit:
            _onbellek[anahtar] = sayfa
            while len(_onbellek) > _EN_COK_SAYFA:
                _onbellek.popitem(last=False)
    return sayfa


def sayfalari_oku(icerik: bytes, ciz: Callable[[bytes, int], list], oku: Callable[[object, int], list[OcrSatir]],
                  osd: Callable[[object], str], satir_esigi: int | None = None) -> tuple[list, list[OcrSatir]]:  # type: ignore[type-arg]
    """(sayfa görüntüleri, OCR satırları) sayfa sırasıyla. `satir_esigi` verilirse toplam satır o sayıya ulaşınca durulur (tespit için
    belgenin başı); verilmezse bütün sayfalar. `ciz(icerik, no)`: o sayfanın görüntüsü ([] → sayfa yok)."""
    ozet = hashlib.sha256(icerik).hexdigest()
    goruntuler: list = []  # type: ignore[type-arg]
    satirlar: list[OcrSatir] = []
    no = 1
    while satir_esigi is None or len(satirlar) < satir_esigi:
        sayfa = _sayfa(ozet, icerik, no, ciz, oku, osd)
        if sayfa is None:
            break
        goruntuler.append(sayfa[0])
        satirlar += sayfa[1]
        no += 1
    return goruntuler, satirlar
