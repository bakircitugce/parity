"""
T-Base döviz işlemleri listesi okuyucusu (T-42c; T-197 döviz adımı) — "<ggaayyyy> FX.xls" ("fx.xls" de görüldü): T-Base "FX List",
süzgeç Transaction Date = gün.

Gerçek dosyalar (11.05–16.09, sekizi de aynı düzen; 01.11 salt okunur inceleme: yalnız başlıklar ve sözcük alanları okundu, tutarlar
depoda yok): tek sayfa, adı dosya adı ("16092026 FX") ya da "fx"; 1. satır 21 kolon: Transaction No · Transaction Date · Value Date ·
Type · Description · Bank · Currency · Amount · Rate · Corr. Bank · Corr. Currency · Corr. Amount · Best Rate · Avg Rate · TCMB Rate ·
Tax Amount · Tax Rate · Com. Amount · Com. Rate · Cross Rate · USD Amount. Bir satır = bir alım-satım: Type "Buy" (döviz alımı),
Currency alınan döviz (EUR / USD / CHF), Amount döviz tutarı, Rate işlem kuru, Corr. Currency "TL", Corr. Amount TL karşılığı.
Hücreler metin ya da sayı; ortak yazım kuralları (tarih, tutar, para birimi, listenin günü) tbase_liste.py'de.

Bu dosya yalnız OKUR, karar vermez (talimatla tutuyor mu: talimat/eslestirme.py; bankada hareketi var mı: sonraki halka).
Emin olunmayan satır insana düşer — sessizce alınmaz, sessizce de düşmez (`hatalar`):
- Tanıma (`gibi_mi`): dövize özgü kolonların HEPSİ (Rate, Corr. Bank, Corr. Currency, Corr. Amount) ile Transaction Date, Value Date,
  Currency, Amount aynı başlık satırında. Vadeli listesinde (tbase_yatirim.py) bunlar yok, orada Mature Date / Return Amount var: iki
  liste birbirine karışmaz. Tuğçe'nin çalışma kitabının "FX (Döviz)" sayfası (KONTROL / Check sütunlu) liste sayılmaz (vadelideki kural).
- Transaction Date ≠ listenin günü → satır hatası `islem_gunu` (Mehmet 01.11: döviz listesi işlem tarihiyle süzülür; vadelide vade günü).
- Value Date işlem tarihinden önce, Amount / Corr. Amount ≤ 0, kur ≤ 0, okunamayan tarih / tutar / para birimi → satır hatası; dosyanın
  öteki satırları okunur.
- Kur (Rate) altı haneye kadar ondalık taşır ("56.128941"): kuruş kuralına girmez, yazıldığı gibi Decimal okunur, yuvarlanmaz; altıdan
  çok hane açık hata (T-Base altı yazar; fazlası başka bir sayıdır).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import TypeVar

from ..para import duz_yaz
from . import tbase_liste as liste
from .tablo import HamSayi, OkumaHatasi, bos_mu, metin, satirlari_oku, tutar_bicimi_sec
from .tbase import SatirHatasi
from .tbase_yatirim import CALISMA_SAYFASI_KOLONLARI

KOLONLAR = {  # alan → T-Base'in başlık yazısı (gerçek dosyadaki sırayla; 13.–21. kolonlar yalnız `alanlar`da taşınır)
    "islem_no": "Transaction No", "islem_tarihi": "Transaction Date", "valor_tarihi": "Value Date", "tur_metni": "Type",
    "aciklama": "Description", "banka": "Bank", "para_birimi": "Currency", "tutar": "Amount", "kur": "Rate", "karsi_banka": "Corr. Bank",
    "karsi_para_birimi": "Corr. Currency", "karsi_tutar": "Corr. Amount",
}
IMZA = ("kur", "karsi_banka", "karsi_para_birimi", "karsi_tutar", "islem_tarihi", "valor_tarihi", "para_birimi", "tutar")
TUTARLAR = ("tutar", "karsi_tutar")
ZORUNLU = IMZA + ("tur_metni",)  # Transaction No, Description, Bank yalnız gösterim: yoksa boş
KUR_HANESI = 6
_T = TypeVar("_T")


@dataclass(frozen=True)
class DovizSatiri:
    """Bir alım-satım (listenin bir satırı). Tutarlar kuruşu kuruşuna Decimal; kur altı haneye kadar, yazıldığı gibi."""

    satir_no: int  # dosyadaki satır (1'den; başlık 1. satırda)
    islem_no: str
    islem_tarihi: date
    valor_tarihi: date
    tur_metni: str  # "Buy"
    aciklama: str  # "A/P", "DIVIDEND"
    banka: str
    para_birimi: str  # alınan / satılan döviz (ISO kodu; "TL" → TRY)
    tutar: Decimal  # döviz tutarı (Amount)
    kur: Decimal  # işlem kuru (Rate)
    karsi_banka: str
    karsi_para_birimi: str  # karşı para birimi (TRY)
    karsi_tutar: Decimal  # karşı tutar (Corr. Amount; talimattaki "TL Karşılığı")
    alanlar: tuple[tuple[str, str], ...]  # dosyadaki bütün hücreler (başlık, yazı) — rapor ve kanıt olduğu gibi gösterir


@dataclass(frozen=True)
class DovizOkumasi:
    satirlar: tuple[DovizSatiri, ...]
    hatalar: tuple[SatirHatasi, ...]
    tutar_bicimi: str  # tr · en · belirsiz (yalnız sayı hücreleri)
    gun: date  # listenin günü: kabul edilen her satırın işlem tarihi bu gün


def _calisma_sayfasi_mi(baslik: list[object]) -> bool:
    return bool(liste.baslik_adlari(baslik) & CALISMA_SAYFASI_KOLONLARI)


def gibi_mi(satirlar: list[list[object]]) -> bool:
    """Tablo T-Base döviz listesi mi? Dövize özgü kolonların hepsi aynı başlık satırında ve o satır Tuğçe'nin kontrol sütunlu
    çalışma sayfası değil. Tanıma ile okuma aynı kolon adlarını kullanır (tek kaynak)."""
    bulunan = liste.basligi_bul(satirlar, KOLONLAR, IMZA)
    return bulunan is not None and not _calisma_sayfasi_mi(satirlar[bulunan[0]])


def doviz_listesi_mi(icerik: bytes, bicim: str) -> bool:
    """Tablo dosyası (xls, xlsx, csv) T-Base döviz listesi mi? Açılamayan dosya: hayır (olağan yol "okunamadı" der). Tür tespiti
    (dosya_turu.tur_bul) yalnız hiçbir okuyucunun tanımadığı ve Investment olmayan tabloya sorar."""
    if bicim not in ("xls", "xlsx", "csv"):
        return False
    try:
        return gibi_mi(satirlari_oku(icerik, bicim))
    except OkumaHatasi:
        return False


def oku(icerik: bytes, bicim: str, *, ad: str = "", gun: date | None = None) -> DovizOkumasi:
    """Döviz listesini okur. Dosya açılamazsa ("dosya"), başlık yoksa ya da çalışma sayfasıysa ("baslik"), günü uyuşmaz ya da
    bilinmezse ("tarih") OkumaHatasi; satır hataları sonuçta listelenir. `ad`: dosya adı, `gun`: listenin yüklendiği gün."""
    satirlar = satirlari_oku(icerik, bicim)
    bulunan = liste.basligi_bul(satirlar, KOLONLAR, IMZA)
    if bulunan is None:
        raise OkumaHatasi("baslik", "T-Base döviz listesi başlığı bulunamadı (" + ", ".join(KOLONLAR[a] for a in IMZA) + ")")
    sira, yerler = bulunan
    if _calisma_sayfasi_mi(satirlar[sira]):
        raise OkumaHatasi("baslik", "bu bir çalışma sayfası (KONTROL / Check sütunları var), T-Base'in döviz listesi değil; "
                                    "T-Base'den 'Export to Excel' ile alınan liste yüklenmeli")
    kolonlar = liste.tek_kolonlar(yerler, KOLONLAR, ZORUNLU)
    gunu = liste.liste_gunu(icerik, bicim, ad, gun)
    if gunu is None:
        raise OkumaHatasi("tarih", "döviz listesinin günü bilinmiyor: dosya adı ggaayyyy ile başlamalı ya da liste bir güne yüklenmeli")
    govde = liste.govde(satirlar, sira)
    tutar_bicimi = tutar_bicimi_sec(liste.hucre(s, kolonlar[a]) for _, s in govde for a in TUTARLAR)
    basliklar = [metin(h) for h in satirlar[sira]]
    okunan: list[DovizSatiri] = []
    hatalar: list[SatirHatasi] = []
    for satir_no, satir in govde:
        try:
            okunan.append(_satir_oku(satir, satir_no, kolonlar, tutar_bicimi, gunu, basliklar))
        except OkumaHatasi as hata:
            hatalar.append(SatirHatasi(satir_no, str(hata), hata.kod))
    return DovizOkumasi(tuple(okunan), tuple(hatalar), tutar_bicimi, gunu)


def kur(deger: object, bicim: str) -> Decimal:
    """Kur hücresi: sayı hücresi yazıldığı gibi, metin `bicim`le (tr "56,128941" · en "56.128941"); sıfırdan büyük, en çok altı ondalık.
    Kuruş kuralı uygulanmaz (para.tutar_coz iki haneyle sınırlı), yuvarlama yok."""
    if bos_mu(deger):
        raise OkumaHatasi("tutar", "kur boş")
    if isinstance(deger, bool):
        raise OkumaHatasi("tutar", "kur yerine doğru/yanlış değeri var")
    if isinstance(deger, HamSayi):
        yazi = deger.metin
    elif isinstance(deger, int):
        yazi = str(deger)
    elif isinstance(deger, float):
        yazi = repr(deger)
    else:
        yazi = metin(deger).strip()
        yazi = yazi.replace(".", "").replace(",", ".") if bicim == "tr" else yazi.replace(",", "")
    try:
        okunan = Decimal(yazi)
    except InvalidOperation:
        raise OkumaHatasi("tutar", f"kur okunamadı: '{metin(deger)[:30]}'") from None
    if not okunan.is_finite() or okunan <= 0:
        raise OkumaHatasi("deger", f"kur sıfırdan büyük olmalı ('{metin(deger)[:30]}')")
    if -okunan.as_tuple().exponent > KUR_HANESI:  # type: ignore[operator]
        raise OkumaHatasi("tutar", f"kurda altıdan çok ondalık hane var ('{metin(deger)[:30]}'); T-Base altı hane yazar")
    return okunan


def _satir_oku(satir: list[object], satir_no: int, kolonlar: dict[str, int], tutar_bicimi: str, gunu: date,
               basliklar: list[str]) -> DovizSatiri:
    def al(alan: str, cevir: Callable[[object], _T]) -> _T:
        try:
            return cevir(liste.hucre(satir, kolonlar[alan]))
        except OkumaHatasi as hata:
            raise OkumaHatasi(hata.kod, f"{KOLONLAR[alan]}: {hata}") from None

    def yazi(alan: str) -> str:
        return metin(liste.hucre(satir, kolonlar[alan])) if alan in kolonlar else ""

    islem = al("islem_tarihi", liste.tarih)
    if islem != gunu:  # ilk bakılan: başka günün işlemi, öteki alanları ne olursa olsun bu listeye ait değildir
        raise OkumaHatasi("islem_gunu", f"işlem tarihi {islem:%d.%m.%Y}, listenin günü {gunu:%d.%m.%Y}: başka güne ait işlem "
                                        "(T-Base süzgeci 'Transaction Date = gün' olmalı); satır alınmadı")
    valor = al("valor_tarihi", liste.tarih)
    if valor < islem:
        raise OkumaHatasi("tarih", f"Value Date ({valor:%d.%m.%Y}) işlem tarihinden (Transaction Date {islem:%d.%m.%Y}) önce olamaz")
    para_birimi, karsi_para_birimi = al("para_birimi", liste.para_birimi), al("karsi_para_birimi", liste.para_birimi)
    tutar, karsi_tutar = (al(alan, lambda h: liste.tutar(h, tutar_bicimi)) for alan in TUTARLAR)
    oran = al("kur", lambda h: kur(h, tutar_bicimi))
    for ad_, deger in (("Amount", tutar), ("Corr. Amount", karsi_tutar)):
        if deger <= 0:
            raise OkumaHatasi("deger", f"{ad_} sıfırdan büyük olmalı ({duz_yaz(deger)})")
    alanlar = tuple((b, metin(liste.hucre(satir, k))) for k, b in enumerate(basliklar) if b)
    return DovizSatiri(satir_no, yazi("islem_no"), islem, valor, yazi("tur_metni"), yazi("aciklama"), yazi("banka"), para_birimi, tutar,
                       oran, yazi("karsi_banka"), karsi_para_birimi, karsi_tutar, alanlar)
