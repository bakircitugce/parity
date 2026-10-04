"""
Standart Excel'de günün belgelerinin simge dizilişi (T-129) — Tuğçe'nin "Daily Transactions" sayfasındaki yerler, birebir.

Tuğçe'nin 31.05–05.08 arasındaki simgeli dosyaları aynı düzeni gösterir (Excel'in VML kaydında, pt; Eylül'de gömmemiş, daha eski Mayıs
dosyalarında simgeler B sütununda alt altaydı):
- Simgeler tablonun altında TEK SIRADA: sıranın üstü son veri satırının 6 altı (32 hesap → son satır 37 → 43. satır); 31.05'te 25 simge
  tek sırada AT sütununa kadar gider. Elle eklediği bir iki simgeyi bazen alt satıra koyar; o, kural değil.
- Asıl dizi H sütununun sol kenarından başlar; simgeler sol kenardan sol kenara 95 pt aralıkla sağa dizilir (345, 440, 535 … pt —
  1 inçlik simge + 23 pt boşluk). Bu düzendeki 13 dosyanın 7'sinde bir simgeyi de soldaki boşluğa, G sütununun başına koyar (05.08:
  G'nin sol kenarının 8 pt sağı).
Parity ilk belgeyi bu G yerine, ötekileri H'den 95 pt aralıkla koyar: 05.08'in 19 simgesinin 19'u da Tuğçe'ninkiyle aynı çapaya düşer.
(Tuğçe'nin G'deki simgesi elle konduğu için 7,5 pt aşağıda; burada sıra düz tutulur.)

Çapa (sütun + sütun içi uzaklık, EMU) Tuğçe'nin Excel'inin ölçüsüyle hesaplanır: 144 DPI ekran (1 px = 6350 EMU), Calibri 10'un rakam
genişliği 10 px; sütun pikseli = ⌊(256·genişlik + ⌊128/10⌋) / 256 · 10⌋ (H = 28,2 karakter → 282 px = 1 790 700 EMU), genişliği
tanımsız sütun 88 px. Onun 05.08 dosyasındaki 19 başlangıç çapası ve Acrobat simgelerinin bitiş çapaları bu ölçüyle birebir çıkar.
Başka bir ekranda Excel aynı çapayı kendi ölçüsüyle çizer; sıra ve aralık korunur. Sütun genişlikleri şablondan (openpyxl sayfası).
"""

from __future__ import annotations

import math
from typing import Protocol, Sequence

from openpyxl.worksheet.worksheet import Worksheet

from .gomme import INC_EMU, GomulecekNesne

SIMGE_BOSLUK = 5  # simge sırasının satırı (0 tabanlı) = son veri satırı (1 tabanlı) + 5 → 37 → 0 tabanlı 42 = 43. satır
G_SUTUNU, H_SUTUNU = 6, 7  # 0 tabanlı
G_OFSETI = 101600  # EMU: Tuğçe'nin G'deki simgesi G'nin sol kenarından 16 px (8 pt) içeride
ADIM = 95 * 12700  # EMU: H'den başlayan dizide sol kenardan sol kenara 95 pt (1 206 500 EMU)
EMU_PX, RAKAM_PX, TANIMSIZ_PX = 6350, 10, 88  # Tuğçe'nin ölçüsü: 144 DPI pikseli, Calibri 10 rakamı, genişliği tanımsız sütun


class _Belge(Protocol):
    ad: str
    icerik: bytes


def sutun_pikseli(genislik: float) -> int:
    """Excel'in karakter genişliği → piksel (Tuğçe'nin ekranında: rakam 10 px)."""
    return math.floor((256 * genislik + 128 // RAKAM_PX) / 256 * RAKAM_PX)


class _Sutunlar:
    """Sayfanın sütun genişlikleri (EMU, Tuğçe'nin ölçüsü): tanımlı sütunlar şablondan, gizli sütun 0, tanımsız 88 px."""

    def __init__(self, ws: Worksheet) -> None:
        self._en: dict[int, int] = {}
        for boyut in ws.column_dimensions.values():
            if boyut.min and boyut.max and (boyut.width or boyut.hidden):
                for sutun in range(boyut.min, boyut.max + 1):
                    self._en[sutun - 1] = 0 if boyut.hidden else sutun_pikseli(boyut.width) * EMU_PX

    def en(self, sutun: int) -> int:
        return self._en.get(sutun, TANIMSIZ_PX * EMU_PX)

    def sol(self, sutun: int) -> int:
        """Sütunun sol kenarı, A'nın sol kenarından EMU."""
        return sum(self.en(s) for s in range(sutun))

    def capa(self, x: int) -> tuple[int, int]:
        """Mutlak yatay konum (EMU) → (sütun 0 tabanlı, sütun içi uzaklık EMU)."""
        sutun, sol = 0, 0
        while x >= sol + self.en(sutun):
            sol += self.en(sutun)
            sutun += 1
        return sutun, x - sol


def simge_yerleri(ws: Worksheet, belgeler: Sequence[_Belge], son_satir: int) -> list[GomulecekNesne]:
    """Belgelerin simgeleri Tuğçe'nin dizilişiyle: ilki G yerinde, ötekiler H'den 95 pt aralıkla, hepsi tek sırada; `son_satir`
    tablonun son veri satırı (1 tabanlı). Türü uzantıdan: PDF → Acrobat nesnesi, öteki her şey → paket."""
    sutunlar = _Sutunlar(ws)
    satir = son_satir + SIMGE_BOSLUK
    nesneler = []
    for i, belge in enumerate(belgeler):
        x = sutunlar.sol(G_SUTUNU) + G_OFSETI if i == 0 else sutunlar.sol(H_SUTUNU) + ADIM * (i - 1)
        sutun, ofset = sutunlar.capa(x)
        tur = "pdf" if belge.ad.lower().endswith(".pdf") else "paket"
        nesneler.append(GomulecekNesne(belge.ad, belge.icerik, tur, sutun, satir, ofset, sutunlar.capa(x + INC_EMU)))
    return nesneler
