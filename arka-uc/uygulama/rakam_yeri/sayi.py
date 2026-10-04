"""
Metindeki tutar yazımları (T-132) — "ekrandaki tutar bu satırda nerede yazıyor?" sorusunun ilk adımı. Saf; dosyaya dokunmaz.

- Belgelerde tutar iki ondalıklı yazılır: Türkçe "1.234,56", İngilizce "1,234.56", ayraçsız "1234,56". Yazım, son ayracın ardında tam
  iki hane olmasından çözülür (para.tutar_coz; tek anlamlı): "1.234" (ondalığı belirsiz), tarih "05.08.2026", saat, referans
  numarası ("2026-08-05-0001") tutar SAYILMAZ. Rakam, nokta ve virgül zinciri bir başka rakamın ya da ayracın ortasında başlamaz.
- MT940'ın kendi yazımı ayrı: binliksiz, ondalık ayracı virgül, kuruş 0–2 hane ("13000000,00", "100,") — mt940.py'nin kuralıyla.
- Karşılaştırma MUTLAK değerle: belge işareti ayrı yazabilir ("1.234,56-", "B", "D"); okuyucunun işaretli değeri de ekrana böyle gelir.
  İşaret yerin değil yönün bilgisidir; rakamın kendisi aynı yerde durur.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .. import para

# Önünde rakam ya da ayraç yok; ardında rakam ya da "ayraç + rakam" yok: tarihin ("05.08.2026") ya da sayı zincirinin parçası değil
_IKI_ONDALIK = re.compile(r"(?<![\d.,])\d[\d.,]*[.,]\d{2}(?![\d]|[.,]\d)")
_MT940 = re.compile(r"(?<![\d,])(\d+),(\d{0,2})(?![\d,])")


@dataclass(frozen=True)
class Parca:
    """Metindeki bir tutar yazımı: [bas, son) karakter aralığı, yazısı ve mutlak değeri."""

    bas: int
    son: int
    yazi: str
    deger: Decimal


def tutarlar(metin: str) -> list[Parca]:
    """Metindeki iki ondalıklı tutar yazımları (Türkçe, İngilizce ya da ayraçsız), soldan sağa."""
    cikti: list[Parca] = []
    for e in _IKI_ONDALIK.finditer(metin):
        try:
            cikti.append(Parca(e.start(), e.end(), e.group(0), abs(para.tutar_coz(e.group(0)))))
        except para.TutarHatasi:
            continue  # "1.234.56" gibi kuralı tutmayan yazım tutar değildir
    return cikti


def mt940_tutarlari(metin: str) -> list[Parca]:
    """MT940 satırındaki tutar yazımları ("13000000,00", "100,"): kuruş eksikse sıfırla tamamlanır (mt940._tutar ile aynı kural)."""
    return [Parca(e.start(), e.end(), e.group(0), Decimal(f"{e.group(1)}.{(e.group(2) + '00')[:2]}")) for e in _MT940.finditer(metin)]


def esitler(parcalar: list[Parca], deger: Decimal) -> list[Parca]:
    """Mutlak değeri `deger`in mutlak değerine eşit yazımlar."""
    return [p for p in parcalar if p.deger == abs(deger)]


def bosluksuz(metin: str) -> str:
    """Satırları karşılaştırma yazımı: boşluksuz, küçük harf (iki metin çıkarıcısı aynı satırı farklı boşluklarla yazabilir)."""
    return "".join(metin.split()).casefold()
