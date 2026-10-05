"""
Tablo katmanı — Excel (xlsx) ve CSV dosyasını satır satır hücre değerlerine çevirir; hücreden tutar ve tarih çıkarır.

- Excel: ilk sayfa, salt okunur. Sayı hücresi dosyadaki HAM yazımıyla (sayfanın XML'indeki metin) okunur (excel_ham_sayi).
  Tam kuruş yazımı ("1234.56", "1234.560", "1000000000000000.01") olduğu gibi, büyüklük sınırı yok. Kuruştan öte hane varsa
  ölçüt şudur: Excel'in sayı hücresi tanım gereği çift duyarlıklı ikili sayıdır; yazım yalnız o sayının metnidir. Yazımın
  ikili sayısı, en yakın kuruş tutarının ikili sayısıyla BİREBİR aynıysa hücre o kuruş tutarını taşıyordur — başka hiçbir
  kuruş tutarı o ikili sayıya düşmez (Excel 16'nın 4,35 için yazdığı "4.3499999999999996" böyle okunur; testler/ornekler/excel/).
  Aynı değilse hücre gerçekten başka bir sayı taşıyor demektir ("100.001", "999999999999.9904", =0,1+0,2'nin
  "0.30000000000000004"ü) → açık hata: tutar metin verilmeli ya da hücre kuruşa yuvarlanmalı. 10^13 ve üstünde ondalıklı
  yazımda ikili sayı kuruşu ayırt edemez → açık hata (EXCEL_KESIN_SINIR).
  🔴 GPT incelemesi (27.09.2026, S3/Y4/Z1/Z3): önce hücre float'a çevriliyordu (10^13 üstünde kuruş kayboluyor, kuruştan
  küçük hane sayı olarak geçiyordu); sonra "15 anlamlı hane" yuvarlaması ile "999999999999.9904" gibi gerçek fazla hane
  sessizce ,99 oluyordu; sondaki sıfırlı tam kuruş ("…0.010") reddediliyordu. Ham yazım bulunamazsa (beklenmeyen dosya
  yapısı) eski yol: float → repr, 10^13 ve üstünde açık hata.
- Formülün değeri dosyada kayıtlı değilse (başka bir araçla üretilmiş dosya) hücre boş SANILMAZ: `HESAPLANMAMIS`
  işareti döner, tutar/tarih istenirse açık hata verir (boş bakiye ile karışmasın).
- CSV: UTF-8 (BOM'lu ya da değil) ya da Windows-1254; ayraç satırlardan bulunur (; sekme ,); tırnaklar csv modülüyle.
- Tarih: Excel tarih hücresi, "25.09.2026" ya da "2026-09-25". "05/09/2026" gibi gün/ay sırası belirsiz yazım kabul edilmez.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

from openpyxl import load_workbook

from .. import para
from ..metin import metin_coz
from .teknik_hata import teknik_hata

_TR_TARIH = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
_ISO_TARIH = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


class OkumaHatasi(ValueError):
    """Dosya ya da hücre okunamadı. `kod`: dosya · baslik · tutar · tarih · formul · deger · bakiye_yok (belge kapanış yazmıyor) ·
    vade_gunu (T-Base vadeli listesinde başka güne ait satır). Her kodun iki dilde başlığı aciklama_uyari.OKUMA_HATASI'nda.
    `satir`: hatanın belgedeki satırı, biliniyorsa (T-122: çok hesaplı belgede okunamayan hesabın uyarısı "hangi satır" der); okuyucu
    vermezse None — cümle (`mesaj`) satırı zaten söylüyor olabilir. `kalip`, `degerler`: teknik hatada cümlenin kaynağı (T-102)."""

    def __init__(self, kod: str, mesaj: str, satir: int | None = None, *, kalip: str = "",
                 degerler: Mapping[str, object] | None = None) -> None:
        super().__init__(mesaj)
        self.kod, self.satir, self.kalip, self.degerler = kod, satir, kalip, dict(degerler or {})


class _Hesaplanmamis:
    """Değeri dosyada kayıtlı olmayan formül hücresi (boş hücreden ayrı)."""

    def __repr__(self) -> str:
        return "HESAPLANMAMIS"


HESAPLANMAMIS = _Hesaplanmamis()


class HamSayi:
    """Excel sayı hücresinin dosyadaki ham yazımı ("1234.56"): tutar olarak kesin kurallarla okunur, metin sanılmaz."""

    __slots__ = ("metin",)

    def __init__(self, metin: str) -> None:
        self.metin = metin

    def __str__(self) -> str:
        return self.metin

    def __repr__(self) -> str:
        return f"HamSayi({self.metin!r})"


_XML_ANA = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_XML_ILISKI = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_XML_PAKET_ILISKI = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_HUCRE_ADI = re.compile(r"^([A-Z]+)(\d+)$")


def _sayfa_yollari(arsiv: zipfile.ZipFile) -> list[str]:
    """Çalışma kitabının sayfalarının arşivdeki yolları, kitaptaki sırayla (workbook.xml → ilişkiler); yapı beklenmedikse boş.
    Yalnız çalışma sayfaları (xl/worksheets/…): grafik sayfası openpyxl'in `worksheets` listesinde de yoktur, sıra onunla aynı kalır."""
    try:
        kitap = ElementTree.fromstring(arsiv.read("xl/workbook.xml"))
        iliskiler = ElementTree.fromstring(arsiv.read("xl/_rels/workbook.xml.rels"))
    except (KeyError, ElementTree.ParseError):
        return []
    hedefler = {i.get("Id"): i.get("Target", "") for i in iliskiler.iter(f"{_XML_PAKET_ILISKI}Relationship")}
    yollar = []
    for sayfa in kitap.iter(f"{_XML_ANA}sheet"):
        hedef = hedefler.get(sayfa.get(f"{_XML_ILISKI}id")) or ""
        yol = hedef.lstrip("/") if hedef.startswith("/") else f"xl/{hedef}"
        if hedef and yol.startswith("xl/worksheets/"):
            yollar.append(yol)
    return yollar


def _ilk_sayfa_yolu(arsiv: zipfile.ZipFile) -> str | None:
    """Çalışma kitabının ilk sayfasının arşivdeki yolu (workbook.xml → ilişkiler)."""
    yollar = _sayfa_yollari(arsiv)
    return yollar[0] if yollar else None


def _hucre_konumu(ad: str) -> tuple[int, int] | None:
    e = _HUCRE_ADI.match(ad)
    if not e:
        return None
    sutun = 0
    for harf in e.group(1):
        sutun = sutun * 26 + (ord(harf) - 64)
    return int(e.group(2)), sutun


def _ham_sayilar(icerik: bytes, sira: int = 0) -> dict[tuple[int, int], str]:
    """`sira`. sayfanın (0: ilk) sayı hücrelerinin ham yazımı: {(satır, sütun): "1234.56"}. Yapı beklenmedikse boş sözlük."""
    try:
        with zipfile.ZipFile(io.BytesIO(icerik)) as arsiv:
            yollar = _sayfa_yollari(arsiv)
            if sira >= len(yollar):
                return {}
            veri = arsiv.read(yollar[sira])
    except (zipfile.BadZipFile, KeyError):
        return {}
    ham: dict[tuple[int, int], str] = {}
    try:
        for _, oge in ElementTree.iterparse(io.BytesIO(veri)):
            if oge.tag == f"{_XML_ANA}c":
                konum = _hucre_konumu(oge.get("r", ""))
                deger = oge.find(f"{_XML_ANA}v")
                if oge.get("t", "n") == "n" and konum and deger is not None and deger.text:
                    ham[konum] = deger.text.strip()
                oge.clear()
    except ElementTree.ParseError:
        return {}
    return ham


def satirlari_oku(icerik: bytes, bicim: str) -> list[list[object]]:
    """Dosyanın satırları (her satır hücre değerleri listesi). Açılamazsa OkumaHatasi("dosya")."""
    if bicim == "xlsx":
        return _excel_satirlari(icerik)
    if bicim == "xls":  # eski Excel (BIFF): T-Base dışa aktarımı, İş Bankası hesap özeti (T-30)
        from .eski_excel import satirlar as _xls_satirlari  # noqa: PLC0415 — döngüsel içe aktarma (eski_excel OkumaHatasi'nı buradan alır)

        return _xls_satirlari(icerik)
    if bicim in ("csv", "txt"):
        metin = metin_coz(icerik)
        if metin is None:
            raise OkumaHatasi("dosya", "metin dosyası çözülemedi (UTF-8 ya da Windows-1254 değil)")
        return _csv_satirlari(metin)
    raise OkumaHatasi("dosya", f"bu okuyucu {bicim} biçimini okumaz")


def _excel_satirlari(icerik: bytes) -> list[list[object]]:
    return _excel_sayfalari(icerik, hepsi=False)[0]


def sayfalari_oku(icerik: bytes, bicim: str) -> list[list[list[object]]]:
    """Dosyanın bütün sayfalarının satırları: Excel'de (xlsx) her sayfa ayrı, kitaptaki sırayla; öteki biçimler tek sayfa.
    🔴 T-151 (28.02.2026, İş Bankası "HESAP ÖZETİ" Excel'i): her sayfa bir hesaptı; yalnız ilk sayfa okunduğu için ikinci hesap
    sessizce okunmadan kalıyordu. Çok sayfalı okuyucu (ekstre.okuma_sonucu) sonraki sayfaları buradan alır."""
    if bicim == "xlsx":
        return _excel_sayfalari(icerik, hepsi=True)
    return [satirlari_oku(icerik, bicim)]


def _excel_sayfalari(icerik: bytes, hepsi: bool) -> list[list[list[object]]]:
    """Excel sayfalarının satırları; `hepsi` değilse yalnız ilk sayfa (tek elemanlı liste). openpyxl'in açamadığı sade
    SpreadsheetML'de (Ziraat, T-52) yalnız ilk sayfa."""
    try:
        degerler = load_workbook(io.BytesIO(icerik), read_only=True, data_only=True)
        formuller = load_workbook(io.BytesIO(icerik), read_only=True, data_only=False)
    except Exception as hata:  # bozuk ya da Excel olmayan dosya — ya da openpyxl'in açamadığı sade bir SpreadsheetML (Ziraat, T-52)
        yalin = _yalin_xlsx_satirlari(icerik)
        if yalin is None:
            raise teknik_hata("xlsx_acilamadi", hata) from None  # T-102: istisnanın adı günlükte, cümlede değil
        return [yalin]
    try:
        sayfalar = []
        for sira, (deger_sayfasi, formul_sayfasi) in enumerate(zip(degerler.worksheets, formuller.worksheets)):
            if sira > 0 and not hepsi:
                break
            ham = _ham_sayilar(icerik, sira)
            satirlar = []
            for satir_no, (deger_satiri, formul_satiri) in enumerate(zip(deger_sayfasi.iter_rows(values_only=True),
                                                                       formul_sayfasi.iter_rows(values_only=True)), start=1):
                satir: list[object] = []
                for sutun_no, (d, f) in enumerate(zip(deger_satiri, formul_satiri), start=1):
                    if d is None and isinstance(f, str) and f.startswith("="):
                        satir.append(HESAPLANMAMIS)
                    elif isinstance(d, (int, float)) and not isinstance(d, bool) and (satir_no, sutun_no) in ham:
                        satir.append(HamSayi(ham[(satir_no, sutun_no)]))  # float'a değil, dosyadaki yazıma bakılır
                    else:
                        satir.append(d)
                satirlar.append(satir)
            sayfalar.append(satirlar)
        return sayfalar or [[]]
    finally:
        degerler.close()
        formuller.close()


def _yalin_xlsx_satirlari(icerik: bytes) -> list[list[object]] | None:
    """openpyxl'in açamadığı sade SpreadsheetML (Ziraat'in e-posta eki: stil tablosu eksik, satır/hücre adresi yok): ilk sayfanın
    hücreleri doğrudan XML'den. Metin (t="str", inlineStr, paylaşılan dize), sayı (ham yazım → HamSayi), boş hücre None. Yapı
    çözülemezse None (çağıran açık hata verir)."""
    try:
        with zipfile.ZipFile(io.BytesIO(icerik)) as arsiv:
            yol = _ilk_sayfa_yolu(arsiv) or next((a for a in arsiv.namelist() if a.startswith("xl/worksheets/sheet") and a.endswith(".xml")), None)
            if yol is None:
                return None
            sayfa = ElementTree.fromstring(arsiv.read(yol))
            dizeler: list[str] = []
            if "xl/sharedStrings.xml" in arsiv.namelist():
                dizeler = ["".join(t.text or "" for t in si.iter(f"{_XML_ANA}t")) for si in ElementTree.fromstring(arsiv.read("xl/sharedStrings.xml")).iter(f"{_XML_ANA}si")]
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        return None
    satirlar: list[list[object]] = []
    for satir in sayfa.iter(f"{_XML_ANA}row"):
        satir_no = int(satir.get("r")) if satir.get("r", "").isdigit() else len(satirlar) + 1
        while len(satirlar) < satir_no - 1:
            satirlar.append([])
        hucreler: list[object] = []
        for hucre in satir.findall(f"{_XML_ANA}c"):
            yer = _hucre_konumu(hucre.get("r", ""))
            if yer is not None:
                while len(hucreler) < yer[1] - 1:
                    hucreler.append(None)
            tur = hucre.get("t", "n")
            v = hucre.find(f"{_XML_ANA}v")
            if tur == "inlineStr":
                deger: object = "".join(t.text or "" for t in hucre.iter(f"{_XML_ANA}t"))
            elif v is None or v.text is None:
                deger = None
            elif tur == "s":
                deger = dizeler[int(v.text)] if v.text.isdigit() and int(v.text) < len(dizeler) else None
            elif tur == "n":
                deger = HamSayi(v.text.strip())
            elif tur == "b":
                deger = v.text.strip() == "1"
            else:  # "str" (formül sonucu metin) ve ötekiler
                deger = v.text
            hucreler.append(deger)
        satirlar.append(hucreler)
    return satirlar


def _csv_satirlari(metin: str) -> list[list[object]]:
    dolu = [s for s in metin.splitlines() if s.strip()][:50]
    # sekme güçlü kanıttır: e-posta gövdesinden çevrilen metinde tablo satırları sekmeli, öteki satırlar (uyarı, selamlama, dipnot)
    # sekmesiz ve çoğunlukta olabilir (Garanti .eml, T-52); öteki ayraçlar için çoğunluk kuralı
    if sum(1 for s in dolu if "\t" in s) >= 2:
        ayrac = "\t"
    else:
        ayrac = next((a for a in (";", ",") if sum(1 for s in dolu if a in s) >= max(1, len(dolu) // 2)), ";")
    try:
        return [list(satir) for satir in csv.reader(io.StringIO(metin), delimiter=ayrac)]
    except csv.Error as hata:  # ör. tek satırlık dev metin: alan sınırı aşıldı — tablo değil, açık hata (500 değil)
        raise teknik_hata("csv_tablo_degil", hata) from None  # T-102: ayrıştırıcının İngilizce iletisi günlükte


def bos_mu(deger: object) -> bool:
    return deger is None or (isinstance(deger, str) and not deger.strip())


def etiket_yazimi(yazi: str) -> str:
    """Etiket ve kolon adı karşılaştırma yazımı: i/ı/İ/I farkı yok, küçük harf, sondaki iki nokta ve fazla boşluk yok
    (etiketli ve İş Bankası okuyucuları aynı kuralla karşılaştırır)."""
    for harf in ("İ", "I", "ı"):
        yazi = yazi.replace(harf, "i")
    return " ".join(yazi.casefold().rstrip(":").split())


def metin(deger: object) -> str:
    """Hücrenin yazısı (başlık ve etiket karşılaştırması için); boş → ""."""
    if bos_mu(deger) or deger is HESAPLANMAMIS:
        return ""
    return str(deger).strip()  # HamSayi: ham yazımı


# Ondalıklı sayı hücresinin kuruşu bu sınırın altında kayıpsızdır (2^45 ≈ 3,5·10^13'e kadar çift duyarlıklı sayının
# adımı 0,004'ten küçüktür); üstünde bir kuruş farklı iki sayı aynı çıkabilir.
EXCEL_KESIN_SINIR = 10_000_000_000_000  # 10^13


_KURUS = Decimal("0.01")


def excel_ham_sayi(metin: str) -> Decimal:
    """Sayı hücresinin dosyadaki ham yazımı → kuruş kesinliğinde Decimal.
    Tam kuruş yazımı olduğu gibi (sondaki sıfırlar önemsiz, büyüklük sınırı yok — GPT Z3). Kuruştan öte hane varsa: yazımın
    ikili (çift duyarlıklı) sayısı en yakın kuruş tutarının ikili sayısıyla birebir aynıysa o tutar okunur — hücre zaten o
    sayıdır, yazım Excel'in 17 haneli metnidir; aynı değilse hücre başka bir sayı taşıyor demektir, açık hata (GPT Z1).
    10^13 ve üstünde ondalıklı yazımda ikili sayı kuruşu ayırt edemez, açık hata."""
    try:
        ham = Decimal(metin)
        kurus = ham.quantize(_KURUS) if ham.is_finite() else None
    except InvalidOperation:
        raise OkumaHatasi("tutar", f"sayı hücresinin yazımı okunamadı: '{metin[:30]}'") from None
    if kurus is None:
        raise OkumaHatasi("tutar", "sayı hücresi sonsuz ya da sayı değil")
    if kurus == ham:  # tam kuruş: "1234.56", "1234.560", "1000000000000000.010" — dosyanın yazdığı kesin değer
        return para.tutar_coz(format(kurus, "f"), "en")
    if abs(ham) >= EXCEL_KESIN_SINIR:
        raise OkumaHatasi("tutar", f"sayı hücresi {EXCEL_KESIN_SINIR:,} ve üstünde, kuruştan küçük hane var; Excel bu "
                                   "büyüklükte kuruşu kesin tutamaz, tutar metin olarak verilmeli")
    if float(kurus) != float(ham):  # hücrenin ikili sayısı hiçbir kuruş tutarının sayısı değil: gerçek fazla hane
        raise OkumaHatasi("tutar", f"sayı hücresinde kuruştan küçük hane var ('{metin[:30]}'); tutar metin olarak verilmeli "
                                   "ya da hücre kuruşa yuvarlanmalı")
    return para.tutar_coz(format(kurus, "f"), "en")  # "4.3499999999999996" → 4,35: Excel'in kendi yazımı


def excel_sayisi(deger: float) -> Decimal:
    """Excel'in float hücresi → Decimal, hesap yapmadan (repr: en kısa geri dönüşlü yazım). Kuruştan küçükse hata;
    kesinliği kanıtlanamayacak kadar büyükse (≥ 10^13) hata (sessiz kuruş kaybı olmasın)."""
    if abs(deger) >= EXCEL_KESIN_SINIR:
        raise OkumaHatasi("tutar", f"sayı hücresi {EXCEL_KESIN_SINIR:,} ve üstünde; Excel kuruşu kesin tutamaz, "
                                   "tutar metin olarak verilmeli")
    return para.tutar_coz(repr(deger), "en")


def tutar_bicimi_sec(degerler: Iterable[object]) -> str:
    """Metin tutarların yazımı (tr/en), belgenin tek anlamlı değerlerinden. Çelişirse ya da hiç ipucu yoksa
    (ör. yalnız "1.234" gibi değerler) açık hata; tek tek tahmin edilmez."""
    oylar = set()
    for deger in degerler:
        if not isinstance(deger, str) or not deger.strip():  # HamSayi metin değildir: yazım oylamasına girmez
            continue
        try:
            para.tutar_coz(deger)
        except para.TutarHatasi:
            continue
        yazi = deger.strip()
        son = max(yazi.rfind("."), yazi.rfind(","))
        if son >= 0 and len(yazi) - son - 1 in (1, 2):  # ondalık ayracı tek anlamlı
            oylar.add("tr" if yazi[son] == "," else "en")
        elif yazi.count(".") > 1 or yazi.count(",") > 1:  # tekrarlayan binlik ayracı
            oylar.add("tr" if "." in yazi and "," not in yazi else "en" if "," in yazi and "." not in yazi else "")
    oylar.discard("")
    if len(oylar) > 1:
        raise OkumaHatasi("tutar", "belgede hem Türkçe hem İngilizce tutar yazımı var")
    return oylar.pop() if oylar else "belirsiz"


def tutar_hucresi(deger: object, bicim: str) -> Decimal | None:
    """Hücreden tutar: boş → None (BAKİYE BOŞ, sıfır değil); sayı hücresi kesin çevrilir; metin `bicim`le (tr/en)."""
    if deger is HESAPLANMAMIS:
        raise OkumaHatasi("formul", "formülün değeri dosyada kayıtlı değil")
    if bos_mu(deger):
        return None
    try:
        if isinstance(deger, bool):
            raise OkumaHatasi("tutar", "tutar yerine doğru/yanlış değeri var")
        if isinstance(deger, HamSayi):
            return excel_ham_sayi(deger.metin)  # dosyadaki yazım, Excel kesinliğiyle (GPT S3, Y4)
        if isinstance(deger, int):
            return para.tutar_coz(str(deger), "en")
        if isinstance(deger, float):
            return excel_sayisi(deger)
        if isinstance(deger, str):
            return para.tutar_coz(deger, None if bicim == "belirsiz" else bicim)  # type: ignore[arg-type]
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): {hata}") from None
    raise teknik_hata("tutar_tarih_saat" if isinstance(deger, date | time | timedelta) else "tutar_turu_bilinmiyor", kod="tutar",
                      ayrinti=f"hücrenin türü {type(deger).__name__}")  # T-102: Python'un tür adı günlükte, cümlede değil


def tarih_hucresi(deger: object) -> date:
    """Hücreden tarih: Excel tarihi, "25.09.2026" ya da "2026-09-25"; başka her yazım hata."""
    if deger is HESAPLANMAMIS:
        raise OkumaHatasi("formul", "formülün değeri dosyada kayıtlı değil")
    if isinstance(deger, datetime):
        return deger.date()
    if isinstance(deger, date):
        return deger
    yazi = metin(deger)
    for desen, sira in ((_TR_TARIH, (3, 2, 1)), (_ISO_TARIH, (1, 2, 3))):
        eslesme = desen.fullmatch(yazi)
        if eslesme:
            try:
                return date(*(int(eslesme.group(i)) for i in sira))
            except ValueError:
                break
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:30]}' (beklenen 25.09.2026 ya da 2026-09-25)")
