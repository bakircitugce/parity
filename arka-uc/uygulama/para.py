"""
Para yardımcıları — tutar okuma (TR "1.234,56" · EN "1,234.56"), yazma, kuruş ve iki yoldan toplam.

Kurallar (AGENTS kural 5 ve 9):
- Para yalnız `Decimal` ile tutulur; float hiçbir girişte kabul edilmez (TypeError). Kayan nokta 0,10 + 0,20'yi bile
  kuruşu kuruşuna tutturamaz; mutabakatta tek kuruş fark "FARK" demektir.
- Yuvarlama YOK: kuruştan küçük anlamlı hane gelirse hata (`kurus`). Sonda fazladan sıfır ("12,340") kayıpsızdır, kabul edilir.
- Belirsiz yazım tahmin edilmez: biçim verilmemişse "1.234" hem "bin iki yüz otuz dört" hem "bir virgül iki yüz otuz dört"
  okunabilir → hata (`belirsiz`). Dosyanın biçimini bilen okuyucu `bicim="tr"` ya da `"en"` verir.
- Boş ile sıfır ayrıdır: boş metin hata (`bos`); boş olabilecek hücre için `tutar_ya_da_bos` → None (BAKİYE BOŞ ≠ 0,00).
- Metinde yalnız rakam (0-9), nokta, virgül ve işaret olur. Para birimi (TL, ₺, USD), iç boşluk, harf, "1e5" → hata
  (`gecersiz`). Para birimini okuyucu ayırır ve ayrıca denetler; iç boşluk PDF'te iki ayrı sayının birleşmesi olabilir.
- İşaret: başta - / + / − (U+2212), sonda - (bazı ekstreler "1.234,56-" yazar), parantez "(1.234,56)" (muhasebe yazımı).
- En çok 16 tam hane (veritabanında NUMERIC(18,2)) — fazlası `cok_buyuk`.
Sonuç her zaman iki ondalıklı `Decimal`'dir (üs -2); "-0,00" sıfıra eşitlenir.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal, Inexact, InvalidOperation, localcontext
from typing import Literal

Bicim = Literal["tr", "en"]
KURUS = Decimal("0.01")
EN_COK_TAM_HANE = 16
_AYRACLAR: dict[str, tuple[str, str]] = {"tr": (".", ","), "en": (",", ".")}  # (binlik, ondalık)
_GOVDE = re.compile(r"[0-9.,]+")
_RAKAMLAR = re.compile(r"[0-9]+")
_ILK_GRUP = re.compile(r"[1-9][0-9]{0,2}")  # gruplu sayının ilk grubu: 1–999


class TutarHatasi(ValueError):
    """Tutar okunamadı, yazılamadı ya da toplam tutmadı.
    `kod`: bos · gecersiz · belirsiz · grup · kurus · cok_buyuk · toplam."""

    def __init__(self, kod: str, mesaj: str) -> None:
        super().__init__(mesaj)
        self.kod = kod


def _kisa(metin: str) -> str:
    return metin if len(metin) <= 40 else metin[:37] + "…"


def _float_yasak(deger: object) -> None:
    if isinstance(deger, float):
        raise TypeError("float kabul edilmez: para Decimal ile tutulur (kuruş kaybı olmasın)")


# ── Okuma ─────────────────────────────────────────────────────────────────────────────────────────────────

def tutar_coz(metin: str, bicim: Bicim | None = None) -> Decimal:
    """Metni kuruşu kuruşuna `Decimal`'e çevirir. Biçim verilmezse ayraçlardan çıkarılır; çıkarılamıyorsa `belirsiz`."""
    _float_yasak(metin)
    if not isinstance(metin, str):
        raise TypeError(f"tutar metin olarak verilir, {type(metin).__name__} verildi")
    ham = metin.strip()
    if not ham:
        raise TutarHatasi("bos", "tutar boş (boş ile sıfır ayrıdır; boş olabilecek hücre için tutar_ya_da_bos)")
    negatif, govde = _isareti_ayir(ham)
    if not govde:
        raise TutarHatasi("gecersiz", f"yalnız işaret var: '{_kisa(ham)}'")
    if not _GOVDE.fullmatch(govde):
        raise TutarHatasi("gecersiz", f"tutarda rakam, nokta ve virgül dışında işaret var: '{_kisa(ham)}'")
    binlik, ondalik = _ayraclar(govde, bicim)
    tam, kesir = _parcala(govde, binlik, ondalik)
    return _decimal_kur(negatif, tam, kesir, ham)


PARA_BIRIMI_ESLEME = {"TL": "TRY"}  # T-Base ve bankalar "TL" yazar


def para_birimi_kodu(yazi: str) -> str:
    """Belgedeki para birimi yazısı → üç harfli kod ("TL" → TRY, "usd" → USD); başka her yazım TutarHatasi("para_birimi")."""
    kod = yazi.strip().upper()
    kod = PARA_BIRIMI_ESLEME.get(kod, kod)
    if len(kod) != 3 or not kod.isascii() or not kod.isalpha():
        raise TutarHatasi("para_birimi", f"para birimi okunamadı: '{_kisa(yazi.strip())}'")
    return kod


# Bankaların Türkiye'de kullandığı para birimleri. Görüntüden okuma (OCR) harf karışmasıyla "ARE" gibi üç harfli ama var olmayan
# kodlar üretebildiğinden OCR okuyucuları yalnız bu listeyi kabul eder (metinli belgelerde para_birimi_kodu yeterlidir).
BILINEN_PARA_BIRIMLERI = frozenset({"TRY", "USD", "EUR", "GBP", "CHF", "JPY", "CAD", "AUD", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON",
                                    "BGN", "RUB", "CNY", "HKD", "SGD", "INR", "AED", "SAR", "QAR", "KWD", "BHD", "OMR", "ZAR", "MXN", "BRL", "KRW", "ILS", "NZD"})


def bilinen_para_birimi(yazi: str) -> str:
    """para_birimi_kodu + bilinen liste denetimi: 'ARE' gibi var olmayan üç harfli kod TutarHatasi("para_birimi") (T-52)."""
    kod = para_birimi_kodu(yazi)
    if kod not in BILINEN_PARA_BIRIMLERI:
        raise TutarHatasi("para_birimi", f"bilinmeyen para birimi: '{_kisa(yazi.strip())}'")
    return kod


def tutar_ya_da_bos(metin: str | None, bicim: Bicim | None = None) -> Decimal | None:
    """Boş hücre (None ya da yalnız boşluk) → None; dolu hücre → `tutar_coz`. Sıfır boş değildir: "0,00" → 0,00."""
    if metin is None or (isinstance(metin, str) and not metin.strip()):
        return None
    return tutar_coz(metin, bicim)


def _isareti_ayir(metin: str) -> tuple[bool, str]:
    """(negatif mi, işaretsiz gövde). Parantez, baştaki - / + / −, sondaki -; birden çok işaret hata."""
    govde = metin.replace("−", "-")
    negatif, isaret_sayisi = False, 0
    if len(govde) >= 2 and govde[0] == "(" and govde[-1] == ")":
        negatif, govde, isaret_sayisi = True, govde[1:-1].strip(), 1
    if govde[:1] in ("+", "-") and govde:
        negatif, govde, isaret_sayisi = govde[0] == "-", govde[1:].strip(), isaret_sayisi + 1
    elif govde[-1:] == "-":
        negatif, govde, isaret_sayisi = True, govde[:-1].strip(), isaret_sayisi + 1
    if isaret_sayisi > 1 or "-" in govde or "+" in govde:
        raise TutarHatasi("gecersiz", f"tutarda birden çok işaret var: '{_kisa(metin)}'")
    return negatif, govde


def _ayraclar(govde: str, bicim: Bicim | None) -> tuple[str, str]:
    """(binlik, ondalık) ayraçları. Biçim verilmişse ondan; yoksa yazımdan, ancak tek anlamlıysa."""
    if bicim is not None:
        if bicim not in _AYRACLAR:
            raise ValueError(f"bilinmeyen tutar biçimi: {bicim} (tr ya da en)")
        return _AYRACLAR[bicim]
    nokta, virgul = govde.count("."), govde.count(",")
    if nokta and virgul:  # ikisi de var: sondaki ondalıktır
        ondalik = "." if govde.rfind(".") > govde.rfind(",") else ","
        return ("," if ondalik == "." else "."), ondalik
    tek = "." if nokta else ("," if virgul else "")
    if not tek:
        return "", ""  # ayraçsız tam sayı
    if govde.count(tek) > 1:
        return tek, ""  # aynı ayraç birden çok kez: binliktir
    oncesi, sonrasi = govde.split(tek)
    if len(sonrasi) == 3 and _ILK_GRUP.fullmatch(oncesi):
        raise TutarHatasi("belirsiz", f"'{_kisa(govde)}' hem binlik hem ondalık okunabilir; dosyanın biçimi (tr/en) belirtilmeli")
    return "", tek  # tek ayraç, ardından 3 hane değil (ya da önü grup olamaz): ondalıktır


def _parcala(govde: str, binlik: str, ondalik: str) -> tuple[str, str]:
    """Tam ve kesir rakamları; binlik gruplaması denetlenir (ilk grup 1–999, sonrakiler tam 3 hane)."""
    if ondalik and ondalik in govde:
        if govde.count(ondalik) > 1:
            raise TutarHatasi("gecersiz", f"ondalık ayracı birden çok: '{_kisa(govde)}'")
        tam, kesir = govde.split(ondalik)
        if not _RAKAMLAR.fullmatch(kesir):
            raise TutarHatasi("gecersiz", f"ondalık kısım yalnız rakam olmalı: '{_kisa(govde)}'")
    else:
        tam, kesir = govde, ""
    if binlik and binlik in tam:
        gruplar = tam.split(binlik)
        if not _ILK_GRUP.fullmatch(gruplar[0]) or any(len(g) != 3 or not _RAKAMLAR.fullmatch(g) for g in gruplar[1:]):
            raise TutarHatasi("grup", f"binlik gruplaması bozuk: '{_kisa(govde)}'")
        tam = "".join(gruplar)
    if not _RAKAMLAR.fullmatch(tam):
        raise TutarHatasi("gecersiz", f"tam kısım yalnız rakam olmalı: '{_kisa(govde)}'")
    return tam, kesir


def _decimal_kur(negatif: bool, tam: str, kesir: str, ham: str) -> Decimal:
    if len(kesir) > 2 and kesir[2:].strip("0"):
        raise TutarHatasi("kurus", f"kuruştan küçük hane var: '{_kisa(ham)}' (yuvarlama yapılmaz)")
    tam = tam.lstrip("0") or "0"
    if len(tam) > EN_COK_TAM_HANE:
        raise TutarHatasi("cok_buyuk", f"tutar en çok {EN_COK_TAM_HANE} tam hane olabilir")
    deger = Decimal(f"{'-' if negatif else ''}{tam}.{kesir[:2].ljust(2, '0')}")
    return deger if deger != 0 else Decimal("0.00")  # "-0,00" gösterilmez


# ── Yazma ve kuruş ────────────────────────────────────────────────────────────────────────────────────────

def _kuruslu(tutar: object) -> Decimal:
    """Girişi denetleyip iki ondalıklı `Decimal`'e çevirir: yalnız Decimal ya da tam sayı; yuvarlamadan."""
    _float_yasak(tutar)
    if isinstance(tutar, bool) or not isinstance(tutar, (Decimal, int)):
        raise TypeError(f"tutar Decimal (ya da tam sayı) olmalı, {type(tutar).__name__} verildi")
    deger = Decimal(tutar)
    if not deger.is_finite():
        raise TutarHatasi("gecersiz", "sonsuz ya da sayı olmayan tutar")
    if deger.adjusted() >= EN_COK_TAM_HANE:
        raise TutarHatasi("cok_buyuk", f"tutar en çok {EN_COK_TAM_HANE} tam hane olabilir")
    try:
        with localcontext() as ortam:
            ortam.prec = EN_COK_TAM_HANE + 10
            ortam.traps[Inexact] = True  # sıfır olmayan hane atılacaksa dur (sondaki sıfırlar serbest)
            iki = deger.quantize(KURUS)
    except (Inexact, InvalidOperation):
        raise TutarHatasi("kurus", f"kuruştan küçük hane var: {deger} (yuvarlama yapılmaz)") from None
    return iki if iki != 0 else Decimal("0.00")


def tutar_yaz(tutar: Decimal | int, dil: Bicim = "tr") -> str:
    """Ekran ve rapor yazımı: TR "1.234.567,80" · EN "1,234,567.80"; her zaman iki ondalık, eksi başta."""
    if dil not in _AYRACLAR:
        raise ValueError(f"bilinmeyen dil: {dil} (tr ya da en)")
    deger = _kuruslu(tutar)
    binlik, ondalik = _AYRACLAR[dil]
    tam, kesir = f"{abs(deger):f}".split(".")
    gruplu = f"{int(tam):,}".replace(",", binlik)
    return f"{'-' if deger < 0 else ''}{gruplu}{ondalik}{kesir}"


def duz_yaz(tutar: Decimal | int) -> str:
    """Sunucu–arayüz arası düz metin: "-1234.56" (gruplamasız, nokta ondalık). JSON'a sayı değil bu metin yazılır."""
    return f"{_kuruslu(tutar):f}"


def kurus(tutar: Decimal | int) -> int:
    """Tam sayı kuruş: 1.234,56 → 123456."""
    return int(_kuruslu(tutar).scaleb(2))


# ── Toplam ───────────────────────────────────────────────────────────────────────────────────────────────

def _decimal_toplami(tutarlar: list[Decimal]) -> Decimal:
    with localcontext() as ortam:
        ortam.prec = 60
        ortam.traps[Inexact] = True
        return sum(tutarlar, Decimal("0.00"))


def _kurus_toplami(tutarlar: list[Decimal]) -> int:
    return sum(kurus(t) for t in tutarlar)


def topla(tutarlar: Iterable[Decimal | int]) -> Decimal:
    """İki bağımsız yoldan toplam (AGENTS kural 5): ondalık toplam ve tam sayı kuruş toplamı. Tutmazsa `toplam` hatası;
    tutmayan toplamdan belge üretilmez. Boş liste → 0,00."""
    liste = [_kuruslu(t) for t in tutarlar]
    ondalik_yol, kurus_yol = _decimal_toplami(liste), _kurus_toplami(liste)
    if ondalik_yol.scaleb(2) != kurus_yol:
        raise TutarHatasi("toplam", f"iki yoldan toplam tutmadı: {ondalik_yol} ≠ {kurus_yol} kuruş")
    return _kuruslu(ondalik_yol)
