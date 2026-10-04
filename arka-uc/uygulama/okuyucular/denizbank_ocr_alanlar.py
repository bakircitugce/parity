"""
Denizbank Inter-Vision GÖRÜNTÜ ekstresinin alanları (T-130) — denizbank_ocr.py'nin yardımcısı: "IBAN :", "Tarih Aralığı:", "… tarih
aralığı ile filtreleme yapılmıştır", "… tarihi itibariyle kullanılabilir bakiye … TRY dır", hesap türü satırının para birimi ("TRY …
SABİT FAİZLİ"), tablo başlığı ve hareket satırı. Hepsi görüntüden okunur (ocr.py): OCR yazımı tutmazsa bölge beyaz listeyle yeniden
okunur, yine tutmazsa OkumaHatasi — tahmin yok. Ayrı dosya: sayfa akışı ve hesap kurma denizbank_ocr.py'de (tek sorumluluk, 300 satır).
🔴 Gerçek belgede (01.09.2026 "PAZ EKSTRE.pdf") OCR "Tarih Aralığı: 01.09.2026 - 01.09.2026" satırındaki tireyi düşürdü: tarihler tireden
bağımsız, sırayla alınır. Tutarlar Türkçe yazımla (1.234,56); İngilizce yazım tutar sayılmaz (OKUNAMADI).
- Kullanılabilir bakiye İKİ kez okunur: satırın OCR'ı ve hücrenin rakam beyaz listesiyle yeniden okunuşu (denizbank_ocr hangi durumda
  ikisinin aynı olmasını istediğine karar verir). Hareket satırının sayıları yerleşimden bağımsız okunur: iki tarih, ref no, sonra
  ardışık iki sayı (± işlem tutarı, bakiye), kalanı açıklama — görüntü belgenin hareketli bir gerçek örneği henüz görülmedi.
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
TUTAR = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})*,\d{2}$")  # Türkçe yazım: 1.456,78
_TARIHLER = re.compile(r"\d{2}\.\d{2}\.\d{4}")
_SAYI_PARCASI = re.compile(r"^(?:[-+]|[-+]?[\d.,]*\d[\d.,]*)$")  # rakamlastir sonrası: rakam/ayraç ya da tek başına işaret
_IBAN_PARCA = re.compile(r"^(?:TR\d{2,}|\d{1,8})$")  # dörtlü gruplar; OCR grupları birleştirebilir ya da bölebilir
_EKLI = re.compile(r"(.*\d)([A-Za-z]{2,3})")  # '1.456,78TRY': para birimi sayıya bitişik okunabilir
_PARCA_ARALIGI = 40  # piksel (300 dpi): bölünmüş sayının iki parçası arası en çok bu kadar; komşu sütunlar 100+ piksel uzakta


@dataclass(frozen=True)
class Kapanis:
    """'… tarihi itibariyle kullanılabilir bakiye … TRY dır' cümlesi: bakiyenin tarihi, tutarın iki okuması (geçersiz okuma None) ve
    para birimi (okunamadıysa None)."""

    tarih: date
    okumalar: tuple[Decimal | None, Decimal | None]
    para_birimi: str | None
    kaynak: Kaynak


def yer(s: ocr.OcrSatir) -> str:
    return f"sayfa {s.sayfa} satır {s.no}"


def kaynak(s: ocr.OcrSatir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _tarih_yazisi(w: ocr.Sozcuk) -> str:
    return ocr.rakamlastir(w.metin).replace(",", ".").strip("-.:")


def tarih(yazi: str) -> date:
    e = TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 01.09.2026)")


def _bolge_oku(resim, parcalar: list[ocr.Sozcuk], karakterler: str) -> str:  # type: ignore[no-untyped-def]
    """Sözcüklerin kapladığı alan (ilkinden sonuncuya, biraz payla) beyaz listeyle tek satır olarak yeniden okunur."""
    return ocr.hucre_oku(resim, parcalar[0].sol - 4, min(w.ust for w in parcalar), parcalar[-1].sag + 4, max(w.ust + w.yuk for w in parcalar), karakterler)


def hareket_satiri_mi(s: ocr.OcrSatir) -> bool:
    """Tablo satırı iki tarihle başlar (işlem tarihi, valör). 'gg.aa.yyyy - gg.aa.yyyy tarih aralığı …' ve 'gg.aa.yyyy tarihi
    itibariyle …' cümleleri de tarihle başlar ama ikinci sözcükleri tarih değildir."""
    return len(s.sozcukler) >= 2 and all(TARIH.match(_tarih_yazisi(w)) for w in s.sozcukler[:2])


def tablo_basligi_mi(duz: str) -> bool:
    """'TARİH VALÖR [REF] NO İŞLEM TUTARI BAKİYE AÇIKLAMA' (iki satırlı başlığın alt satırı; OCR 'REF'/'İŞLEM'i ayrı satıra alabilir)."""
    return duz.startswith("tarih") and "valor" in duz


def iban_oku(resim, s: ocr.OcrSatir) -> str:  # type: ignore[no-untyped-def]
    """'IBAN : TR.. .... …' — gruplar birleştirilir (O→0, l→1 geri), sağlama denetlenir; tutmazsa bölge 'TR0123456789' beyaz listesiyle
    yeniden okunur; yine tutmazsa OKUNAMADI (bir hanesi yanlış IBAN başka hesabın bakiyesini karşılaştırmaya sokmasın)."""
    parcalar: list[ocr.Sozcuk] = []
    for w in ocr.etiket_degeri(s, "iban"):
        if not _IBAN_PARCA.match(ocr.rakamlastir(w.metin).upper()):
            break
        parcalar.append(w)
    if not parcalar:
        raise OkumaHatasi("deger", f"{yer(s)}: IBAN değeri yok")
    try:
        return iban.dogrula("".join(ocr.rakamlastir(w.metin).upper() for w in parcalar))
    except iban.IbanHatasi:
        pass
    try:
        return iban.dogrula(_bolge_oku(resim, parcalar, "TR0123456789"))
    except iban.IbanHatasi as hata:
        raise OkumaHatasi("deger", f"{yer(s)}: IBAN okunamadı ({hata.kod}; görüntüden iki okuma da tutmadı)") from None


def _iki_tarih(resim, s: ocr.OcrSatir, sozcukler: list[ocr.Sozcuk], beklenen: str) -> tuple[date, date]:  # type: ignore[no-untyped-def]
    """Sözcüklerden ilk iki tarih (aradaki tire okunmamış olabilir); çıkmazsa bölge '0123456789.-' ile yeniden okunur."""
    yazilar = [_tarih_yazisi(w) for w in sozcukler if TARIH.match(_tarih_yazisi(w))]
    if len(yazilar) < 2 and sozcukler:
        yazilar = _TARIHLER.findall(ocr.rakamlastir(_bolge_oku(resim, sozcukler, "0123456789.-")).replace(",", "."))
    if len(yazilar) < 2:
        raise OkumaHatasi("tarih", f"{yer(s)}: dönem okunamadı (beklenen '{beklenen}')")
    return tarih(yazilar[0]), tarih(yazilar[1])


def donem_oku(resim, s: ocr.OcrSatir) -> tuple[date, date]:  # type: ignore[no-untyped-def]
    """'… Tarih Aralığı: 01.09.2026 - 01.09.2026' (satırın başında şirket adının ikinci satırı olabilir) → (başı, sonu)."""
    return _iki_tarih(resim, s, ocr.etiket_degeri(s, "tarih araligi")[:3], "Tarih Aralığı: 01.09.2026 - 01.09.2026")


def filtre_oku(resim, s: ocr.OcrSatir) -> tuple[date, date]:  # type: ignore[no-untyped-def]
    """'01.09.2026 - 01.09.2026 tarih aralığı ile filtreleme yapılmıştır' → (başı, sonu): 'tarih' sözcüğünden önceki tarihler."""
    sozcukler = list(s.sozcukler)
    son = next((i for i, w in enumerate(sozcukler) if duz_yazi(w.metin).startswith("tarih")), len(sozcukler))
    return _iki_tarih(resim, s, sozcukler[:son], "01.09.2026 - 01.09.2026 tarih aralığı ile filtreleme yapılmıştır")


def _rakam(metin: str) -> str:
    """Sayı yazımı: OCR'nin harfe benzettiği rakamlar geri (ocr.rakamlastir); eksi işareti uzun tire okunabilir ('—250,50') → '-'."""
    return ocr.rakamlastir(metin.replace("—", "-").replace("–", "-"))


def _ayir(metin: str) -> tuple[str, str | None]:
    """'1.456,78TRY' → ('1.456,78', 'TRY'). Ek YALNIZ tam bir tutara bitişikse ayrılır: '7RY' gibi rakam+harf bir parça (OCR'nin bozduğu
    'TRY') sayı sayılıp yarım bir tutarı tamamlamasın."""
    e = _EKLI.fullmatch(metin)
    if e and TUTAR.match(_rakam(e.group(1))):
        return e.group(1), e.group(2)
    return metin, None


def _bolunmus(sol: str, sag: str) -> bool:
    """İki parça bir sayının bölünmüş hâli mi: sol parça henüz tutar değil ve tek başına işaret ya da ayraçla bitiyor, ya da sağ parça
    ayraçla başlıyor ('-' '250,50', '1.206,' '28', '1.206' ',28')."""
    return not TUTAR.match(sol) and (sol in ("-", "+") or sol.endswith((",", ".")) or sag.startswith((",", ".")))


def _sayi_kosulari(sozcukler: list[ocr.Sozcuk]) -> list[list[ocr.Sozcuk]]:
    """Baştan başlayan ardışık sayı kümeleri. Bölünmüş sayı (aralarında en çok _PARCA_ARALIGI piksel) yalnız bölündüğü belliyse birleşir
    (_bolunmus): tamamlanmamış sayıya rastgele bir rakam eklenip geçerli görünen yanlış sayı üretilmesin. Sayı olmayan ilk sözcükte durur."""
    kosular: list[list[ocr.Sozcuk]] = []
    for w in sozcukler:
        govde = _rakam(_ayir(w.metin)[0])
        if not _SAYI_PARCASI.match(govde):
            break
        if kosular and w.sol - kosular[-1][-1].sag <= _PARCA_ARALIGI and _bolunmus(_birlesik(kosular[-1]), govde):
            kosular[-1].append(w)
        else:
            kosular.append([w])
    return kosular


def _birlesik(parcalar: list[ocr.Sozcuk]) -> str:
    return _rakam("".join(_ayir(w.metin)[0] for w in parcalar))


def _okuma(resim, parcalar: list[ocr.Sozcuk]) -> tuple[Decimal | None, Decimal | None]:  # type: ignore[no-untyped-def]
    """(satır okuması, hücrenin beyaz listeyle yeniden okunuşu); geçersiz okuma None. Tek satır okuma baştaki eksiyi düşürebiliyor:
    işaret ilk okumadan alınır."""
    metin = _birlesik(parcalar)
    yeniden = _rakam(ocr.hucre_yeniden_oku(resim, parcalar))
    if metin.startswith("-") and not yeniden.startswith("-"):
        yeniden = "-" + yeniden
    return ocr.tutar_dene(metin, TUTAR, "tr"), ocr.tutar_dene(yeniden, TUTAR, "tr")


def kapanis_oku(resim, s: ocr.OcrSatir) -> Kapanis:  # type: ignore[no-untyped-def]
    """'02.09.2026 tarihi itibariyle kullanılabilir bakiye 1.456,78 TRY dır' → tarih, tutarın iki okuması, para birimi. Tarih 'tarihi'
    sözcüğünden önceki ilk tarih (önüne leke girebilir); okunmazsa o bölge rakam beyaz listesiyle yeniden okunur."""
    sozcukler = list(s.sozcukler)
    bitis = next((k for k, w in enumerate(sozcukler) if duz_yazi(w.metin).startswith("tarihi")), 1)
    yazilar = [_tarih_yazisi(w) for w in sozcukler[:bitis] if TARIH.match(_tarih_yazisi(w))]
    if not yazilar and bitis:
        yazilar = _TARIHLER.findall(ocr.rakamlastir(_bolge_oku(resim, sozcukler[:bitis], "0123456789.")).replace(",", "."))
    try:
        gun = tarih(yazilar[0] if yazilar else "")
    except OkumaHatasi as hata:
        raise OkumaHatasi("tarih", f"{yer(s)}: 'kullanılabilir bakiye' cümlesinin tarihi okunamadı ({hata})", s.no) from None
    i = next((k for k, w in enumerate(sozcukler) if duz_yazi(w.metin) == "bakiye"), None)
    kosular = _sayi_kosulari(sozcukler[i + 1:]) if i is not None else []
    if not kosular:
        raise OkumaHatasi("deger", f"{yer(s)}: 'kullanılabilir bakiye' cümlesinde tutar yok ('{s.metin[:60]}')")
    parcalar = kosular[0]
    ek = _ayir(parcalar[-1].metin)[1]
    kalan = sozcukler[sozcukler.index(parcalar[-1]) + 1:]
    para_birimi = _para_birimi(ek) if ek else ocr.para_birimi_oku(resim, kalan[:1])
    return Kapanis(gun, _okuma(resim, parcalar), para_birimi, kaynak(s))


def _para_birimi(yazi: str) -> str | None:
    try:
        return para.bilinen_para_birimi(yazi) if yazi else None  # 'TL' → TRY; OCR karışması ('ARE') kabul edilmez
    except para.TutarHatasi:
        return None


def hesap_turu_para_birimi(resim, s: ocr.OcrSatir) -> str | None:  # type: ignore[no-untyped-def]
    """'TRY … SABİT FAİZLİ' satırının ilk sözcüğü (metinli Inter-Vision çıktısında 'TRY SABİT FAİZLİ'): bilinen bir para birimi değilse
    sözcük büyük harf beyaz listesiyle yeniden okunur (ocr.para_birimi_oku); yine değilse None. 🔴 Fikstürde ölçüldü (T-130): kayıpsız
    görüntüde OCR satır başındaki 'TRY'yi 'IRY' okudu."""
    return ocr.para_birimi_oku(resim, list(s.sozcukler[:1]))


def tutar_var_mi(s: ocr.OcrSatir) -> bool:
    """Satırda Türkçe yazımlı bir tutar var mı (tablo bölgesinde tarihsiz satırın toplam ya da bozuk hareket olduğunu ele verir)?"""
    sozcukler = list(s.sozcukler)
    return any(TUTAR.match(_birlesik(k)) for i in range(len(sozcukler)) for k in _sayi_kosulari(sozcukler[i:])[:1])


def _sayi(resim, s: ocr.OcrSatir, parcalar: list[ocr.Sozcuk], ad: str) -> Decimal:  # type: ignore[no-untyped-def]
    """Hücre: satır okuması geçerliyse o (bakiye zinciri ve kullanılabilir bakiye kıyası denetler); değilse yeniden okuma; ikisi de
    tutmazsa OKUNAMADI."""
    deger = ocr.tutar_dene(_birlesik(parcalar), TUTAR, "tr")
    if deger is None:
        deger = _okuma(resim, parcalar)[1]
    if deger is None:
        raise OkumaHatasi("tutar", f"{yer(s)}: {ad} okunamadı ('{_birlesik(parcalar)[:20]}'; görüntüden iki okuma da tutmadı; Türkçe yazım beklenir: 1.234,56)", s.no)
    return deger


def hareket(resim, s: ocr.OcrSatir, sira: int) -> Hareket:  # type: ignore[no-untyped-def]
    """'gg.aa.yyyy gg.aa.yyyy ref ±tutar bakiye açıklama' → Hareket. Ref no'dan sonra iki sayı gelmezse OKUNAMADI (tahmin yok)."""
    sozcukler = sorted(s.sozcukler, key=lambda w: w.sol)
    try:
        islem, valor = tarih(_tarih_yazisi(sozcukler[0])), tarih(_tarih_yazisi(sozcukler[1]))
    except OkumaHatasi as hata:
        raise OkumaHatasi("tarih", f"{yer(s)}: hareket satırında {hata}", s.no) from None
    kosular = _sayi_kosulari(sozcukler[3:]) if len(sozcukler) > 3 else []
    if len(kosular) < 2:
        raise OkumaHatasi("deger", f"{yer(s)} tanınmadı: '{s.metin[:50]}' (hareket satırı 'gg.aa.yyyy gg.aa.yyyy ref ±tutar bakiye açıklama' "
                                   "beklenir)", s.no)
    tutar, bakiye = _sayi(resim, s, kosular[0], "işlem tutarı"), _sayi(resim, s, kosular[1], "bakiye")
    aciklama = " ".join(w.metin for w in sozcukler[sozcukler.index(kosular[1][-1]) + 1:])
    return Hareket(sira, islem, valor, aciklama, sozcukler[2].metin, tutar, bakiye, kaynak(s))


def kesin_hucre(resim, s: ocr.OcrSatir, sira: int, ad: str) -> None:  # type: ignore[no-untyped-def]
    """Hareket satırının bir sayısı (0: işlem tutarı, 1: bakiye) başka hiçbir yerle doğrulanamıyorsa iki görüntü okuması (satır ve beyaz
    liste) geçerli ve aynı olmalı; değilse OKUNAMADI. Okunan değer `hareket`teki ile aynıdır (satır okuması geçerliyse o)."""
    kosular = _sayi_kosulari(sorted(s.sozcukler, key=lambda w: w.sol)[3:])
    satir_okumasi, yeniden = _okuma(resim, kosular[sira])
    if satir_okumasi is None or satir_okumasi != yeniden:
        raise OkumaHatasi("tutar", f"{yer(s)}: {ad} görüntüden iki okumada aynı çıkmadı ve başka bir yerle doğrulanamıyor", s.no)
