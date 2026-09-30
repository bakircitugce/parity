"""
T-Base vadeli mevduat listesi okuyucusu (T-42a) — "<ggaayyyy> INVESTMENT.xls": T-Base "Investment List", süzgeç Mature Date = gün.

Gerçek dosya (03–07.08, beşi de aynı düzen): tek sayfa, adı "<ggaayyyy> INVESTMENT"; 1. satır 16 kolon: Active · Bank · Account No ·
Currency · Type · Transaction Date · Value Date · Amount · Mature Date · Interest Rate · Interest · Withholding Tax · Other Tax ·
Fund · Net Gain · Return Amount. Bir satır = bir mevduat; mevduatın kendi numarası yoktur, Account No bağlı olduğu vadesiz
hesabın IBAN'ıdır. Hücreler metin; ortak yazım kuralları (tarih, tutar, IBAN, listenin günü) tbase_liste.py'de.

Bu dosya yalnız OKUR, karar vermez (T-Base'in kendi hesabı tutuyor mu, bankada dönüş girişi var mı: karşılaştırma motorunun işi).
Emin olunmayan satır insana düşer — sessizce alınmaz, sessizce de düşmez (`hatalar`):
- Tanıma (`gibi_mi`): vadeliye özgü kolonların HEPSİ (Mature Date, Return Amount, Withholding Tax, Net Gain, Interest Rate) ile
  Account No, Amount, Currency aynı başlık satırında. Tek tek bu adlar İngilizce banka Excel'lerinde de geçer; hepsi birden
  yalnız bu listede. 🔴 Tuğçe'nin çalışma kitabının "Investment (Vadeli)" sayfasında da bütün bu başlıklar var (T-Base verisi
  yapıştırılmış + KONTROL / Check sütunları) ve kitabın sayfa sırası günden güne değişiyor (05.08'de ilk sayfa "Daily
  Transactions" idi, gerçek veri denetimi 30.09): o sayfa bir gün ilk sırada gelir ya da ayrı dosyaya kopyalanırsa T-Base listesi
  SANILMAMALI → kontrol sütunlu başlık liste değildir; okunmak istenirse nedeni açıkça söylenir.
- Başlık var, satır yok → geçerli okuma, 0 satır ("bugün vadesi gelen mevduat yok"). "Liste hiç yüklenmedi" ile karışmaması çağıranın işi.
- Mature Date ≠ listenin günü → satır hatası `vade_gunu` (başka güne ait mevduat: süzgeç yanlış ya da süzgeçsiz dışa aktarım).
- Dosya adı / sayfa adı tarihi ≠ yüklendiği gün → dosyanın tamamı açık hata (`tarih`); günü hiç bilinmeyen liste de öyle.
- Anapara ≤ 0, faiz < 0, valör vade gününde ya da sonrasında, okunamayan tarih / tutar / IBAN / para birimi, boş zorunlu tutar →
  satır hatası; dosyanın öteki satırları okunur.
- Gün/ay sırası: "08/05/2026" diye (ay/gün) yazılmış 5 Ağustos 8 Mayıs okunur → vade ≠ gün → satır hatası; "08/13/2026" geçersiz
  tarih. Dosya adındaki ggaayyyy de aynı sırayla okunur; ikisi yüklenen günle uyuşmak zorunda, karışma sessiz kalmaz.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TypeVar

from ..para import duz_yaz
from . import tbase_liste as liste
from .tablo import OkumaHatasi, metin, satirlari_oku, tutar_bicimi_sec
from .tbase import SatirHatasi

KOLONLAR = {  # alan → T-Base'in başlık yazısı (gerçek dosyadaki sırayla)
    "aktif_metni": "Active", "banka": "Bank", "iban": "Account No", "para_birimi": "Currency", "tur_metni": "Type",
    "islem_tarihi": "Transaction Date", "valor_tarihi": "Value Date", "anapara": "Amount", "vade_tarihi": "Mature Date",
    "faiz_orani": "Interest Rate", "faiz": "Interest", "stopaj": "Withholding Tax", "diger_vergi": "Other Tax", "fon": "Fund",
    "net_kazanc": "Net Gain", "donus_tutari": "Return Amount",
}
IMZA = ("vade_tarihi", "donus_tutari", "stopaj", "net_kazanc", "faiz_orani", "iban", "anapara", "para_birimi")
TUTARLAR = ("anapara", "faiz", "stopaj", "diger_vergi", "fon", "net_kazanc", "donus_tutari")
ZORUNLU = IMZA + ("islem_tarihi", "valor_tarihi", "faiz", "diger_vergi", "fon")  # Bank, Type, Active yalnız gösterim: yoksa boş
CALISMA_SAYFASI_KOLONLARI = frozenset({"kontrol", "check"})  # Tuğçe'nin sayfası: T "KONTROL", X ve Z "Check" (karşılaştırma yazımı)
_T = TypeVar("_T")


@dataclass(frozen=True)
class YatirimSatiri:
    """Bir mevduat (listenin bir satırı). Tutarlar kuruşu kuruşuna Decimal; oran yüzde ("40.00" = yıllık %40)."""

    satir_no: int  # dosyadaki satır (1'den; başlık 1. satırda)
    banka: str
    iban: str
    para_birimi: str
    tur_metni: str
    aktif_metni: str
    islem_tarihi: date
    valor_tarihi: date
    vade_tarihi: date
    anapara: Decimal
    faiz_orani: Decimal
    faiz: Decimal
    stopaj: Decimal
    diger_vergi: Decimal
    fon: Decimal
    net_kazanc: Decimal
    donus_tutari: Decimal
    alanlar: tuple[tuple[str, str], ...] = ()  # (başlık, hücre yazısı) dosyadaki gibi — kanıt ve gösterim; karar buradan verilmez


@dataclass(frozen=True)
class YatirimOkumasi:
    satirlar: tuple[YatirimSatiri, ...]
    hatalar: tuple[SatirHatasi, ...]
    tutar_bicimi: str  # tr · en · belirsiz (yalnız sayı hücreleri)
    gun: date  # listenin günü: kabul edilen her satırın vadesi bu gün


def _calisma_sayfasi_mi(baslik: list[object]) -> bool:
    return bool(liste.baslik_adlari(baslik) & CALISMA_SAYFASI_KOLONLARI)


def gibi_mi(satirlar: list[list[object]]) -> bool:
    """Tablo T-Base vadeli listesi mi? Vadeliye özgü kolonların hepsi aynı başlık satırında ve o satır Tuğçe'nin kontrol
    sütunlu çalışma sayfası değil. Tanıma ile okuma aynı kolon adlarını kullanır (tek kaynak)."""
    bulunan = liste.basligi_bul(satirlar, KOLONLAR, IMZA)
    return bulunan is not None and not _calisma_sayfasi_mi(satirlar[bulunan[0]])


def oku(icerik: bytes, bicim: str, *, ad: str = "", gun: date | None = None) -> YatirimOkumasi:
    """Vadeli listesini okur. Dosya açılamazsa ("dosya"), başlık yoksa ya da çalışma sayfasıysa ("baslik"), günü uyuşmaz ya da
    bilinmezse ("tarih") OkumaHatasi; satır hataları sonuçta listelenir. `ad`: dosya adı, `gun`: listenin yüklendiği gün."""
    satirlar = satirlari_oku(icerik, bicim)
    bulunan = liste.basligi_bul(satirlar, KOLONLAR, IMZA)
    if bulunan is None:
        raise OkumaHatasi("baslik", "T-Base vadeli listesi başlığı bulunamadı (" + ", ".join(KOLONLAR[a] for a in IMZA) + ")")
    sira, yerler = bulunan
    if _calisma_sayfasi_mi(satirlar[sira]):
        raise OkumaHatasi("baslik", "bu bir çalışma sayfası (KONTROL / Check sütunları var), T-Base'in vadeli listesi değil; "
                                    "T-Base'den 'Export to Excel' ile alınan liste yüklenmeli")
    kolonlar = liste.tek_kolonlar(yerler, KOLONLAR, ZORUNLU)
    gunu = liste.liste_gunu(icerik, bicim, ad, gun)
    if gunu is None:
        raise OkumaHatasi("tarih", "vadeli listesinin günü bilinmiyor: dosya adı ggaayyyy ile başlamalı ya da liste bir güne yüklenmeli")
    govde = liste.govde(satirlar, sira)
    tutar_bicimi = tutar_bicimi_sec(liste.hucre(s, kolonlar[a]) for _, s in govde for a in TUTARLAR)
    basliklar = [metin(h) for h in satirlar[sira]]
    okunan: list[YatirimSatiri] = []
    hatalar: list[SatirHatasi] = []
    for satir_no, satir in govde:
        try:
            okunan.append(_satir_oku(satir, satir_no, kolonlar, tutar_bicimi, gunu, basliklar))
        except OkumaHatasi as hata:
            hatalar.append(SatirHatasi(satir_no, str(hata), hata.kod))
    return YatirimOkumasi(tuple(okunan), tuple(hatalar), tutar_bicimi, gunu)


def _satir_oku(satir: list[object], satir_no: int, kolonlar: dict[str, int], tutar_bicimi: str, gunu: date,
               basliklar: list[str]) -> YatirimSatiri:
    def al(alan: str, cevir: Callable[[object], _T]) -> _T:
        try:
            return cevir(liste.hucre(satir, kolonlar[alan]))
        except OkumaHatasi as hata:
            raise OkumaHatasi(hata.kod, f"{KOLONLAR[alan]}: {hata}") from None

    def yazi(alan: str) -> str:
        return metin(liste.hucre(satir, kolonlar[alan])) if alan in kolonlar else ""

    def tutar(hucre: object) -> Decimal:
        return liste.tutar(hucre, tutar_bicimi)

    vade = al("vade_tarihi", liste.tarih)
    if vade != gunu:  # ilk bakılan: başka günün satırı, öteki alanları ne olursa olsun bu listeye ait değildir
        raise OkumaHatasi("vade_gunu", f"vade tarihi {vade:%d.%m.%Y}, listenin günü {gunu:%d.%m.%Y}: başka güne ait mevduat "
                                       "(T-Base süzgeci 'Mature Date = gün' olmalı); satır alınmadı")
    hesap, para_birimi = al("iban", liste.hesap), al("para_birimi", liste.para_birimi)
    islem, valor = al("islem_tarihi", liste.tarih), al("valor_tarihi", liste.tarih)
    t = {alan: al(alan, tutar) for alan in TUTARLAR}
    oran = al("faiz_orani", tutar)  # yüzde, en çok iki ondalık (gerçek listelerde "40.00"); fazlası açık hata, yuvarlanmaz
    if t["anapara"] <= 0:
        raise OkumaHatasi("deger", f"Amount sıfırdan büyük olmalı ({duz_yaz(t['anapara'])})")
    if t["faiz"] < 0:
        raise OkumaHatasi("deger", f"Interest eksi olamaz ({duz_yaz(t['faiz'])})")
    if valor >= vade:  # vadesi başlamadan dolan mevduat olmaz: gün/ay karışmış ya da satır bozuk
        raise OkumaHatasi("tarih", f"Value Date ({valor:%d.%m.%Y}) vade tarihinden (Mature Date {vade:%d.%m.%Y}) önce olmalı")
    alanlar = tuple((b, metin(liste.hucre(satir, k))) for k, b in enumerate(basliklar) if b)
    return YatirimSatiri(satir_no, yazi("banka"), hesap, para_birimi, yazi("tur_metni"), yazi("aktif_metni"), islem, valor, vade,
                         t["anapara"], oran, t["faiz"], t["stopaj"], t["diger_vergi"], t["fon"], t["net_kazanc"], t["donus_tutari"],
                         alanlar)
