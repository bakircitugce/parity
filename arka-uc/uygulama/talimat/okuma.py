"""
Talimat belgesinin okunması (T-197) — tek sayfalık, metinli PDF (imza zarfından çıkmış; zarf.py). Gerçek Akbank / QNB vadeli
talimatının düzeni (12.10 ve 01.11 salt okunur incelemesi; rakamlar depoda yok):

    AKBANK T.A.S.                      ← ilk satır: banka
    ISTANBUL KURUMSAL SUBESI
    Aşağıda detayları belirtilen işlem(ler)in gerçekleştirilmesini rica ederiz.
    İşlem             Vadeli Mevduat
    Hesap No          TR96 9999 9000 0000 0000 0001 01
    İşlem Tarihi      05/06/2026
    Valör             05/06/2026
    Vade              08/06/2026
    Faiz Oranı        42.00 % Brüt
    Miktar            (Y.…) TL 3,212,765,000.00 (…-TL)    ← yazıyla tutar aynı satıra karışır; sayı "TL 9,999.99" kalıbıyla alınır
    Brüt Faiz         TL 11,090,640.82
    Yasal Kesintiler  TL 1,940,862.14
    Net Faiz          TL 9,149,778.68

Etiketler Türkçe harften ve büyük/küçük harften bağımsız karşılaştırılır (pdf_metin.duz_yazi; uydurma fikstür ASCII yazar). Tutarlar
İngilizce yazımdır (binlik virgül, ondalık nokta; para.tutar_coz "en"); "TL" → TRY. Tarih gg/aa/yyyy. Eksik ya da çözülemeyen alan
AÇIK HATADIR (TalimatHatasi, kodla): tahmin yok, "yaklaşık" yok (AGENTS kural 9). Döviz talimatı ("Döviz Satın Alma" vb.) tür olarak
tanınır ve okuma_doviz.py'de okunur (`oku` türe göre dağıtır). Saf modül.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from .. import iban as iban_araci
from ..okuyucular.pdf_metin import duz_yazi, satirlar
from ..para import tutar_coz

if TYPE_CHECKING:
    from .okuma_doviz import DovizTalimati

TANIMA = ("asagida detaylari belirtilen islem", "sayin bankaniz ile varilan mutabakat")  # düzleştirilmiş; biri geçerse talimat
_ETIKETLER = {"islem": "islem", "hesap no": "hesap_no", "islem tarihi": "islem_tarihi", "valor": "valor", "vade": "vade",
              "faiz orani": "faiz_orani", "miktar": "miktar", "brut faiz": "brut_faiz", "yasal kesintiler": "yasal_kesintiler",
              "net faiz": "net_faiz"}
_TUTAR = re.compile(r"([A-Z]{2,3})\s*([\d,]+\.\d{2})(?!\d)")  # kelime sınırı YOK: gerçek belgede "…altmTL 9,999.99" bitişik gelir
_TARIH = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
_ORAN = re.compile(r"(\d+(?:\.\d+)?)\s*%")
TURLER = {"vadeli mevduat": "vadeli", "doviz": "doviz"}


class TalimatHatasi(ValueError):
    """Okunamayan talimat; `kod` uyarı kalıbına, `str` Türkçe cümleye gider."""

    def __init__(self, kod: str, cumle: str) -> None:
        super().__init__(cumle)
        self.kod = kod


@dataclass(frozen=True)
class Talimat:
    tur: str  # "vadeli" | "doviz" | "bilinmiyor"
    banka: str
    iban: str
    islem_tarihi: date
    valor: date
    vade: date
    faiz_orani: Decimal
    miktar: Decimal
    brut_faiz: Decimal
    yasal_kesintiler: Decimal
    net_faiz: Decimal
    para_birimi: str


def _duz_metin(pdf: bytes) -> str:
    """Belgenin bütün metni düzleştirilmiş (Türkçe harf ve büyük/küçük harften bağımsız); bozuk PDF'te boş."""
    try:
        return duz_yazi(" ".join(s.metin for s in satirlar(pdf, duzen=True)))
    except Exception:  # noqa: BLE001 — bozuk PDF talimat değildir
        return ""


def talimat_mi(pdf: bytes) -> bool:
    """Metinli PDF bir hazine talimatı mı (tanıma cümlelerinden biri)?"""
    yazi = _duz_metin(pdf)
    return any(k in yazi for k in TANIMA)


def unvan_gecer_mi(pdf: bytes, unvan: str) -> bool:
    """Talimat metninde şirketin unvanı geçiyor mu (Tuğçe 01.11 §4/§6: \"PHILIP MORRIS PAZARLAMA VE SATIŞ A.Ş.\" kontrolü) —
    Türkçe harf ve büyük/küçük harften bağımsız, boşluklar tek boşluk. Boş unvan: kontrol yok (True)."""
    aranan = " ".join(duz_yazi(unvan).split())
    return not aranan or aranan in " ".join(_duz_metin(pdf).split())


def _alanlar(pdf: bytes) -> tuple[str, dict[str, str]]:
    """(banka, etiket → değer). Etiket satırın başında; değer etiketten sonraki en az iki boşluktan sonrası."""
    metinler = [s.metin for s in satirlar(pdf, duzen=True) if s.metin.strip()]
    if not metinler:
        raise TalimatHatasi("talimat_metin_yok", "talimatta okunabilir metin yok")
    alanlar: dict[str, str] = {}
    for metin in metinler:
        parcalar = re.split(r"\s{2,}", metin.strip(), maxsplit=1)
        if len(parcalar) == 2:
            etiket = _ETIKETLER.get(duz_yazi(parcalar[0]))
            if etiket and etiket not in alanlar:
                alanlar[etiket] = parcalar[1].strip()
    return metinler[0].strip(), alanlar


def _tarih(alan: str, deger: str) -> date:
    e = _TARIH.search(deger)
    if not e:
        raise TalimatHatasi("talimat_tarih", f"talimatta {alan} tarihi okunamadı")
    return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))


def _tutar(alan: str, deger: str) -> tuple[str, Decimal]:
    e = _TUTAR.search(deger)
    if not e:
        raise TalimatHatasi("talimat_tutar", f"talimatta {alan} tutarı okunamadı")
    try:
        return ("TRY" if e.group(1) == "TL" else e.group(1)), tutar_coz(e.group(2), "en")
    except (InvalidOperation, ValueError):
        raise TalimatHatasi("talimat_tutar", f"talimatta {alan} tutarı çözülemedi") from None


def turu(pdf: bytes) -> str:
    """Talimatın türü: "vadeli" | "doviz" | "bilinmiyor" (İşlem satırından)."""
    _, alanlar = _alanlar(pdf)
    return next((t for k, t in TURLER.items() if k in duz_yazi(alanlar.get("islem", ""))), "bilinmiyor")


def oku(pdf: bytes) -> Talimat | DovizTalimati:
    """Talimatın alanları: vadeli (Talimat) ya da döviz (DovizTalimati, okuma_doviz.py); eksik ya da çözülemeyen alanda TalimatHatasi."""
    banka, alanlar = _alanlar(pdf)
    tur = next((t for k, t in TURLER.items() if k in duz_yazi(alanlar.get("islem", ""))), "bilinmiyor")
    if tur == "doviz":
        from . import okuma_doviz  # döngü olmasın: okuma_doviz ortak yardımcıları buradan alır

        return okuma_doviz.oku(pdf)
    if tur != "vadeli":
        raise TalimatHatasi("talimat_turu", f"talimatın türü tanınmadı ({alanlar.get('islem', '?')})")
    eksik = [a for a in ("hesap_no", "islem_tarihi", "valor", "vade", "faiz_orani", "miktar", "brut_faiz", "yasal_kesintiler", "net_faiz")
             if a not in alanlar]
    if eksik:
        raise TalimatHatasi("talimat_alan_eksik", f"talimatta alan yok: {', '.join(eksik)}")
    try:
        hesap = iban_araci.esitle(alanlar["hesap_no"])
    except ValueError:
        raise TalimatHatasi("talimat_iban", "talimattaki hesap numarası IBAN değil") from None
    oran = _ORAN.search(alanlar["faiz_orani"])
    if not oran:
        raise TalimatHatasi("talimat_oran", "talimatta faiz oranı okunamadı")
    pb, miktar = _tutar("Miktar", alanlar["miktar"])
    return Talimat(tur, banka, hesap, _tarih("İşlem", alanlar["islem_tarihi"]), _tarih("Valör", alanlar["valor"]),
                   _tarih("Vade", alanlar["vade"]), Decimal(oran.group(1)), miktar, _tutar("Brüt Faiz", alanlar["brut_faiz"])[1],
                   _tutar("Yasal Kesintiler", alanlar["yasal_kesintiler"])[1], _tutar("Net Faiz", alanlar["net_faiz"])[1], pb)
