"""
T-Base raporu okuyucusu (T-11, T-30, T-116) — her satırdan şirket, banka, şube, IBAN, tarih, para birimi, SAP kapanış, T-Base
kapanış ve varsa SAP açılış, T-Base açılış (Begin Amount).

İki düzen okunur (sürümlü okuyucu; eski örnekler ve kanıt paketleri yeniden üretilebilsin):
- **Düz düzen:** tek başlık satırı (Company · Bank · IBAN · Currency · Date · SAP End Amount · T-Base End Amount; isteğe bağlı
  SAP Begin Amount · T-Base Begin Amount). Kolonlar ADLARINDAN bulunur, sırası değişse de okunur, fazla kolon yok sayılır.
- **T-Base "Export to Excel" düzeni (gerçek, docs/gercek-akis.md):** grup satırı (Bank Info · TBASE · SAP · BANK), altında
  kolon satırı `# | Bank | Branch | Currency | Account No | SAP Account No | Begin Amount | End Amount | Begin Amount |
  End Amount | Comment | Bank Amounts`. "End Amount" da "Begin Amount" da iki kez geçer: hangisinin T-Base, hangisinin SAP
  olduğu ÜSTÜNDEKİ grup başlığından bulunur (sırayla değil). Bütün hücreler metin ("184,207.35", "-4,317.83", "TL", IBAN
  boşluklu); "TL" → TRY. Şirket ve tarih kolonu YOKTUR: tarih dosya adının başındaki ggaayyyy'den (05082026…) ya da raporun
  yüklendiği günden alınır; ikisi de varsa ve uyuşmuyorsa açık hata (yanlış güne yüklenmiş rapor sessizce kabul edilmez); ikisi
  de yoksa açık hata. Şirket ayrımı hesap listesinden (T-36).
- Açılış (Begin Amount) tutarları isteğe bağlıdır (T-116: standart Excel'in "Daily Transactions" sayfasındaki TBASE Begin /
  SAP Begin sütunları buradan dolar): kolon yoksa None, rapor yine okunur; açılış karşılaştırmaya girmez.
- Boş bakiye hücresi None'dur (BAKİYE BOŞ); sıfır sayılmaz. Metin tutarların yazımı (TR/EN) belgenin tek anlamlı
  değerlerinden bulunur; bulunamazsa belirsiz değerler satır hatası olur, tahmin edilmez.
- Okunamayan satır (bozuk IBAN, tarih, tutar) raporun tamamını düşürmez: satır numarası ve nedeniyle `hatalar`a yazılır.
- Aynı anlama gelen birden çok kolon varsa hepsi okunur; bir satırda değerleri çelişirse o satır okunamaz (GPT S1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .. import iban, para
from .tablo import OkumaHatasi, bos_mu, metin, satirlari_oku, tarih_hucresi, tutar_bicimi_sec, tutar_hucresi

_BASLIK_ARAMA = 20
# Kolon adı → alan (adlar küçük harfe çevrilip boşluk, tire, alt çizgi, nokta atılarak karşılaştırılır)
KOLONLAR = {
    "sirket": {"company", "companycode", "sirket", "şirket"},
    "banka": {"bank", "bankname", "bankfullname", "banka"},
    "sube": {"branch", "branchname", "sube", "şube"},
    "iban": {"iban", "accountno", "accountnumber", "hesapno"},
    "sap_hesap_no": {"sapaccountno", "saphesapno"},
    "tarih": {"date", "tarih", "reportdate"},
    "para_birimi": {"currency", "ccy", "cur", "parabirimi", "döviz", "doviz"},
    "sap": {"sapendamount", "sapend", "sapkapanis", "sapkapanış"},
    "tbase": {"tbaseendamount", "tbaseend", "tbasekapanis", "tbasekapanış"},
    "sap_acilis": {"sapbeginamount", "sapbegin", "sapacilis", "sapaçılış"},  # T-116: isteğe bağlı açılışlar
    "tbase_acilis": {"tbasebeginamount", "tbasebegin", "tbaseacilis", "tbaseaçılış"},
}
ZORUNLU = ("iban", "para_birimi", "sap", "tbase")  # tarih: kolon yoksa dosya adından ya da günden; açılışlar isteğe bağlı
_TUTAR_ALANLARI = ("sap", "tbase", "sap_acilis", "tbase_acilis")  # dışa aktarım düzeninde grup başlığından çözülen alanlar
_GRUP_ADLARI = {"tbase": "tbase", "sap": "sap"}
_GRUP_KOLONLARI = {"endamount": "", "beginamount": "_acilis"}  # grup adı + ek → alan: tbase · sap · tbase_acilis · sap_acilis
_AD_TARIHI = re.compile(r"^(\d{2})(\d{2})(\d{4})\b")  # 05082026 Daily Bank Reconcilation.xls


@dataclass(frozen=True)
class RaporSatiri:
    satir_no: int
    sirket: str
    banka: str
    iban: str
    tarih: date
    para_birimi: str
    sap: Decimal | None  # None = hücre boş (BAKİYE BOŞ)
    tbase: Decimal | None
    sube: str = ""
    sap_hesap_no: str = ""
    tbase_acilis: Decimal | None = None  # T-116: dökümün Begin Amount'u; kolon ya da hücre yoksa None (sıfır değil)
    sap_acilis: Decimal | None = None


@dataclass(frozen=True)
class SatirHatasi:
    satir_no: int
    neden: str
    kod: str = ""  # okuyucunun hata kodu (tutar, tarih, deger…): ekran başlığı kendi dilinde buradan kurar


@dataclass(frozen=True)
class RaporOkumasi:
    satirlar: tuple[RaporSatiri, ...]
    hatalar: tuple[SatirHatasi, ...]
    tutar_bicimi: str  # tr · en · belirsiz (yalnız sayı hücresi ya da ayraçsız tutarlar)


def _kolon_adi(deger: object) -> str:
    return "".join(ch for ch in metin(deger).casefold() if ch not in " -_.")


def _duz_baslik(satir: list[object]) -> dict[str, tuple[int, ...]]:
    yerler: dict[str, tuple[int, ...]] = {}
    for kolon, deger in enumerate(satir):
        ad = _kolon_adi(deger)
        for alan, adlar in KOLONLAR.items():
            if ad in adlar:
                yerler[alan] = yerler.get(alan, ()) + (kolon,)
    return yerler


def _disa_aktarim_basligi(satirlar: list[list[object]]) -> tuple[int, dict[str, tuple[int, ...]]] | None:
    """T-Base dışa aktarım düzeni: "End Amount" iki kez geçen kolon satırı + üstünde TBASE ve SAP grup satırı.
    "End Amount" gibi "Begin Amount" da üstteki gruba göre çözülür (tbase_acilis / sap_acilis); açılış kolonu yoksa alan yok."""
    for sira in range(1, min(len(satirlar), _BASLIK_ARAMA)):
        adlar = [_kolon_adi(d) for d in satirlar[sira]]
        if adlar.count("endamount") < 2:
            continue
        gruplar: dict[int, str] = {}
        for ust in range(sira - 1, -1, -1):
            gruplar = {k: _GRUP_ADLARI[_kolon_adi(d)] for k, d in enumerate(satirlar[ust]) if _kolon_adi(d) in _GRUP_ADLARI}
            if set(gruplar.values()) == {"tbase", "sap"}:
                break
        else:
            continue
        yerler = {alan: yer for alan, yer in _duz_baslik(satirlar[sira]).items() if alan not in _TUTAR_ALANLARI}
        for kolon, ad in enumerate(adlar):
            ek = _GRUP_KOLONLARI.get(ad)
            if ek is None:
                continue
            grup = max((g for g in gruplar if g <= kolon), default=None)
            if grup is not None:
                alan = gruplar[grup] + ek
                yerler[alan] = yerler.get(alan, ()) + (kolon,)
        if all(alan in yerler for alan in ZORUNLU):
            return sira, yerler
    return None


def basliklari_bul(satirlar: list[list[object]]) -> tuple[int, dict[str, tuple[int, ...]]]:
    """Başlık satırının sırası ve alan → o anlamdaki kolonların yerleri (birden çok olabilir). Yoksa OkumaHatasi("baslik")."""
    for sira, satir in enumerate(satirlar[:_BASLIK_ARAMA]):
        yerler = _duz_baslik(satir)
        if all(alan in yerler for alan in ZORUNLU):
            return sira, yerler
    bulunan = _disa_aktarim_basligi(satirlar)
    if bulunan is not None:
        return bulunan
    raise OkumaHatasi("baslik", "T-Base raporu başlığı bulunamadı (IBAN/Account No, Currency, SAP End Amount, T-Base End Amount "
                                "ya da TBASE/SAP grup başlıklı End Amount kolonları)")


def rapor_gibi_mi(satirlar: list[list[object]]) -> bool:
    """Bir satırda SAP ve T-Base kapanış kolonlarının adları geçiyor mu (ya da dışa aktarım düzeni)? Zorunlu kolonu eksik
    "rapor" da rapor sayılır ki okuyucu neyin eksik olduğunu açıkça söylesin — tanıma ve okuma aynı kolon adlarını kullanır."""
    for satir in satirlar[:_BASLIK_ARAMA]:
        adlar = {_kolon_adi(deger) for deger in satir}
        if adlar & KOLONLAR["sap"] and adlar & KOLONLAR["tbase"]:
            return True
    return _disa_aktarim_basligi(satirlar) is not None


def _hucreler(satir: list[object], yerler: dict[str, tuple[int, ...]], alan: str) -> list[object]:
    return [satir[k] if k < len(satir) else None for k in yerler.get(alan, ())]


def _tek(satir: list[object], yerler: dict[str, tuple[int, ...]], alan: str, cevir):  # type: ignore[no-untyped-def]
    """Alanın değeri; aynı anlamdaki kolonlar çelişiyorsa satır hatası (ilk kolon sessizce alınmaz)."""
    hucreler = _hucreler(satir, yerler, alan)
    if not hucreler:
        return cevir(None)
    degerler = [cevir(h) for h in hucreler]
    if len({str(v) for v in degerler}) > 1:
        raise OkumaHatasi("deger", f"'{alan}' için aynı anlamda {len(hucreler)} kolon var ve değerleri çelişiyor: "
                                   + ", ".join("boş" if v is None else str(v) for v in degerler))
    return degerler[0]


def _satir_oku(satir: list[object], yerler: dict[str, tuple[int, ...]], satir_no: int, tutar_bicimi: str,
               varsayilan_tarih: date | None) -> RaporSatiri:
    try:
        hesap = iban.dogrula(_tek(satir, yerler, "iban", metin))
    except iban.IbanHatasi as hata:
        raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
    try:
        para_birimi = para.para_birimi_kodu(_tek(satir, yerler, "para_birimi", lambda h: metin(h).upper()))  # "TL" → TRY (para.py, tek kaynak)
    except para.TutarHatasi as hata:
        raise OkumaHatasi("deger", str(hata)) from None
    if "tarih" in yerler:
        tarih = _tek(satir, yerler, "tarih", tarih_hucresi)
    elif varsayilan_tarih is not None:
        tarih = varsayilan_tarih
    else:
        raise OkumaHatasi("tarih", "raporda tarih kolonu yok; dosya adı ggaayyyy ile başlamalı ya da rapor bir güne yüklenmeli")
    tutar = lambda h: tutar_hucresi(h, tutar_bicimi)  # noqa: E731
    return RaporSatiri(satir_no, _tek(satir, yerler, "sirket", metin), _tek(satir, yerler, "banka", metin), hesap, tarih,
                       para_birimi, _tek(satir, yerler, "sap", tutar), _tek(satir, yerler, "tbase", tutar),
                       sube=_tek(satir, yerler, "sube", metin), sap_hesap_no=_tek(satir, yerler, "sap_hesap_no", metin),
                       tbase_acilis=_tek(satir, yerler, "tbase_acilis", tutar), sap_acilis=_tek(satir, yerler, "sap_acilis", tutar))


def addan_tarih(ad: str) -> date | None:
    """Dosya adının başındaki ggaayyyy (T-Base dışa aktarımı: "05082026 Daily Bank Reconcilation.xls"); yoksa None."""
    e = _AD_TARIHI.match(ad.strip())
    if not e:
        return None
    try:
        return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
    except ValueError:
        return None


def baglam_tarihi(ad: str, gun: date | None) -> date | None:
    """Tarih kolonu olmayan rapor için tarih: dosya adı ve yüklenen gün; ikisi de varsa uyuşmalı (yoksa OkumaHatasi("tarih"))."""
    dosya = addan_tarih(ad)
    if dosya and gun and dosya != gun:
        raise OkumaHatasi("tarih", f"dosya adındaki tarih ({dosya:%d.%m.%Y}) raporun yüklendiği günle ({gun:%d.%m.%Y}) uyuşmuyor; "
                                   "rapor doğru güne yüklenmeli")
    return dosya or gun


def oku(icerik: bytes, bicim: str, *, ad: str = "", gun: date | None = None) -> RaporOkumasi:
    """Raporu okur. Dosya açılamaz, başlık yoksa ya da tarih bulunamazsa OkumaHatasi; satır hataları sonuçta listelenir.
    `ad` (dosya adı) ve `gun` (yüklendiği gün) tarih kolonu olmayan dışa aktarım düzeni içindir."""
    satirlar = satirlari_oku(icerik, bicim)
    baslik, yerler = basliklari_bul(satirlar)
    varsayilan = None if "tarih" in yerler else baglam_tarihi(ad, gun)
    govde = [(sira + 1, s) for sira, s in enumerate(satirlar) if sira > baslik and not all(bos_mu(h) for h in s)]
    tutar_bicimi = tutar_bicimi_sec(h for _, s in govde for alan in _TUTAR_ALANLARI for h in _hucreler(s, yerler, alan))
    okunan: list[RaporSatiri] = []
    hatalar: list[SatirHatasi] = []
    for satir_no, satir in govde:
        try:
            okunan.append(_satir_oku(satir, yerler, satir_no, tutar_bicimi, varsayilan))
        except OkumaHatasi as hata:
            hatalar.append(SatirHatasi(satir_no, str(hata), hata.kod))
    return RaporOkumasi(tuple(okunan), tuple(hatalar), tutar_bicimi)
