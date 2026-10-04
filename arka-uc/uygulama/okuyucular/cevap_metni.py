"""
Banka cevabının metni — cümleler, "hareket yok" ve onunla çelişen ifadeler, günler (konu ve cümle), alıntılanan talep tablosunun
hesapları ve cümlenin işaret ettiği hesaplar. Saf işlevler; kuralların nedeni ve hangi bankada kullanıldığı denizbank_cevap.py'de.
Okunamayan ya da belirsiz her şey OkumaHatasi'dır (kod "tarih" ya da "deger"; cümle nedeni söyler) — tahmin yok.

- Cümle: satır, nokta / ünlem / soru işaretinde bölünür; rakamlar arasındaki nokta bölmez ("01.09.2026" tek parça). Kalıplar düz yazıda
  aranır (pdf_metin.duz_yazi: küçük harf, Türkçe harfler düz: "bulunmamaktadır" → "bulunmamaktadir").
- "Hareket yok": "[hesap] hareket[i|iniz|ler|leri|leriniz] <fiil>" — fiiller _YOK'ta, yazılı; ardından soru eki (mı, mu …) ya da koşul
  ("ise", "iken") gelirse sayılmaz. "Hareket olmadığında …", "hareket bulunmasa dahi …" gibi koşul cümleleri fiil listesinde yok.
- Çelişen ifade: "hareket var" (fiiller _VAR'da) ya da ekstrenin ekte olduğu ("ekte", "ektedir", "ekli", "ekstre … yer almaktadır /
  iletilmiştir / gönderilmiştir"): eksiz cevapta bunlar "hareket yok" ile birlikte belirsizdir.
- Gün: konuda gg.aa.yyyy (ayraç . / _ -, ikisi aynı) ve bitişik ggaayyyy (yıl 20yy); cümlede bunlara ek olarak yılsız gg/aa ya da gg.aa
  (yılı konudaki aynı günden). Geçersiz gün, konuda olmayan cümle günü, göreli gün ("dün", "bugün", gün ya da ay adı) OKUNAMADI.
- Talep tablosu: IBAN hücresi taşıyan İLK bölüm (cevabın kendisi ya da en yakın alıntı — cevap o isteğe yazılmıştır). Hücre: HTML
  gövdede sekmeli satırın parçası, düz metinde satırın tamamı. IBAN hücresi sağlamalı olmalı; para birimi hücresi (TL, TRY, USD …) IBAN'la
  yazıldığı sırayla eşleşir (tablonun her satırında biri) — sayıları tutmazsa hangi hesabın hangi para biriminde olduğu bilinmez.
- Cümlenin hesap işareti: içindeki IBAN (sağlamalı), para birimi sözcüğü (TL, USD, dolar, euro …; "döviz" = TL dışı), tarih olmayan uzun
  numara (≥ 6 hane) ve genel cümle sözcüklerinin (_GENEL: hesap, hesaplarınızda, ilgili, tarihte, için …) dışında kalan sözcükler
  (vadesiz, vadeli, kişi adı …) — sonuncular çok hesaplı tabloda cümlenin hangi hesabı söylediğini belirsiz kılar.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from .. import iban, para
from .ekstre import Kaynak
from .eposta_cevabi import GovdeSatiri
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

_CUMLE_SONU = re.compile(r"(?<!\d)[.!?]+|[.!?]+(?=\s|$)")
_HAREKET = r"(?:hesap\s+)?hareket(?:i|iniz|ler|leri|leriniz)?"
_YOK = ("bulunmamaktadir", "bulunmamakta", "bulunmamistir", "bulunmuyor", "izlenmemektedir", "izlenmemistir", "izlenmiyor",
        "gorulmemektedir", "gorulmemistir", "gorulmuyor", "gorunmemektedir", "gorunmuyor", "gozukmemektedir", "gozukmuyor", "yoktur", "yok",
        "olmamistir", "olmamaktadir", "olusmamistir", "gerceklesmemistir", "gerceklesmemektedir", r"mevcut\s+degildir", r"mevcut\s+degil")
_VAR = ("bulunmaktadir", "bulunmakta", "bulunmustur", "bulunuyor", "vardir", "var", "mevcuttur", r"mevcut(?!\s+degil)", "gorulmektedir",
        "gorulmustur", "izlenmektedir", "izlenmistir", "olmustur", "gerceklesmistir", "gerceklesmektedir")
HAREKET_YOK = re.compile(rf"\b{_HAREKET}\s+(?:{'|'.join(_YOK)})\b(?!\s*(?:mi|mu|midir|mudur|ise|iken)\b)")
_HAREKET_VAR = re.compile(rf"\b{_HAREKET}\s+(?:{'|'.join(_VAR)})\b")
_EKTE = re.compile(r"\b(?:ekte|ektedir|ekli|eklidir|ekteki|ekinde|ilisikte|attached)\b|\bekstre\w*\b.*\b(?:iletilmistir|iletilmektedir"
                   r"|gonderilmistir|gonderilmektedir|yer almaktadir|sunulmustur|paylasilmistir)\b")
_TAM = re.compile(r"(?<![\d./_-])(\d{1,2})([./_-])(\d{1,2})\2(\d{4})(?!\d)")
_BITISIK = re.compile(r"(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)")
_YILSIZ = re.compile(r"(?<![\d./_-])(\d{1,2})[./](\d{1,2})(?![\d./_-])")
_GORELI = re.compile(r"\b(?:dun|bugun|yarin|gecen|onceki|hafta|haftasonu|pazartesi|sali|carsamba|persembe|cuma|cumartesi|pazar|ocak"
                     r"|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik)\b")
_IBAN_YAZIMI = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2}\d{2}(?:[ \u00a0]?\d){11,30}(?!\d)")
DOVIZ = "DOVIZ"  # "döviz hesabı": TL dışındaki her para birimi
_PARA_SOZCUKLERI = {"tl": "TRY", "try": "TRY", "lira": "TRY", "lirasi": "TRY", "usd": "USD", "dolar": "USD", "eur": "EUR",
                    "euro": "EUR", "avro": "EUR", "gbp": "GBP", "sterlin": "GBP", "chf": "CHF", "frank": "CHF", "doviz": DOVIZ}
_PARA_SOZCUGU = re.compile(r"\b(" + "|".join(_PARA_SOZCUKLERI) + r")\b")
_NUMARA = re.compile(r"\d(?:[ \u00a0]?\d){5,}")
# Genel cümlenin sözcükleri ("Talep edilen tarihte hesaplarınızda herhangi bir hareket bulunmamaktadır"); bunların dışında kalan sözcük
# (vadesiz, vadeli, kişi adı …) bir hesabı işaret ediyor olabilir: çok hesaplı tabloda hesap belirsizdir
_GENEL = frozenset((
    "hareket hareketi hareketiniz hareketler hareketleri hareketleriniz hesap hesabi hesabiniz hesabinizda hesabinda hesapta hesaplar "
    "hesaplariniz hesaplarinizda hesaplarda hesaplarinda hesabimizda hesaplarimizda herhangi bir hicbir tum butun ilgili belirtilen "
    "talep edilen ettiginiz istenen soz konusu tarih tarihte tarihinde tarihli tarihler tarihlerde tarihlerinde gun gunu gunde gunler "
    "gunlerde gunlerinde icin itibariyla ile de da ve olarak merhaba").split())


@dataclass(frozen=True)
class Cumle:
    satir: int  # belgedeki satır
    metin: str  # ham (tarih ve IBAN bunda aranır)
    duz: str  # düz yazı (kalıplar bunda aranır)


@dataclass(frozen=True)
class TabloHesabi:
    iban: str
    para_birimi: str
    iban_yeri: Kaynak
    para_birimi_yeri: Kaynak


@dataclass(frozen=True)
class HesapIsareti:
    ibanlar: tuple[str, ...]
    para_birimleri: frozenset[str]  # kodlar; DOVIZ: TL dışındaki her para birimi
    numaralar: tuple[str, ...]  # yalnız rakamlar
    diger: tuple[str, ...]  # genel olmayan sözcükler (_GENEL dışında kalanlar)

    def para_birimine_uyar_mi(self, para_birimi: str) -> bool:
        return not self.para_birimleri or para_birimi in self.para_birimleri or (DOVIZ in self.para_birimleri and para_birimi != "TRY")


def cumleler(satirlar: Iterable[GovdeSatiri]) -> list[Cumle]:
    return [Cumle(s.no, p.strip(), duz_yazi(p)) for s in satirlar for p in _CUMLE_SONU.split(s.metin) if p.strip()]


def celisen_ifade(cumle_listesi: Iterable[Cumle]) -> str | None:
    """Cevapta "hareket var" ya da "ekstre ekte" diyen ilk ifade; yoksa None."""
    for c in cumle_listesi:
        e = _HAREKET_VAR.search(c.duz) or _EKTE.search(c.duz)
        if e:
            return e.group(0)
    return None


def _gun(gun: str, ay: str, yil: str, yazi: str) -> date:
    try:
        return date(int(yil), int(ay), int(gun))
    except ValueError:
        raise OkumaHatasi("tarih", f"geçersiz gün: '{yazi}'") from None


def _tam_gunler(yazi: str) -> list[tuple[int, date]]:
    return ([(e.start(), _gun(e.group(1), e.group(3), e.group(4), e.group(0))) for e in _TAM.finditer(yazi)]
            + [(e.start(), _gun(e.group(1), e.group(2), e.group(3), e.group(0))) for e in _BITISIK.finditer(yazi)])


def konu_gunleri(konu: str) -> list[date]:
    """Konudaki günler, yazıldığı sırayla, tekrarsız ("RE: 10072026 &13072026 &14.07.2026 …" → üç gün). Geçersiz gün OKUNAMADI."""
    return list(dict.fromkeys(g for _, g in sorted(_tam_gunler(konu))))


def cumle_gunleri(c: Cumle, konudakiler: list[date]) -> list[date]:
    """Cümlenin söylediği günler; söylemiyorsa boş (genel cümle). Konu günlüyse cümledeki her gün konuda olmalı (yoksa çelişki)."""
    goreli = _GORELI.search(c.duz)
    if goreli:
        raise OkumaHatasi("tarih", f"cümledeki gün okunamıyor ('{goreli.group(0)}' göreli ya da ay/gün adı; tarih gg.aa.yyyy beklenir)")
    gunler = [g for _, g in sorted(_tam_gunler(c.metin))]
    for e in _YILSIZ.finditer(_BITISIK.sub(" ", _TAM.sub(" ", c.metin))):
        eslesen = [k for k in konudakiler if (k.day, k.month) == (int(e.group(1)), int(e.group(2)))]
        if not eslesen:
            raise OkumaHatasi("tarih", f"cümledeki gün ({e.group(0)}) yılsız ve konuda aynı gün yok; yılı tahmin edilmez")
        gunler.append(eslesen[0])
    celisen = [g for g in gunler if konudakiler and g not in konudakiler]
    if celisen:
        konu = ", ".join(f"{k:%d.%m.%Y}" for k in konudakiler)
        raise OkumaHatasi("tarih", f"cümledeki gün ({celisen[0]:%d.%m.%Y}) konudaki günle ({konu}) çelişiyor")
    return list(dict.fromkeys(gunler))


def _iban_hucresi(hucre: str) -> str | None:
    if not iban.iban_gibi_mi(hucre):
        return None
    try:
        return iban.dogrula(hucre)
    except iban.IbanHatasi as hata:
        raise OkumaHatasi("deger", f"talep tablosundaki IBAN okunamadı ({hata.kod})") from None


def _para_birimi_hucresi(hucre: str) -> str | None:
    if not (2 <= len(hucre) <= 3 and hucre.isascii() and hucre.isalpha()):
        return None
    try:
        return para.bilinen_para_birimi(hucre)
    except para.TutarHatasi:
        return None


def talep_tablosu(bolumler: list[list[GovdeSatiri]]) -> list[TabloHesabi]:
    """Cevabın yanıtladığı isteğin tablosundaki hesaplar (bkz. dosya başı); tablo yoksa ya da para birimi bilinmiyorsa OKUNAMADI."""
    for bolum in bolumler:
        ibanlar: list[tuple[str, Kaynak]] = []
        birimler: list[tuple[str, Kaynak]] = []
        for s in bolum:
            for hucre in (h.strip() for h in s.metin.split("\t")):
                if (deger := _iban_hucresi(hucre)) is not None:
                    ibanlar.append((deger, Kaynak(s.no, 2)))
                elif (birim := _para_birimi_hucresi(hucre)) is not None:
                    birimler.append((birim, Kaynak(s.no, 2)))
        if not ibanlar:
            continue
        if len(birimler) != len(ibanlar):
            raise OkumaHatasi("deger", f"talep tablosunda {len(ibanlar)} IBAN ve {len(birimler)} para birimi var; hesabın para birimi belirsiz")
        hesaplar: dict[str, TabloHesabi] = {}
        for (deger, iban_yeri), (birim, birim_yeri) in zip(ibanlar, birimler):
            if deger in hesaplar and hesaplar[deger].para_birimi != birim:
                raise OkumaHatasi("deger", "talep tablosunda aynı IBAN iki ayrı para birimiyle yazılı")
            hesaplar.setdefault(deger, TabloHesabi(deger, birim, iban_yeri, birim_yeri))
        return list(hesaplar.values())
    raise OkumaHatasi("deger", "hesap bulunamadı: cevapta IBAN'lı talep tablosu yok (alıntılanan istek); yer tutucu üretilmez")


def hesap_isaretleri(c: Cumle) -> HesapIsareti:
    """Cümlenin işaret ettiği hesap: IBAN'lar (sağlamalı; bozuksa OKUNAMADI), para birimi sözcükleri, tarih olmayan uzun numaralar ve
    genel olmayan öteki sözcükler."""
    ibanlar = []
    for e in _IBAN_YAZIMI.finditer(c.metin):
        try:
            ibanlar.append(iban.dogrula(e.group(0)))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"cümledeki IBAN okunamadı ({hata.kod})") from None
    kalan = _BITISIK.sub(" ", _TAM.sub(" ", _IBAN_YAZIMI.sub(" ", c.metin)))
    numaralar = tuple(re.sub(r"\D", "", n) for n in _NUMARA.findall(kalan))
    duz = HAREKET_YOK.sub(" ", duz_yazi(_YILSIZ.sub(" ", _NUMARA.sub(" ", kalan))))
    birimler = frozenset(_PARA_SOZCUKLERI[s] for s in _PARA_SOZCUGU.findall(duz))
    diger = tuple(s for s in re.findall(r"[^\W\d_]+", _PARA_SOZCUGU.sub(" ", duz)) if s not in _GENEL)
    return HesapIsareti(tuple(dict.fromkeys(ibanlar)), birimler, numaralar, diger)
