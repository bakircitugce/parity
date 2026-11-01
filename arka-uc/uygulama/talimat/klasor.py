"""
Talimat klasöründen aday seçimi (T-201; Tuğçe 01.11 §4, §6, §7) — SAF: klasördeki dosya adları + günün listelerindeki tarihler → bakılacak
dosyalar. Klasör okuma, zarf açma, unvan ve yükleme mutabakat/talimat_toplama.py'de.

Tuğçe'nin kuralı: klasörde (Treasury paylaşımındaki Archive_New) üç şirketin talimatları karışık durur; adında `_IN_` olanlar vadeli
(Investment), `_FX_` olanlar döviz talimatıdır ("AKBANK_IN_20261021_31697.pdf.cms"). Tarih kontrolünde vadeli için Value Date (T-Base
satırının valörü), döviz için Transaction Date (satırın işlem tarihi) esastır; talimat ertesi gün hazırlanmış olabilir diye tarih + 2 gün
içindeki dosyalara da bakılır ("işlem tarihi 01.11 ise 01.11–03.11'deki _IN_ dosyaları"). Günün listesinde satır yoksa o türde aday yoktur:
başka günlerin talimatları güne taşınmaz ("satırsız talimat" gürültüsü olmasın).
- Ad deseni büyük/küçük harfe bakmaz; tarih 8 hane (yyyyaagg); desensiz dosya (not, başka belge) aday değildir, sayılır.
- Office kilit dosyası (~$…) ve gizli dosya (. ile başlayan) atlanır (sabah/klasor_kaynagi.py ile aynı).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

AD_DESENI = re.compile(r"_(IN|FX)_(\d{4})(\d{2})(\d{2})_", re.IGNORECASE)
TURLER = {"IN": "vadeli", "FX": "doviz"}
EK_GUN = 2  # Tuğçe 01.11: ilgili tarih + 2 gün


@dataclass(frozen=True)
class Aday:
    ad: str
    tur: str  # vadeli · doviz
    tarih: date  # dosya adındaki tarih


def ad_bilgisi(ad: str) -> Aday | None:
    """Dosya adından tür ve tarih; desene uymayan ya da tarihi geçersiz ad None."""
    e = AD_DESENI.search(ad)
    if e is None:
        return None
    try:
        tarih = date(int(e.group(2)), int(e.group(3)), int(e.group(4)))
    except ValueError:
        return None
    return Aday(ad, TURLER[e.group(1).upper()], tarih)


def pencere(tarihler: Iterable[date], ek_gun: int = EK_GUN) -> set[date]:
    """Satır tarihlerinden aranacak günler: her tarih ve sonrasındaki `ek_gun` gün."""
    return {t + timedelta(days=k) for t in tarihler for k in range(ek_gun + 1)}


def pencere_araliklari(tarihler: Iterable[date], ek_gun: int = EK_GUN) -> list[tuple[date, date]]:
    """Ekran için: satır tarihi → (başı, sonu), tekrarsız ve sıralı."""
    return sorted({(t, t + timedelta(days=ek_gun)) for t in tarihler})


def atlanir_mi(ad: str) -> bool:
    return ad.startswith("~$") or ad.startswith(".")


def adaylar(adlar: Iterable[str], vadeli_tarihleri: Iterable[date], doviz_tarihleri: Iterable[date]) -> list[Aday]:
    """Türünün penceresine düşen dosyalar, ad sırasıyla."""
    pencereler = {"vadeli": pencere(vadeli_tarihleri), "doviz": pencere(doviz_tarihleri)}
    secilen = []
    for ad in sorted(adlar):
        if atlanir_mi(ad):
            continue
        bilgi = ad_bilgisi(ad)
        if bilgi is not None and bilgi.tarih in pencereler[bilgi.tur]:
            secilen.append(bilgi)
    return secilen
