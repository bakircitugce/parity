"""
VakıfBank taranmış ekstresinin BAŞLIK alanları (T-117) — vakifbank_ocr.py'nin yardımcısı: "Hesap No", "IBAN", "Tarih Aralığı", "Bakiye",
"Hesap Türü" satırlarından değer; tablo başlığından sütun kenarları. Hepsi görüntüden okunur: OCR yazımı tutmazsa hücre rakam beyaz
listesiyle yeniden okunur, yine tutmazsa OkumaHatasi (tahmin yok). Gerçek taramalarda (25.05 ve 01.06.2026, 13 sayfa) görülen
tuhaflıklar 🔴 ile işaretli. Ayrı dosya: sayfa akışı ve tablo vakifbank_ocr.py'de kalsın (tek sorumluluk, 300 satır sınırı).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .. import iban, para
from . import ocr
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
TUTAR = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})*,\d{2}$")  # Türkçe yazım: 3.456,94
SAYI_PARCASI = re.compile(r"^[-+]?[\d.,]+$")  # rakamlastir sonrası yalnız rakam/ayraç/işaret
_IBAN_PARCA = re.compile(r"^(?:TR\d{2,}|\d{1,8})$")  # dörtlü gruplar; OCR grupları birleştirebilir ya da bölebilir
_HESAP_NO = re.compile(r"^\d{6,}$")
_BITISIK_EK = re.compile(r"^(.*\d.*?)([A-Za-z]{2,3})$")  # 🔴 '3.456,94TL': para birimi sayıya bitişik okunuyor


def tarih(yazi: str) -> date:
    e = TARIH.fullmatch(yazi.strip("-,."))
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 25.05.2026)")


def yer(s: ocr.OcrSatir) -> str:
    return f"sayfa {s.sayfa} satır {s.no}"


def _bolge_oku(resim, parcalar: list[ocr.Sozcuk], karakterler: str) -> str:  # type: ignore[no-untyped-def]
    """Sözcüklerin kapladığı alan (ilkinden sonuncuya, biraz payla) beyaz listeyle tek satır olarak yeniden okunur."""
    return ocr.hucre_oku(resim, parcalar[0].sol - 4, min(w.ust for w in parcalar), parcalar[-1].sag + 4, max(w.ust + w.yuk for w in parcalar), karakterler)


def hesap_no(s: ocr.OcrSatir) -> str:
    """'Hesap No: <no> gg.aa.yyyy SS:DD' → numara (devam sayfasını ilk sayfaya bağlamak için; kimlik olarak taşınmaz, IBAN var).
    Okunamazsa '' — devam sayfası bağlanamayınca açık hata verir."""
    degerler = ocr.etiket_degeri(s, "hesap no")
    if not degerler:
        return ""
    yazi = ocr.rakamlastir(degerler[0].metin)
    return yazi if _HESAP_NO.match(yazi) else ""


def iban_oku(resim, s: ocr.OcrSatir) -> str:  # type: ignore[no-untyped-def]
    """'IBAN : TR.. .... …' — gruplar birleştirilir (O→0, l→1 karışmaları geri), sağlama denetlenir; tutmazsa IBAN bölgesi rakam beyaz
    listesiyle yeniden okunur; yine tutmazsa OKUNAMADI (bir hanesi yanlış IBAN başka hesabın bakiyesini karşılaştırmaya sokmasın)."""
    degerler = ocr.etiket_degeri(s, "iban")
    parcalar: list[ocr.Sozcuk] = []
    for w in degerler:
        if _IBAN_PARCA.match(ocr.rakamlastir(w.metin).upper()) or (not parcalar and w.metin.upper().startswith("TR")):
            parcalar.append(w)
        else:
            break
    if not parcalar:
        raise OkumaHatasi("deger", f"{yer(s)}: IBAN değeri yok")
    yazim = "".join(ocr.rakamlastir(w.metin).upper() for w in parcalar)
    try:
        return iban.dogrula(yazim)
    except iban.IbanHatasi:
        pass
    try:
        return iban.dogrula(_bolge_oku(resim, parcalar, "TR0123456789"))
    except iban.IbanHatasi as hata:
        raise OkumaHatasi("deger", f"{yer(s)}: IBAN okunamadı ({hata.kod}; görüntüden iki okuma da tutmadı)") from None


def donem_oku(resim, s: ocr.OcrSatir) -> tuple[date, date]:  # type: ignore[no-untyped-def]
    """'Tarih Aralığı : gg.aa.yyyy - gg.aa.yyyy' → (başı, sonu). 🔴 ':' yerine '.' okunabiliyor (etiket_degeri atlar). İki tarih çıkmazsa
    değer alanı rakam beyaz listesiyle bütün olarak yeniden okunur; yine çıkmazsa OKUNAMADI."""
    degerler = ocr.etiket_degeri(s, "tarih araligi")
    if not degerler:
        raise OkumaHatasi("tarih", f"{yer(s)}: dönem okunamadı (beklenen 'Tarih Aralığı : 25.05.2026 - 01.06.2026')")
    adaylar = [ocr.rakamlastir(w.metin).replace(",", ".") for w in degerler]
    yazilar = [a for a in adaylar if TARIH.match(a)]
    if len(yazilar) < 2:
        yeniden = ocr.rakamlastir(_bolge_oku(resim, degerler, "0123456789.-"))
        yazilar = [p for p in yeniden.replace(",", ".").split("-") if TARIH.match(p)]
    if len(yazilar) < 2:
        raise OkumaHatasi("tarih", f"{yer(s)}: dönem okunamadı ('{' '.join(adaylar)[:30]}'; beklenen 'Tarih Aralığı : 25.05.2026 - 01.06.2026')")
    return tarih(yazilar[0]), tarih(yazilar[1])


def _para_birimi(yazi: str | None) -> str | None:
    if not yazi:
        return None
    try:
        return para.bilinen_para_birimi(yazi)  # 'TL' → TRY; OCR karışması ('ARE') kabul edilmez
    except para.TutarHatasi:
        return None  # ek bozuk okunmuş ('T1'): çağıran öteki kaynağa bakar; ikisi de yoksa OKUNAMADI der


def bakiye_oku(resim, s: ocr.OcrSatir) -> tuple[Decimal, str | None]:  # type: ignore[no-untyped-def]
    """'… Bakiye : 3.456,94 TL' → (kapanış, para birimi kodu ya da None). 🔴 Para birimi sayıya bitişik okunabiliyor ('94TL'): ek ÖNCE
    ayrılır (rakamlastir 'L'yi 1 yapar). OCR sayıyı bölebilir ('3.456,' '94'): sayı görünümlü ardışık sözcükler birleştirilir; yazım
    tutmazsa hücre rakam beyaz listesiyle yeniden okunur, yine tutmazsa OKUNAMADI."""
    degerler = ocr.etiket_degeri(s, "bakiye")
    if not degerler:
        raise OkumaHatasi("deger", f"{yer(s)}: 'Bakiye :' değeri yok")
    parcalar: list[ocr.Sozcuk] = []
    govdeler: list[str] = []
    ek: str | None = None
    for w in degerler:  # sayı görünümlü ardışık sözcükler; son parçaya bitişik para birimi ('1.456,' '78TL') eki kapatır
        e = _BITISIK_EK.fullmatch(w.metin)
        govde = e.group(1) if e else w.metin
        if not SAYI_PARCASI.match(ocr.rakamlastir(govde)):
            break
        parcalar.append(w)
        govdeler.append(govde)
        if e:
            ek = e.group(2)
            break
    if not parcalar:
        parcalar, govdeler = degerler[:1], [degerler[0].metin]
    yazi = "".join(govdeler)
    if ek is None:
        kalan = degerler[len(parcalar):]
        ek = kalan[0].metin if kalan and kalan[0].metin.isalpha() and 2 <= len(kalan[0].metin) <= 3 else None
    deger = ocr.tutar_dene(ocr.rakamlastir(yazi), TUTAR, "tr")
    if deger is None:
        deger = ocr.tutar_dene(ocr.rakamlastir(_bolge_oku(resim, parcalar, "0123456789.,-")), TUTAR, "tr")
    if deger is None:
        raise OkumaHatasi("tutar", f"{yer(s)}: 'Bakiye' değeri okunamadı ('{yazi[:20]}'; görüntüden iki okuma da tutmadı)")
    return deger, _para_birimi(ek)


def hesap_turu_para_birimi(s: ocr.OcrSatir) -> str | None:
    """'Hesap Türü : VADESİZ TL Rumuz : …' → TRY. 🔴 'VADESİZTL' bitişik okunabiliyor, etiketin önüne gürültü giriyor ('Hesap Türü O:'):
    etiket değil 'vadesiz' sözcüğü aranır; para birimi onun eki ya da sonraki sözcük. Bilinen bir para birimi çıkmazsa None."""
    sozcukler = list(s.sozcukler)
    for i, w in enumerate(sozcukler):
        d = duz_yazi(w.metin)
        if d.startswith("vadesiz"):
            return _para_birimi(d[len("vadesiz"):] or (sozcukler[i + 1].metin if i + 1 < len(sozcukler) else ""))
    return None


@dataclass(frozen=True)
class Sutunlar:
    """Tablo başlığının sayı sütunları: (sol, sağ) kenarlar — sayılar başlığın SAĞ kenarına hizalı (Akbank/Ziraat ile aynı kural, T-52);
    açıklama 'İŞLEM ADI' başlığının sol kenarından başlar."""

    miktar: tuple[int, int]
    bakiye: tuple[int, int]
    aciklama_sol: int

    def sag(self, ad: str) -> int:
        return getattr(self, ad)[1]


def tablo_basligi_mi(duz: str) -> bool:
    """'TARİH SAAT İŞLEM NO MİKTAR BAKİYE İŞLEM ADI' (düz yazım; OCR 'İŞL EM' diye bölebilir, 'İSLEM' yazabilir — başa ve iki sütun adına bakılır)."""
    return duz.startswith("tarih") and "miktar" in duz and "bakiye" in duz


def sutunlar(s: ocr.OcrSatir) -> Sutunlar:
    x: dict[str, tuple[int, int]] = {}
    aciklama_sol = None
    sozcukler = list(s.sozcukler)
    for i, w in enumerate(sozcukler):
        m = duz_yazi(w.metin)
        if m.startswith("miktar") and "miktar" not in x:
            x["miktar"] = (w.sol, w.sag)
        elif m.startswith("bakiye") and "bakiye" not in x:
            x["bakiye"] = (w.sol, w.sag)
            aciklama_sol = sozcukler[i + 1].sol if i + 1 < len(sozcukler) else None
    if "miktar" not in x or "bakiye" not in x or aciklama_sol is None:
        raise OkumaHatasi("baslik", f"{yer(s)}: tablo başlığı çözülemedi ('TARİH SAAT İŞLEM NO MİKTAR BAKİYE İŞLEM ADI' beklenir)")
    return Sutunlar(x["miktar"], x["bakiye"], aciklama_sol)
