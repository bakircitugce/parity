"""
Raporların ortak hücre görünümü (T-57) — günün mutabakat raporu (excel.py) ve pano dönem raporu (pano_excel.py) buradan beslenir.
Ürün sahibi 29.09: "çok basit, sıradan; şık ve premium olmalı". Sayfa düzeyi (yazdırma, logo, tutar renkleri, dosya özellikleri): sayfa.py.

- Marka renkleri (ana, anaKoyu, vurgu) MARKA_KLASORU/marka.json'dan (beyaz etiket: kod değişmeden değişir); dosya yoksa ya da renk
  bozuksa ekranın varsayılanı (arayuz/src/marka/marka.ts) ve günlüğe uyarı. Aynı marka dosyası → aynı Excel baytları.
- Durum renkleri ekranın rozetleriyle AYNI (arayuz/src/bilesenler/gun/Rozetler.tsx RENK, DURUM_RENGI; Tailwind 4 renkleri OKLCH'den
  sRGB'ye çevrildi): OK yeşil, FARK kırmızı, OKUNAMADI turuncu, MÜKERRER mor, DOĞRULANAMADI mavi, eksik girdi (EKSTRE YOK, RAPORDA YOK,
  YANLIŞ GÜN, BAKİYE BOŞ, PARA BİRİMİ FARKLI) amber, "Onay bekliyor" çivit. 🔴 T-57 denetimi (29.09): Excel Tailwind 3 tonlarını ve
  "Onay bekliyor" için amber kullanıyordu; ekranla yan yana gösterilince aynı durum iki renkte görünürdü. Satır tonu çok açık (…50),
  sonuç hücresi bir ton koyu zemin (…100) + kalın renkli yazı (rozet; ekranda rozet zemini 50, Excel'de satır tonu 50 olduğu için
  rozet bir ton koyu). OK satırında hiç dolgu yok. T-42: vadeli mevduat sonuçları ve işlem listelerinin durumu da ekranın tonlarıyla.
- Her yazı tipinin ADI açık yazılır (Calibri; IBAN ve SHA-256 Consolas). 🔴 T-69 keşfi (29.09): adsız kalın yazı (Font(bold=True))
  LibreOffice'te serif yazı tipine düşüyordu.
- Tablo: ızgara kapalı; başlık bandı yalnız tablonun kendi sütunlarında (T-69'da bant sayfanın en sağ dolu sütununa taşıyordu);
  satır arası ince çizgi; toplamda üst çizgi. Metin sola (küçük girinti), tutar/sayı sağa, başlık ortada; uzun metin sarmalı; gövde
  hücreleri dikeyde ortalı (başlık bandı gibi). Ad sütunu en uzun ada göre genişleyebilir (sutun_genisligi).
- Görünen saat Türkiye saatidir, gerçek tarih-saat hücresi; dosyanın iç zamanı (docProps, zip damgaları) UTC kalır (excel.sabit_zip).
- Tutar hücresi kuralı da burada (iki rapor ve sayfa modülleri aynı kuralı kullanır; excel.py `_tutar` adıyla da verir).
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..para import tutar_coz

gunluk = logging.getLogger("parity.rapor")

TUTAR_BICIMI = "#,##0.00"
ADET_BICIMI = "#,##0"
YUZDE_BICIMI = "0.0%"  # pano: sunucunun bir ondalıklı oranı
TARIH_BICIMI = "DD.MM.YYYY"
SAAT_BICIMI = "DD.MM.YYYY HH:MM"
# Türkiye 2016'dan beri yıl boyu UTC+3 (yaz saati yok). Saat dilimi veritabanı (tzdata) bağımlılığı eklenmez: Linux kutu imajında
# (python:3.12-slim) ZoneInfo("Europe/Istanbul") verisinin varlığı garanti değil; sabit fark aynı sonucu verir.
TURKIYE_SAATI = timezone(timedelta(hours=3))

YAZI_TIPI, KOD_YAZI_TIPI = "Calibri", "Consolas"
METIN_RENGI, GRI, CIZGI_RENGI, ACIK_ZEMIN, BEYAZ = "1E293B", "64748B", "E2E8F0", "F8FAFC", "FFFFFF"
SOLUK = "90A1B9"  # slate-400: fark sütununda sıfır (asıl fark göze çarpsın)
IZ_ZEMINI = "F1F5F9"  # slate-100: ilerleme çubuğunun boş kısmı (ekrandaki bg-slate-100)

# Sonuç kodu → (yazı, rozet zemini, satır tonu): Tailwind 4 · 700 (amber 800, ekrandaki gibi) · 100 · 50
_YESIL, _KIRMIZI, _TURUNCU = ("007A55", "D0FAE5", "ECFDF5"), ("C70036", "FFE4E6", "FFF1F2"), ("CA3500", "FFEDD4", "FFF7ED")
_MOR, _MAVI, _AMBER = ("7008E7", "EDE9FE", "F5F3FF"), ("0069A8", "DFF2FE", "F0F9FF"), ("973C00", "FEF3C6", "FFFBEB")
_CIVIT = ("432DD7", "E0E7FF", "EEF2FF")  # indigo: ekranda "Onay bekliyor" (Rozetler.tsx DURUM_RENGI)
_BILINMEYEN = ("45556C", "F1F5F9", "F8FAFC")  # ekranda da bilinmeyen kod gri (slate)
DURUM_RENKLERI: dict[str, tuple[str, str, str]] = {
    "ok": _YESIL, "fark": _KIRMIZI, "okunamadi": _TURUNCU, "mukerrer_belge": _MOR, "dogrulanamadi": _MAVI,
    **dict.fromkeys(("ekstre_yok", "raporda_yok", "yanlis_gun", "bakiye_bos", "para_birimi_farkli"), _AMBER),
    "kapandi": _YESIL, "onay_bekliyor": _CIVIT,  # günün durumu (günün Özet'i "Durum", pano Günler "Durum")
    "teyit_bekleniyor": _AMBER,  # T-120: hazine ve muhasebe teyidi bekleniyor (ekranda da amber — Rozetler.tsx DURUM_RENGI)
    "tbase_bekleniyor": _AMBER,  # Perşembe provası: dosya var, T-Base raporu yok (ekranda da amber)
    # T-42 vadeli mevduat sonuçları (mutabakat/yatirim.py) ve işlem listelerinin durumu (islem_sayfalari.py) — ekranın tonlarıyla AYNI
    # (arayuz/src/gun/islemOzeti.ts VADELI_TONU ve bölüm özetleri): para farkı ya da beklenen giriş yok kırmızı, kaynak kendi içinde
    # tutmuyor ya da kullanılamıyor turuncu, karar bekliyor mor, eksik girdi amber, bir kişi bakmalı mavi, kontrol edildi / işlem yok yeşil
    "hareket_yok": _KIRMIZI, **dict.fromkeys(("tbase_tutmuyor", "ekstre_guvenilmez", "liste_okunamadi"), _TURUNCU),
    "birden_cok_hareket": _MOR, "incelenmeli": _MAVI, **dict.fromkeys(("liste_bos", "islem_yok_beyani"), _YESIL),
    **dict.fromkeys(("listede_olmayan_hesap", "liste_yuklenmedi", "birden_cok_liste", "liste_satirsiz"), _AMBER),
    # T-90 ay raporu (ay_excel.py, ay_ozet.py) — ekranın tonlarıyla: günün durumu (Rozetler.tsx DURUM_RENGI: hazır gök mavisi, başlamadı
    # gri), ay sonunun durumu (AySonuKarti.tsx GORUNUM: açık kırmızı, karşılaştırılmadı amber, denk ama kapanmadı gök mavisi, tamam yeşil)
    # ve hesabın ay sonu durumu (açık kırmızı, ay sonu istisnası amber — kartın istisna etiketi)
    "hazir": _MAVI, "baslamadi": _BILINMEYEN, "acik": _KIRMIZI, "karsilastirilmadi": _AMBER, "denk_kapanmadi": _MAVI, "tamam": _YESIL,
    "istisna": _AMBER,
}


def durum_rengi(kod: str) -> tuple[str, str, str]:
    return DURUM_RENKLERI.get(kod, _BILINMEYEN)


@dataclass(frozen=True)
class Marka:
    """Kurumun renkleri (#'siz RRGGBB). Varsayılan: ekranın VARSAYILAN_MARKA'sı (marka.ts, marka.json)."""
    ana: str = "0B2545"
    ana_koyu: str = "071A33"
    vurgu: str = "2F7FD8"


_RENK = re.compile(r"^#?([0-9A-Fa-f]{6})$")


def marka_coz(icerik: bytes | None) -> Marka:
    """marka.json baytları → Marka. Dosya yoksa varsayılan; bozuk JSON ya da bozuk renk varsayılana düşer ve günlüğe yazılır
    (sessiz değil); rapor yine iner. Ekrandaki markaCoz ile aynı kural (#RRGGBB)."""
    if not icerik:
        return Marka()
    try:
        belge = json.loads(icerik.decode("utf-8-sig"))
    except ValueError as hata:
        gunluk.warning("marka.json okunamadı, varsayılan renkler kullanılıyor: %s", hata)
        return Marka()
    renkler = belge.get("renkler") if isinstance(belge, dict) else None
    if not isinstance(renkler, dict):
        gunluk.warning("marka.json'da 'renkler' yok ya da bozuk; varsayılan renkler kullanılıyor")
        return Marka()
    secilen: dict[str, str] = {}
    for alan, anahtar in (("ana", "ana"), ("ana_koyu", "anaKoyu"), ("vurgu", "vurgu")):
        deger = renkler.get(anahtar)
        eslesme = _RENK.match(deger) if isinstance(deger, str) else None
        if eslesme:
            secilen[alan] = eslesme.group(1).upper()
        else:
            gunluk.warning("marka.json renkler.%s geçersiz (%r); varsayılan kullanılıyor", anahtar, deger)
    return Marka(**secilen)


def yazi(boyut: float = 10, renk: str = METIN_RENGI, kalin: bool = False, italik: bool = False, ad: str = YAZI_TIPI) -> Font:
    return Font(name=ad, size=boyut, bold=kalin, italic=italik, color=renk)


def dolgu(renk: str) -> PatternFill:
    return PatternFill("solid", fgColor=renk)


def _cizgi(renk: str = CIZGI_RENGI, kalinlik: str = "thin") -> Side:
    return Side(style=kalinlik, color=renk)


# Gövde hücreleri (ve rozetler) dikeyde ortalı. 🔴 T-57 düzeltmesi (30.09, ürün sahibi gerçek 3 Ağustos raporunda, 32 hesap): Neden /
# Comment iki satıra sarılınca satır yükseliyor, gövde üstten hizalı olduğu için satırın öteki yazıları üstte kalıp altında boş bant
# açılıyordu; kısa nedenli satırlar yanlarında sıkışık görünüyordu. Ortalı yazı uzun ve kısa satırda aynı dengede durur.
SOL = Alignment(horizontal="left", vertical="center", indent=1)
SOL_SARMALI = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
SAG = Alignment(horizontal="right", vertical="center", indent=1)
ORTA = Alignment(horizontal="center", vertical="center")
BASLIK_HIZASI = Alignment(horizontal="center", vertical="center", wrap_text=True)

# Tablo sütun türleri (satir_bicimle): hizalama, sayı biçimi, kod yazı tipi mi
_TURLER: dict[str, tuple[Alignment, str | None, bool]] = {
    "m": (SOL, None, False), "w": (SOL_SARMALI, None, False), "k": (SOL, None, True), "o": (ORTA, None, False),
    "t": (SAG, TUTAR_BICIMI, False), "a": (SAG, ADET_BICIMI, False), "d": (ORTA, TARIH_BICIMI, False), "s": (ORTA, SAAT_BICIMI, False),
    "y": (SAG, YUZDE_BICIMI, False),
}


class RaporStili:
    """Markadan türeyen yazı, dolgu ve çizgiler; her rapor bir kez kurar (openpyxl aynı biçimi tek kez saklar)."""

    def __init__(self, marka: Marka | None = None) -> None:
        self.marka = m = marka or Marka()
        self.baslik, self.alt_baslik, self.bolum = yazi(18, m.ana, kalin=True), yazi(11, GRI), yazi(12, m.ana, kalin=True)
        self.tablo_baslik, self.govde, self.kalin = yazi(10, BEYAZ, kalin=True), yazi(10), yazi(10, kalin=True)
        self.etiket, self.not_yazisi, self.kod = yazi(10, GRI), yazi(9, GRI, italik=True), yazi(9, ad=KOD_YAZI_TIPI)
        self.baslik_dolgu, self.acik_zemin = dolgu(m.ana), dolgu(ACIK_ZEMIN)
        self.satir_cizgisi = Border(bottom=_cizgi())
        self.baslik_cizgisi = Border(bottom=_cizgi(m.ana_koyu))
        self.toplam_cizgisi = Border(top=_cizgi(m.ana), bottom=_cizgi())
        self.bolum_cizgisi = Border(bottom=_cizgi(m.vurgu))
        self.antet_cizgisi = Border(bottom=_cizgi(m.ana, "medium"))


def genislikler(ws, *genislik: float) -> None:  # type: ignore[no-untyped-def]
    for i, g in enumerate(genislik, start=1):
        ws.column_dimensions[get_column_letter(i)].width = g


_DAR, _YARIM, _GENIS = frozenset("ijlIıf.,;:'!|()[]{} "), frozenset("rt-_/"), frozenset("mwMW%@")


def yazi_genisligi(metin: str) -> float:
    """Calibri 10 punto yazının yaklaşık genişliği (px, 96 dpi) harf sınıflarıyla: dar harf 3,4 · r t - _ / 4,8 · m w M W % @ 11 ·
    büyük harf 7,4 · rakam 6,8 · öteki 6,5. Gerçek ölçünün %0–4 üstü (T-57'de PIL + Calibri ile ölçüldü; sunucuda yazı tipi yok)."""
    return sum(3.4 if c in _DAR else 4.8 if c in _YARIM else 11 if c in _GENIS else 7.4 if c.isupper() else 6.8 if c.isdigit() else 6.5
               for c in metin)


def satir_sayisi(metin: object, px: float) -> int:
    """Sarmalı yazının `px` genişlikte kaç satır tutacağı — tahmin, %5 payla (az tahmin yazıyı keser ya da kâğıt planını bozar, çok
    tahmin yalnız biraz boşluk bırakır). Excel sözcük sınırından kırdığı için çok satırlı yazıda satır başına genişliğin %90'ı sayılır."""
    toplam = 0
    for parca in str(metin or "").split("\n"):
        genislik = yazi_genisligi(parca) * 1.05
        toplam += 1 if genislik <= px else -(-int(genislik) // max(int(px * 0.9), 1))
    return max(toplam, 1)


_KARAKTER_PX = 7  # Excel sütun genişliğinin birimi ≈ Calibri 11 rakamı 7 px (sayfa.piksel ile aynı ölçü)
_GIRINTI_PAYI_PX = 12  # girinti (indent=1) + hücre kenarı; gun_ozet'in birleşik hücre hesabındaki payla aynı


def sutun_genisligi(metinler: Iterable[object], alt: float, ust: float) -> float:
    """Sütunun en uzun yazısını tek satırda gösteren genişlik (karakter): yazi_genisligi %5 payla (satir_sayisi gibi) + girinti payı,
    yukarı yuvarlanır; en az `alt` (sütunun sabit genişliği), en çok `ust` (daha uzun yazı sarmalı sütunda alt satıra geçer, kesilmez).
    Aynı yazılar → aynı genişlik (aynı çalıştırma → aynı bayt)."""
    en_uzun = max((yazi_genisligi(parca) for m in metinler if m not in (None, "") for parca in str(m).split("\n")), default=0.0)
    return min(max(alt, math.ceil((en_uzun * 1.05 + _GIRINTI_PAYI_PX) / _KARAKTER_PX)), ust)


def parantezden_kir(metin: str) -> str:
    """Uzun sütun başlığı parantezin önünden kırılır ("Mutabık bakiye" / "(son gün)"). 🔴 T-57 denetimi (29.09): Excel sarmayı
    kelime sınırından yapınca "Mutabık bakiye (son / gün)" gibi anlamsız yerden bölünüyordu."""
    return metin.replace(" (", "\n(", 1)


def baslik_bandi(ws, satir: int, son: int, stil: RaporStili, yukseklik: float = 30, ilk: int = 1) -> None:  # type: ignore[no-untyped-def]
    """Tablo başlığı: ana renk zemin, beyaz kalın, ortalı, sarmalı. Yalnız tablonun sütunları (ilk..son) boyanır."""
    for s in range(ilk, son + 1):
        h = ws.cell(row=satir, column=s)
        h.font, h.fill, h.alignment, h.border = stil.tablo_baslik, stil.baslik_dolgu, BASLIK_HIZASI, stil.baslik_cizgisi
    ws.row_dimensions[satir].height = yukseklik


def satir_bicimle(ws, satir: int, turler: str, stil: RaporStili, ton: str | None = None) -> None:  # type: ignore[no-untyped-def]
    """Veri satırı: sütun türüne göre yazı, hizalama, sayı biçimi; altında ince çizgi; `ton` verilirse satırın açık zemini."""
    zemin = dolgu(ton) if ton else None
    for sutun, tur in enumerate(turler, start=1):
        hiza, bicim, kod = _TURLER[tur]
        h = ws.cell(row=satir, column=sutun)
        h.font, h.alignment, h.border = (stil.kod if kod else stil.govde), hiza, stil.satir_cizgisi
        if bicim:
            h.number_format = bicim
        if zemin:
            h.fill = zemin


def satir_tonu(kod: str) -> str | None:
    """OK dışı satırın çok açık zemini; OK satırı dolgusuz."""
    return None if kod == "ok" else durum_rengi(kod)[2]


def rozet(hucre, kod: str, zeminli: bool | None = None, hiza: Alignment = ORTA) -> None:  # type: ignore[no-untyped-def]
    """Sonuç hücresi ekrandaki rozet gibi: kalın renkli yazı + koyu zemin. Tablolarda OK'de zemin yok (OK satırı dolgusuz)."""
    yazi_rengi, zemin, _ = durum_rengi(kod)
    hucre.font, hucre.alignment = yazi(10, yazi_rengi, kalin=True), hiza
    if zeminli is None:
        zeminli = kod != "ok"
    if zeminli:
        hucre.fill = dolgu(zemin)


def serit(hucre, kod: str) -> None:  # type: ignore[no-untyped-def]
    """Hücrenin solunda durum renginde kalın şerit (ekrandaki renk noktasının karşılığı; zemini boyamadan) + satır çizgisi."""
    hucre.border = Border(left=_cizgi(durum_rengi(kod)[0], "thick"), bottom=_cizgi())


def toplam_satiri(ws, satir: int, son: int, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Toplam: üstte ana renk çizgi, açık zemin, kalın."""
    for s in range(1, son + 1):
        h = ws.cell(row=satir, column=s)
        h.font, h.fill, h.border = stil.kalin, stil.acik_zemin, stil.toplam_cizgisi


def bolum_basligi(ws, satir: int, metin: str, son: int, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Bölüm başlığı: 12 kalın ana renk, altında ince vurgu çizgisi (A..son; bir sayfadaki bütün bölümler aynı genişlikte —
    T-57 denetimi: çizgiler farklı uzunlukta olunca sağ kenar düzensiz görünüyordu)."""
    ws.cell(row=satir, column=1, value=metin)
    for s in range(1, son + 1):
        h = ws.cell(row=satir, column=s)
        h.font, h.border, h.alignment = stil.bolum, stil.bolum_cizgisi, Alignment(vertical="bottom")
    ws.row_dimensions[satir].height = 22


def yerel_saat(zaman: object) -> datetime | None:
    """Görünen saat: veritabanı damgası (ISO metin ya da datetime) → Türkiye saati, dakikaya kadar (ekran da dakikayı gösterir),
    saat dilimsiz gerçek tarih-saat hücresi (Excel saat dilimi tutmaz). Saat dilimsiz damga UTC sayılır (veritabanı oturumu UTC).
    🔴 T-57 (28.09 birlikte test): rapor UTC'yi metin olarak yazıyordu; ekranda 19:01 görünen saat Excel'de 16:01'di."""
    if zaman is None or zaman == "":
        return None
    an = zaman if isinstance(zaman, datetime) else datetime.fromisoformat(str(zaman))
    if an.tzinfo is None:
        an = an.replace(tzinfo=timezone.utc)
    return an.astimezone(TURKIYE_SAATI).replace(tzinfo=None, second=0, microsecond=0)


def tutar_degeri(metin: object) -> Decimal | str | None:
    """Sayı hücresi (15 anlamlı haneye kadar) ya da metin; boş → None. Excel en çok 15 anlamlı haneyi kesin tutar; daha uzun
    tutar (pratikte olmaz) kuruş kaybolmasın diye METİN yazılır."""
    if metin is None:
        return None
    deger = tutar_coz(str(metin), "en")
    return deger if len(deger.as_tuple().digits) <= 15 else str(metin)
