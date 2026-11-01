"""
Döviz talimatının okunması (T-197 döviz adımı) — tek sayfalık, metinli PDF (imza zarfından çıkmış; zarf.py). Gerçek HSBC döviz alım
talimatının düzeni (16.09; 01.11 salt okunur inceleme — rakamlar depoda yok):

    HSBC BANK A.S.                              16/09/2026   ← ilk satır banka; sağda belgenin tarihi (işlem tarihi)
    GENEL MD.KURUMSAL SUBESI
    ISTANBUL
    Sayın bankanız ile varılan mutabakata istinaden aşağıda detayı bulunan işlemin yapılmasını rica ederiz.
    İşlem             Döviz Satın Alma
    EUR Hesap No      TR.. .. (döviz hesabı)
    TL Hesap No       TR.. .. (TL hesabı)
    Döviz Cinsi       EUR
    Tutar             130,000.00                ← para birimi yazılmaz; "Döviz Cinsi" satırından
    İşlem Kuru        56.128941                 ← altı ondalık
    Valör             16/09/2026
    TL Karşılığı      7,311,355.85   (KGV Dahil)

Vadeli talimatla ortak kurallar okuma.py'de (etiketler Türkçe harften bağımsız, tarih gg/aa/yyyy, tutar İngilizce yazım, eksik alan
AÇIK HATA — tahmin yok). T-Base döviz listesiyle (okuyucular/tbase_doviz.py) karşılaştırma talimat/eslestirme.py'de (Tuğçe 01.11 §6):
Döviz Cinsi = Currency, Tutar = Amount, tarih (Valör = Value Date ya da belge tarihi = Transaction Date); valör farkı "tutmuyor" olarak
gösterilir; kur ve TL karşılığı KARŞILAŞTIRILMAZ (listede kur 4 hane, TL karşılığı KGV dahil/hariç), yalnız gösterilir. Saf modül.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from .. import iban as iban_araci
from ..okuyucular.pdf_metin import duz_yazi, satirlar
from ..para import TutarHatasi, para_birimi_kodu, tutar_coz
from .okuma import TalimatHatasi, _tarih

_ETIKETLER = {"islem": "islem", "doviz cinsi": "para_birimi", "tutar": "tutar", "islem kuru": "kur", "valor": "valor",
              "tl karsiligi": "tl_karsiligi"}
_SAYI = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d)")  # İngilizce yazım; "(KGV Dahil)" gibi ekler atlanır
_TARIH = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
YONLER = {"satin alma": "alis", "alis": "alis", "alim": "alis", "satis": "satis", "satim": "satis"}
KUR_HANESI = 6


@dataclass(frozen=True)
class DovizTalimati:
    tur: str  # "doviz"
    banka: str
    yon: str  # "alis" | "satis"
    doviz_iban: str
    tl_iban: str
    para_birimi: str  # alınan / satılan döviz (ISO)
    tutar: Decimal  # döviz tutarı
    kur: Decimal  # işlem kuru, yazıldığı gibi (altı haneye kadar)
    valor: date
    tl_karsiligi: Decimal
    islem_tarihi: date | None  # ilk satırın sağındaki belge tarihi; yoksa None (eşleştirmede Transaction Date ile karşılaştırılır)


def _alanlar(pdf: bytes) -> tuple[str, date | None, dict[str, str]]:
    """(banka, belgenin tarihi, etiket → değer). "<PB> Hesap No" döviz hesabı, "TL Hesap No" TL hesabı."""
    metinler = [s.metin for s in satirlar(pdf, duzen=True) if s.metin.strip()]
    if not metinler:
        raise TalimatHatasi("talimat_metin_yok", "talimatta okunabilir metin yok")
    ilk = metinler[0].strip()
    tarih_e = _TARIH.search(ilk)
    belge_tarihi = date(int(tarih_e.group(3)), int(tarih_e.group(2)), int(tarih_e.group(1))) if tarih_e else None
    banka = (ilk[:tarih_e.start()] if tarih_e else ilk).strip()
    alanlar: dict[str, str] = {}
    for metin in metinler:
        parcalar = re.split(r"\s{2,}", metin.strip(), maxsplit=1)
        if len(parcalar) != 2:
            continue
        etiket_yazisi, deger = duz_yazi(parcalar[0]), parcalar[1].strip()
        etiket = _ETIKETLER.get(etiket_yazisi)
        if etiket is None and etiket_yazisi.endswith("hesap no"):
            etiket = "tl_iban" if etiket_yazisi.startswith("tl ") else "doviz_iban"
        if etiket and etiket not in alanlar:
            alanlar[etiket] = deger
    return banka, belge_tarihi, alanlar


def _sayi(alan: str, deger: str) -> str:
    e = _SAYI.search(deger)
    if not e:
        raise TalimatHatasi("talimat_tutar", f"talimatta {alan} okunamadı")
    return e.group(1)


def _tutar(alan: str, deger: str) -> Decimal:
    try:
        return tutar_coz(_sayi(alan, deger), "en")
    except (InvalidOperation, ValueError):
        raise TalimatHatasi("talimat_tutar", f"talimatta {alan} tutarı çözülemedi") from None


def _kur(deger: str) -> Decimal:
    yazi = _sayi("İşlem Kuru", deger).replace(",", "")
    try:
        kur = Decimal(yazi)
    except InvalidOperation:
        raise TalimatHatasi("talimat_oran", "talimatta işlem kuru çözülemedi") from None
    if kur <= 0 or -kur.as_tuple().exponent > KUR_HANESI:  # type: ignore[operator]
        raise TalimatHatasi("talimat_oran", f"talimatta işlem kuru geçersiz ({yazi})")
    return kur


def _hesap(alan: str, deger: str) -> str:
    try:
        return iban_araci.esitle(deger)
    except ValueError:
        raise TalimatHatasi("talimat_iban", f"talimattaki {alan} IBAN değil") from None


def oku(pdf: bytes) -> DovizTalimati:
    """Döviz talimatının alanları; eksik ya da çözülemeyen alanda TalimatHatasi. Türü vadeli olan belge buraya gelmez (okuma.oku)."""
    banka, belge_tarihi, alanlar = _alanlar(pdf)
    eksik = [a for a in ("islem", "doviz_iban", "tl_iban", "para_birimi", "tutar", "kur", "valor", "tl_karsiligi") if a not in alanlar]
    if eksik:
        raise TalimatHatasi("talimat_alan_eksik", f"talimatta alan yok: {', '.join(eksik)}")
    islem = duz_yazi(alanlar["islem"])
    yon = next((y for k, y in YONLER.items() if k in islem), None)
    if yon is None:
        raise TalimatHatasi("talimat_turu", f"döviz talimatının yönü anlaşılmadı ({alanlar['islem']})")
    try:
        para_birimi = para_birimi_kodu(alanlar["para_birimi"])
    except TutarHatasi as hata:
        raise TalimatHatasi("talimat_alan_eksik", f"talimatta döviz cinsi okunamadı ({hata})") from None
    return DovizTalimati("doviz", banka, yon, _hesap("döviz hesabı", alanlar["doviz_iban"]), _hesap("TL hesabı", alanlar["tl_iban"]),
                         para_birimi, _tutar("Tutar", alanlar["tutar"]), _kur(alanlar["kur"]), _tarih("Valör", alanlar["valor"]),
                         _tutar("TL Karşılığı", alanlar["tl_karsiligi"]), belge_tarihi)
