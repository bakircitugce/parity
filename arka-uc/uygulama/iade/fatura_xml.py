"""
E-fatura XML'i (UBL-TR) okuyucusu — iade faturası modülü (T-219).

İade faturasına konu olan ASIL faturayı, portalın verdiği XML'den okur. Okunanlar: fatura numarası, tarihi, tipi, senaryosu, para
birimi, kuru; faturayı kesen (satıcı — iade faturasının alıcısı olacak) ve faturanın alıcısı (biz); kalemler (KDV hariç tutar, KDV
oranı, muafiyet kodu); belge düzeyinde vergi kırılımı ve toplamlar. Yalnız XML'in SÖYLEDİĞİ okunur; faturanın iade için "basit
kurala" uyup uymadığına fatura_denetimi.py bakar.

- PDF okunmaz. 🔴 Tuğçe'nin kendi aracı faturayı PDF'ten tahminle okuyordu; kuru faturadaki "Çeviri Kuru"ndan alamayıp Merkez
  Bankası'ndan alıyordu (06.12.2026 incelemesi, iki örnek faturada sınandı) — hata vermeden farklı kur yazıyordu.
- Tutar para.tutar_coz ile, kuruşu kuruşuna (float yok). Kur tutar DEĞİLDİR: yazıldığı gibi (bütün haneleriyle) metin olarak taşınır.
- Kur iki yerde olabilir: `PricingExchangeRate/CalculationRate` alanı ve faturanın notu ("Çeviri Kuru :40.25" — örnek faturalarda
  görülen yazım). İkisi de okunur ve ayrı ayrı taşınır; hangisinin kullanılacağına ve çelişkiye fatura_denetimi.py bakar. Nottan
  yalnız satırın TAMAMI bu kalıptaysa okunur ("Çeviri Kuru : 1 USD = 40,25 TL" gibi yazımdan sayı seçilmez).
- XML dışarıdan gelen belgedir: belge türü bildirimi (DOCTYPE) taşıyan dosya AÇILMAZ (iç içe tanım saldırıları; e-faturada DOCTYPE
  yoktur). Zarf içindeki tek fatura da okunur; birden çok fatura taşıyan dosya reddedilir (hangisi olduğu tahmin edilmez).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree
from xml.parsers import expat

from .. import para

_AA = {"cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
       "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"}
_FATURA = "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice"
KDV = "0015"  # GİB vergi kodu: katma değer vergisi
_TARIH = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_KUR = re.compile(r"\d{1,6}(?:\.\d{1,10})?")
_ORAN = re.compile(r"\d{1,3}(?:\.\d{1,4})?")
_KUR_NOTU = re.compile(r"^\s*[çc]ev[iı]r[iı]\s+kuru\s*:\s*(\d{1,6}(?:[.,]\d{1,10})?)\s*$", re.IGNORECASE | re.MULTILINE)
_KIMLIKLER = (("VKN", re.compile(r"[0-9]{10}")), ("TCKN", re.compile(r"[0-9]{11}")))


class FaturaHatasi(ValueError):
    """Dosya e-fatura olarak okunamadı. kod: xml · dtd · fatura_degil · birden_cok · alan_eksik · deger."""

    def __init__(self, kod: str, mesaj: str) -> None:
        super().__init__(mesaj)
        self.kod = kod


@dataclass(frozen=True)
class Taraf:
    """Faturanın bir tarafı; adres parçaları XML'de yazıldığı gibi (boş olabilir)."""

    kimlik_turu: str  # VKN ya da TCKN
    kimlik: str
    unvan: str
    sokak: str
    bina_adi: str
    bina_no: str
    kapi_no: str
    ilce: str
    sehir: str
    posta_kodu: str
    ulke: str
    vergi_dairesi: str


@dataclass(frozen=True)
class Vergi:
    """Bir vergi satırı (kalemde ya da belge düzeyinde)."""

    tur: str  # GİB vergi kodu; KDV = 0015
    oran: Decimal | None  # yüzde; yazılmamışsa None
    matrah: Decimal | None  # yazılmamışsa None
    tutar: Decimal
    muafiyet_kodu: str


@dataclass(frozen=True)
class Kalem:
    sira: int
    ad: str
    tutar: Decimal  # KDV hariç kalem tutarı (kalem indirimi düşülmüş)
    vergiler: tuple[Vergi, ...]


@dataclass(frozen=True)
class AsilFatura:
    no: str
    tarih: date
    tip: str  # SATIS, ISTISNA, IADE …
    senaryo: str  # TEMELFATURA, TICARIFATURA …
    para_birimi: str
    kur_alani: str  # CalculationRate, yazıldığı gibi; yoksa ""
    kur_alani_kaynak: str  # SourceCurrencyCode; yoksa ""
    kur_alani_hedef: str  # TargetCurrencyCode; yoksa ""
    kur_notlari: tuple[str, ...]  # notlardaki "Çeviri Kuru" değerleri (nokta ondalıkla, yazıldığı haneyle)
    satici: Taraf
    alici: Taraf
    kalemler: tuple[Kalem, ...]
    vergiler: tuple[Vergi, ...]  # belge düzeyindeki vergi kırılımı
    tevkifat_var: bool
    belge_indirimi_var: bool
    matrah: Decimal  # vergiler hariç toplam
    kdv_dahil: Decimal  # vergiler dahil toplam
    yabanci_para_birimleri: tuple[str, ...]  # tutarlarda belge para biriminden farklı yazılmış para birimleri


class _DtdVar(Exception):
    pass


def _dtd_yasak(icerik: bytes) -> None:
    """Belge türü bildirimi (DOCTYPE) ya da varlık tanımı taşıyan XML açılmaz; bozuk XML burada açık hataya döner."""
    ayristirici = expat.ParserCreate()

    def yasak(*_: object) -> None:
        raise _DtdVar

    ayristirici.StartDoctypeDeclHandler = yasak
    ayristirici.EntityDeclHandler = yasak
    try:
        ayristirici.Parse(icerik, True)
    except _DtdVar:
        raise FaturaHatasi("dtd", "XML belge türü bildirimi (DOCTYPE) taşıyor; e-fatura böyle olmaz, dosya açılmadı") from None
    except expat.ExpatError as hata:
        raise FaturaHatasi("xml", f"XML açılamadı (satır {hata.lineno}); dosya yarım inmiş ya da e-fatura XML'i değil") from None


def _metin(dugum: ElementTree.Element, yol: str) -> str:
    bulunan = dugum.find(yol, _AA)
    return (bulunan.text or "").strip() if bulunan is not None else ""


def _zorunlu(dugum: ElementTree.Element, yol: str, ad: str) -> str:
    yazi = _metin(dugum, yol)
    if not yazi:
        raise FaturaHatasi("alan_eksik", f"faturada {ad} yok")
    return yazi


class _Tutarlar:
    """Tutar okuma; belge para biriminden farklı yazılmış para birimlerini toplar (karışık para birimi tahminle çevrilmez)."""

    def __init__(self, para_birimi: str) -> None:
        self.para_birimi = para_birimi
        self.yabanci: set[str] = set()

    def oku(self, dugum: ElementTree.Element, yol: str, ad: str) -> Decimal | None:
        bulunan = dugum.find(yol, _AA)
        if bulunan is None or not (bulunan.text or "").strip():
            return None
        yazilan = (bulunan.get("currencyID") or "").strip().upper()
        if yazilan and para.PARA_BIRIMI_ESLEME.get(yazilan, yazilan) != self.para_birimi:
            self.yabanci.add(yazilan)
        try:
            return para.tutar_coz((bulunan.text or "").strip(), "en")
        except para.TutarHatasi as hata:
            raise FaturaHatasi("deger", f"{ad} okunamadı ({hata.kod})") from None

    def zorunlu(self, dugum: ElementTree.Element, yol: str, ad: str) -> Decimal:
        tutar = self.oku(dugum, yol, ad)
        if tutar is None:
            raise FaturaHatasi("alan_eksik", f"faturada {ad} yok")
        return tutar


def _tarih(yazi: str) -> date:
    eslesme = _TARIH.fullmatch(yazi)
    try:
        if eslesme:
            return date(int(eslesme.group(1)), int(eslesme.group(2)), int(eslesme.group(3)))
    except ValueError:
        pass
    raise FaturaHatasi("deger", "fatura tarihi okunamadı (beklenen yazım 2026-10-12)")


def _taraf(fatura: ElementTree.Element, yol: str, ad: str) -> Taraf:
    parti = fatura.find(f"{yol}/cac:Party", _AA)
    if parti is None:
        raise FaturaHatasi("alan_eksik", f"faturada {ad} bilgisi yok")
    kimlikler = {(k.get("schemeID") or "").strip().upper(): (k.text or "").strip() for k in parti.findall("cac:PartyIdentification/cbc:ID", _AA)}
    for tur, desen in _KIMLIKLER:
        if kimlikler.get(tur):
            if not desen.fullmatch(kimlikler[tur]):
                raise FaturaHatasi("deger", f"{ad} {tur} numarası beklenen uzunlukta değil")
            break
    else:
        raise FaturaHatasi("alan_eksik", f"faturada {ad} VKN / TCKN numarası yok")
    kisi = " ".join(p for p in (_metin(parti, "cac:Person/cbc:FirstName"), _metin(parti, "cac:Person/cbc:FamilyName")) if p)
    adres = "cac:PostalAddress/cbc:"
    return Taraf(kimlik_turu=tur, kimlik=kimlikler[tur], unvan=_metin(parti, "cac:PartyName/cbc:Name") or kisi,
                 sokak=_metin(parti, adres + "StreetName"), bina_adi=_metin(parti, adres + "BuildingName"),
                 bina_no=_metin(parti, adres + "BuildingNumber"), kapi_no=_metin(parti, adres + "Room"),
                 ilce=_metin(parti, adres + "CitySubdivisionName"), sehir=_metin(parti, adres + "CityName"),
                 posta_kodu=_metin(parti, adres + "PostalZone"), ulke=_metin(parti, "cac:PostalAddress/cac:Country/cbc:Name"),
                 vergi_dairesi=_metin(parti, "cac:PartyTaxScheme/cac:TaxScheme/cbc:Name"))


def _vergi(tutarlar: _Tutarlar, alt: ElementTree.Element) -> Vergi:
    oran = _metin(alt, "cbc:Percent")
    if oran and not _ORAN.fullmatch(oran):
        raise FaturaHatasi("deger", "vergi oranı okunamadı")
    return Vergi(tur=_metin(alt, "cac:TaxCategory/cac:TaxScheme/cbc:TaxTypeCode"), oran=Decimal(oran) if oran else None,
                 matrah=tutarlar.oku(alt, "cbc:TaxableAmount", "vergi matrahı"), tutar=tutarlar.zorunlu(alt, "cbc:TaxAmount", "vergi tutarı"),
                 muafiyet_kodu=_metin(alt, "cac:TaxCategory/cbc:TaxExemptionReasonCode"))


def _kalemler(tutarlar: _Tutarlar, fatura: ElementTree.Element) -> tuple[Kalem, ...]:
    return tuple(
        Kalem(sira=sira, ad=_metin(kalem, "cac:Item/cbc:Name"), tutar=tutarlar.zorunlu(kalem, "cbc:LineExtensionAmount", f"{sira}. kalemin tutarı"),
              vergiler=tuple(_vergi(tutarlar, alt) for alt in kalem.findall("cac:TaxTotal/cac:TaxSubtotal", _AA)))
        for sira, kalem in enumerate(fatura.findall("cac:InvoiceLine", _AA), start=1))


def _kur_notlari(fatura: ElementTree.Element) -> tuple[str, ...]:
    """Notlardaki "Çeviri Kuru : …" değerleri, nokta ondalıkla; aynı değer bir kez."""
    bulunan: list[str] = []
    for notu in fatura.findall("cbc:Note", _AA):
        for eslesme in _KUR_NOTU.finditer(notu.text or ""):
            deger = eslesme.group(1).replace(",", ".")
            if deger not in bulunan:
                bulunan.append(deger)
    return tuple(bulunan)


def _fatura_dugumu(icerik: bytes) -> ElementTree.Element:
    _dtd_yasak(icerik)
    try:
        kok = ElementTree.fromstring(icerik)
    except ElementTree.ParseError:
        raise FaturaHatasi("xml", "XML açılamadı; dosya yarım inmiş ya da e-fatura XML'i değil") from None
    faturalar = [kok] if kok.tag == _FATURA else list(kok.iter(_FATURA))
    if not faturalar:
        raise FaturaHatasi("fatura_degil", "dosya e-fatura XML'i değil (UBL fatura bulunamadı)")
    if len(faturalar) > 1:
        raise FaturaHatasi("birden_cok", f"dosyada {len(faturalar)} fatura var; her fatura ayrı dosya olarak yüklenmeli")
    return faturalar[0]


def oku(icerik: bytes) -> AsilFatura:
    """E-fatura XML'ini okur; okunamayan ya da zorunlu alanı eksik dosyada FaturaHatasi (tahminle tamamlanmaz)."""
    fatura = _fatura_dugumu(icerik)
    try:
        para_birimi = para.para_birimi_kodu(_zorunlu(fatura, "cbc:DocumentCurrencyCode", "para birimi"))
    except para.TutarHatasi:
        raise FaturaHatasi("deger", "faturanın para birimi okunamadı") from None
    kur = _metin(fatura, "cac:PricingExchangeRate/cbc:CalculationRate")
    if kur and not _KUR.fullmatch(kur):
        raise FaturaHatasi("deger", "faturadaki kur okunamadı")
    tutarlar = _Tutarlar(para_birimi)
    toplam = fatura.find("cac:LegalMonetaryTotal", _AA)
    if toplam is None:
        raise FaturaHatasi("alan_eksik", "faturada toplamlar bölümü yok")
    indirimler = [tutarlar.oku(i, "cbc:Amount", "belge indirimi") for i in fatura.findall("cac:AllowanceCharge", _AA)]
    return AsilFatura(
        no=_zorunlu(fatura, "cbc:ID", "fatura numarası").upper(),
        tarih=_tarih(_zorunlu(fatura, "cbc:IssueDate", "fatura tarihi")),
        tip=_metin(fatura, "cbc:InvoiceTypeCode").upper(),
        senaryo=_metin(fatura, "cbc:ProfileID").upper(),
        para_birimi=para_birimi,
        kur_alani=kur,
        kur_alani_kaynak=_metin(fatura, "cac:PricingExchangeRate/cbc:SourceCurrencyCode").upper(),
        kur_alani_hedef=_metin(fatura, "cac:PricingExchangeRate/cbc:TargetCurrencyCode").upper(),
        kur_notlari=_kur_notlari(fatura),
        satici=_taraf(fatura, "cac:AccountingSupplierParty", "faturayı kesen"),
        alici=_taraf(fatura, "cac:AccountingCustomerParty", "alıcı"),
        kalemler=_kalemler(tutarlar, fatura),
        vergiler=tuple(_vergi(tutarlar, alt) for alt in fatura.findall("cac:TaxTotal/cac:TaxSubtotal", _AA)),
        tevkifat_var=fatura.find("cac:WithholdingTaxTotal", _AA) is not None,
        belge_indirimi_var=any(i is not None and i != 0 for i in indirimler),
        matrah=tutarlar.zorunlu(toplam, "cbc:TaxExclusiveAmount", "vergiler hariç toplam"),
        kdv_dahil=tutarlar.zorunlu(toplam, "cbc:TaxInclusiveAmount", "vergiler dahil toplam"),
        yabanci_para_birimleri=tuple(sorted(tutarlar.yabanci)),
    )
