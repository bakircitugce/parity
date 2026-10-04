"""
Akbank görüntü okuyucusunun alan okuyucuları (T-53; T-122'de akbank.py'den ayrıldı — dosya 300 satırı aşmasın): belge tarihi, para
birimi, hesap no, IBAN, sütun başlıkları, sayı hücresi, hareket satırı. Belgenin akışı ve hesap başına kısmi sonuç akbank.py'de.

- Sayılar SÜTUNDAN okunur: başlık sözcüklerinin x'leri ayraçtır, sağa hizalı sayının sağ kenarı hangi aralıktaysa o sütun; OCR'nin
  böldüğü parçalar birleştirilir; yazım tutmuyorsa hücre rakam beyaz listesiyle yeniden okunur; yine tutmuyorsa OKUNAMADI.
- IBAN sağlaması tutmazsa hücre yeniden okunur, yine tutmazsa OKUNAMADI. Satır tarihi belge tarihinden farklıysa OKUNAMADI (günlük
  belge; farklılık OCR hatasıdır). Hiçbir değer tahminle doldurulmaz.
- Hatalar OkumaHatasi; hangi satırda olduğu cümlede ("sayfa X satır Y") — akbank.py satır numarasını kısmi hataya ayrıca yazar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .. import iban, para
from . import ocr
from .ekstre import Hareket, Kaynak
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
TUTAR = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})*\.\d{2}$")
GEVSEK_TARIH = re.compile(r"^[\dOoSsIl]{2}[.,][\dOoSsIl]{2}[.,]\d{4}$")
IBAN_PARCA = re.compile(r"^(?:TR\d{2}|\d{4}|\d{2})$")


def tarih(yazi: str) -> date:
    e = TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05.08.2026)")


def tutar(yazi: str) -> Decimal:
    deger = ocr.tutar_dene(yazi, TUTAR, "en")
    if deger is None:
        raise OkumaHatasi("tutar", f"tutar okunamadı: '{yazi[:20]}' (beklenen 1,234,567.89)")
    return deger


def kaynak(s: ocr.OcrSatir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


@dataclass
class Sutunlar:
    """Başlık sözcüklerinin (sol, sağ) kenarları. Sayılar başlığın SAĞ kenarına hizalıdır: hücrenin sözcükleri sağ kenarı o başlığın sağ
    kenarına yakın olanlardır (ocr.sutun_sozcukleri) — sütunlar arasındaki gürültü ve başlığın soluna taşan geniş sayı sorun olmaz (T-52)."""

    tarih: tuple[int, int]
    valor: tuple[int, int]
    tutar: tuple[int, int]
    bakiye: tuple[int, int]
    aciklama: tuple[int, int]

    def sag(self, ad: str) -> int:
        return getattr(self, ad)[1]


def sutunlar(satir: ocr.OcrSatir) -> Sutunlar | None:
    x: dict[str, tuple[int, int]] = {}
    for w in satir.sozcukler:
        m = duz_yazi(w.metin)
        if m.startswith("tarih") and "tarih" not in x:
            x["tarih"] = (w.sol, w.sag)
        elif m.startswith("val") and "valor" not in x:
            x["valor"] = (w.sol, w.sag)
        elif m.startswith("tuta") and "tutar" not in x:
            x["tutar"] = (w.sol, w.sag)
        elif m.startswith("bakiye") and "bakiye" not in x:
            x["bakiye"] = (w.sol, w.sag)
        elif "klama" in m and "aciklama" not in x:
            x["aciklama"] = (w.sol, w.sag)
    return Sutunlar(**x) if {"tarih", "valor", "tutar", "bakiye", "aciklama"} <= set(x) else None


def belge_tarihi(satirlar: list[ocr.OcrSatir]) -> tuple[date, Kaynak]:
    for s in satirlar:
        duz = duz_yazi(s.metin)
        if duz.startswith("tarih/date:") or duz.startswith("tarih/date :"):
            sozcukler = [w.metin for w in s.sozcukler if TARIH.match(w.metin)]
            if sozcukler:
                return tarih(sozcukler[0]), kaynak(s)
    raise OkumaHatasi("tarih", "belgenin tarihi bulunamadı (beklenen 'Tarih/Date: 05.08.2026')")


def para_birimi(s: ocr.OcrSatir) -> str:
    sozcukler = [w.metin for w in s.sozcukler]
    for i, w in enumerate(sozcukler):
        if duz_yazi(w).startswith("turu") and i + 1 < len(sozcukler):
            try:
                return para.bilinen_para_birimi(sozcukler[i + 1].strip(":"))
            except para.TutarHatasi as hata:
                raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: para birimi okunamadı ('Döviz Türü: TL' beklenir)")


def hesap_no(s: ocr.OcrSatir) -> str:
    """"Hesap No: 0001001 …" satırındaki numara — yalnız kimlik için (T-122: okunamayan hesabın uyarısında IBAN okunamamışsa bu yazılır);
    bulunamazsa "" (hata değil: hesap IBAN'ıyla bağlanır, bu numara karşılaştırmaya girmez)."""
    sozcukler = [w.metin for w in s.sozcukler]
    for i, w in enumerate(sozcukler[:-1]):
        if duz_yazi(w).rstrip(":") == "no":
            aday = ocr.rakamlastir(sozcukler[i + 1]).rstrip(":")
            return aday if aday.isdigit() else ""
    return ""


def iban_oku(resim, s: ocr.OcrSatir) -> str:  # type: ignore[no-untyped-def]
    sozcukler = list(s.sozcukler)
    basla = next((i + 1 for i, w in enumerate(sozcukler) if w.metin.rstrip(":").lower() == "no" or w.metin.lower() == "no:"), None)
    if basla is None:
        raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN satırı çözülemedi")
    parcalar: list[ocr.Sozcuk] = []
    for w in sozcukler[basla:]:
        if IBAN_PARCA.match(ocr.rakamlastir(w.metin)) or (not parcalar and w.metin.upper().startswith("TR")):
            parcalar.append(w)
        else:
            break
    yazim = "".join(ocr.rakamlastir(w.metin) for w in parcalar)  # O→0, l→1 gibi karışmalar
    try:
        return iban.dogrula(yazim)
    except iban.IbanHatasi:
        pass
    if parcalar:  # OCR bir haneyi bozmuş olabilir: IBAN hücresini yeniden oku
        yeniden = ocr.hucre_oku(resim, parcalar[0].sol - 4, min(w.ust for w in parcalar), parcalar[-1].sag + 4,
                                max(w.ust + w.yuk for w in parcalar), "TR0123456789")
        try:
            return iban.dogrula(yeniden)
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN okunamadı ({hata.kod}; görüntüden iki okuma da tutmadı)") from None
    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN okunamadı")


def sayi(resim, s: ocr.OcrSatir, sutun: Sutunlar, *sutun_adlari: str, zorla: bool = False) -> Decimal:  # type: ignore[no-untyped-def]
    """Verilen sütunlardan ilk dolu olanı: önce OCR sözcükleri; yazım tutmuyorsa, çözülemiyorsa ('01,014,…' başa fazladan sıfır) ya da
    `zorla` ise hücre yeniden okunur; yine olmazsa OKUNAMADI (tahmin yok, hata sunucuya sıçramaz — gerçek Akbank belgesi, T-52)."""
    for ad in sutun_adlari:
        metin, parcalar = ocr.sutun_metni(s, sutun.sag(ad))
        if not parcalar:
            continue
        metin = ocr.rakamlastir(metin)
        deger = ocr.tutar_dene(metin, TUTAR, "en")
        if zorla or deger is None:
            yeniden = ocr.rakamlastir(ocr.hucre_yeniden_oku(resim, parcalar))
            if metin.startswith("-") and not yeniden.startswith("-"):
                yeniden = "-" + yeniden  # tek satır okuma baştaki eksiyi düşürebiliyor; işaret ilk okumadan
            metin, deger = yeniden, ocr.tutar_dene(yeniden, TUTAR, "en")
        if deger is None:
            raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: {ad} hücresi okunamadı ('{metin[:20]}'; görüntüden iki okuma da tutmadı)")
        return deger
    raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: {'/'.join(sutun_adlari)} sütununda sayı yok")


def hareket_gibi(s: ocr.OcrSatir) -> bool:
    """Hareket satırı iki tarihle başlar; OCR bir haneyi bozmuş olabilir (0→O, 1→l), gevşek tarih deseni kabul edilir."""
    if len(s.sozcukler) < 4:
        return False
    ilk, ikinci = s.sozcukler[0].metin, s.sozcukler[1].metin
    return bool(GEVSEK_TARIH.match(ilk) and GEVSEK_TARIH.match(ikinci))


def hareket(resim, s: ocr.OcrSatir, sutun: Sutunlar, belge_gunu: date, sira: int, zorla: bool = False) -> Hareket:  # type: ignore[no-untyped-def]
    sozcukler = list(s.sozcukler)
    if len(sozcukler) < 4:
        raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin[:40]}'")
    tarihler = []
    for w in sozcukler[:2]:
        yazi = ocr.rakamlastir(w.metin).replace(",", ".")
        if not TARIH.match(yazi):
            yazi = ocr.rakamlastir(ocr.hucre_oku(resim, w.sol - 4, w.ust, w.sag + 4, w.ust + w.yuk, "0123456789."))
        try:
            tarihler.append(tarih(yazi))
        except OkumaHatasi as hata:
            raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
    if tarihler[0] != belge_gunu:
        raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: hareket tarihi {tarihler[0].isoformat()} belge tarihinden ({belge_gunu.isoformat()}) "
                                   "farklı (günlük belge; görüntü okuma hatası olabilir)")
    tutar_degeri = sayi(resim, s, sutun, "tutar", zorla=zorla)
    try:
        bakiye: Decimal | None = sayi(resim, s, sutun, "bakiye", zorla=zorla)
    except OkumaHatasi as hata:
        if hata.kod != "tutar":
            raise
        bakiye = None  # görüntüden iki okuma da tutmadı: tanık satırla türetilir (ocr.bakiyeyi_turet, akbank._ekstre); tanık yoksa OKUNAMADI
    aciklama = " ".join(w.metin for w in sozcukler if w.sol >= sutun.aciklama[0] - 4)
    return Hareket(sira, tarihler[0], tarihler[1], aciklama, "", tutar_degeri, bakiye, kaynak(s))
