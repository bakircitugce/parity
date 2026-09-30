"""
MT940 okuyucusu (T-22) — bankaların standart gün sonu ekstre biçimi (SWIFT MT940, düz metin).

Okunan alanlar (her biri belgedeki satırıyla, `Kaynak`):
  :20:  ekstrenin başı (bir dosyada birden çok ekstre olabilir; her :20: yeni ekstredir)
  :25:  hesap — IBAN ise ("BANKA/IBAN" yazımında son parça) mod 97 sağlaması tutmalı, tutmazsa OKUNAMADI; IBAN gibi
        görünmeyen değer (QNB/HSBC şube-müşteri/hesap no) `hesap_no` olarak taşınır, IBAN boş kalır; hesaba bağlama
        hesap listesinin `hesap_no` kolonuyla eslesme.py'de yapılır (T-48, T-34a/b)
  :60F: / :60M:  açılış bakiyesi — C (alacak, +) ya da D (borç, −), tarih YYAAGG, para birimi, tutar
  :61:  hareket — valör YYAAGG, isteğe bağlı kayıt tarihi AAGG, C / D / RC / RD (ters kayıt: RC borç, RD alacak), tutar,
        işlem türü, referans; ardından gelen :86: satır(lar)ı hareketin açıklamasıdır
  :62F: kapanış bakiyesi (zorunlu; ekstrenin tarihi ve para birimi buradan). :64: kullanılabilir bakiye okunmaz.
- Tutar yazımı MT940'ın kendi kuralıdır: ondalık ayracı virgül, binlik ayracı yok ("12345678,90", "100,"). Başka yazım,
  iki haneden fazla kuruş ya da boş tutar OKUNAMADI'dır — yuvarlama ve tahmin yok (float hiç kullanılmaz).
- SWIFT zarfı ({1:…}{2:…}{4: … -}) varsa atlanır; gönderen bankanın BIC'i blok 1'den banka adı yerine yazılır (yoksa boş).
- Açılış ve kapanışın para birimi farklıysa OKUNAMADI. Bankanın borç/alacak toplamı MT940'ta yoktur (doğrulamada "yapılamadı").
- Bir ekstrede :25:, :60F:/:60M: ya da :62F: birden çok kez ve farklı değerle geçiyorsa OKUNAMADI (sonuncusu sessizce
  alınmaz). 🔴 GPT incelemesi (27.09.2026, S1): sözlüğe son yazılan :62F: kalıyor, belgedeki çelişki görülmüyordu.
- Metin UTF-8 ya da Windows-1254 çözülür (metin.metin_coz); satır sonu CRLF ya da LF.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .. import iban
from ..metin import metin_coz
from .ekstre import Ekstre, Hareket, Kaynak
from .tablo import OkumaHatasi

AD, SURUM = "mt940", 1
_ETIKET = re.compile(r"^:(\d{2}[A-Z]?):(.*)$")
_BAKIYE = re.compile(r"^([CD])(\d{6})([A-Z]{3})(\S+)$")  # tutarın yazımını _tutar denetler (yanlış yazım "tutar" hatası)
_HAREKET = re.compile(r"^(\d{6})(\d{4})?(RC|RD|C|D)([A-Z]?)(\d[\d,]*)([NFS][A-Z0-9]{3})(.*)$")
_TUTAR = re.compile(r"^(\d+),(\d{0,2})$")
_BLOK1 = re.compile(r"\{1:F01([A-Z0-9]{12})")


@dataclass
class _Alan:
    etiket: str
    deger: str
    satir: int


@dataclass
class _Ekstre:
    satir: int
    alanlar: list[_Alan] = field(default_factory=list)


def _tutar(metin: str, satir: int) -> Decimal:
    e = _TUTAR.match(metin)
    if not e:
        raise OkumaHatasi("tutar", f"satır {satir}: MT940 tutarı okunamadı: '{metin[:20]}' (beklenen 1234,56)")
    return Decimal(f"{e.group(1)}.{(e.group(2) + '00')[:2]}")


def _tarih(yyaagg: str, satir: int) -> date:
    try:
        return date(2000 + int(yyaagg[:2]), int(yyaagg[2:4]), int(yyaagg[4:6]))
    except ValueError:
        raise OkumaHatasi("tarih", f"satır {satir}: tarih okunamadı: '{yyaagg}'") from None


def _bakiye(alan: _Alan) -> tuple[Decimal, date, str]:
    e = _BAKIYE.match(alan.deger.strip())
    if not e:
        raise OkumaHatasi("deger", f"satır {alan.satir}: :{alan.etiket}: bakiyesi okunamadı")
    tutar = _tutar(e.group(4), alan.satir)
    return (-tutar if e.group(1) == "D" else tutar), _tarih(e.group(2), alan.satir), e.group(3)


def _alanlar(metin: str) -> tuple[list[_Ekstre], str]:
    """Etiketli alanlara böler (devam satırları önceki alana eklenir); ekstreler :20: ile ayrılır. (ekstreler, BIC)"""
    blok = _BLOK1.search(metin)
    bic = f"{blok.group(1)[:8]}{blok.group(1)[9:12]}" if blok else ""
    ekstreler: list[_Ekstre] = []
    son: _Alan | None = None
    for no, satir in enumerate(metin.splitlines(), start=1):
        satir = satir.rstrip()
        if "{4:" in satir:
            satir = satir.split("{4:", 1)[1]
        if not satir or satir in ("-", "-}") or satir.startswith("{"):
            son = None
            continue
        e = _ETIKET.match(satir)
        if e:
            if e.group(1) == "20":
                ekstreler.append(_Ekstre(no))
            if not ekstreler:
                raise OkumaHatasi("deger", f"satır {no}: :20: olmadan :{e.group(1)}: alanı")
            son = _Alan(e.group(1), e.group(2), no)
            ekstreler[-1].alanlar.append(son)
        elif son is not None:
            son.deger += "\n" + satir
    return ekstreler, bic


def _hareket(alan: _Alan, sira: int) -> Hareket:
    ilk, _, ek = alan.deger.partition("\n")
    e = _HAREKET.match(ilk.strip())
    if not e:
        raise OkumaHatasi("deger", f"satır {alan.satir}: :61: hareket satırı okunamadı")
    valor = _tarih(e.group(1), alan.satir)
    kayit = None
    if e.group(2):
        yil = valor.year - (1 if int(e.group(2)[:2]) - valor.month > 6 else 0) + (1 if valor.month - int(e.group(2)[:2]) > 6 else 0)
        kayit = _tarih(f"{yil % 100:02d}{e.group(2)}", alan.satir)
    tutar = _tutar(e.group(5), alan.satir)
    isaret = -1 if e.group(3) in ("D", "RC") else 1
    referans = e.group(7).split("//", 1)[0].strip()
    return Hareket(sira, kayit or valor, valor, ek.strip(), referans[:100], isaret * tutar, None, Kaynak(alan.satir, 1))


def _tekil(ham: _Ekstre, etiketler: tuple[str, ...]) -> _Alan | None:
    """Ekstrede tek olması gereken alan (aynı anlama gelen etiketler birlikte: :60F: ile :60M: aynı ekstrede iki farklı
    açılış olamaz — GPT Y1); birden çok kez ve farklı değerle geçiyorsa OKUNAMADI."""
    gecisler = [a for a in ham.alanlar if a.etiket in etiketler]
    if len({a.deger.strip() for a in gecisler}) > 1:
        satirlar = ", ".join(f":{a.etiket}: satır {a.satir}" for a in gecisler)
        raise OkumaHatasi("deger", f"{'/'.join(':' + e + ':' for e in etiketler)} alanı ekstrede birden çok kez ve farklı ({satirlar})")
    return gecisler[0] if gecisler else None


def _ekstre(ham: _Ekstre, bic: str) -> Ekstre:
    hesap = _tekil(ham, ("25",))
    acilis_alani = _tekil(ham, ("60F", "60M"))
    kapanis_alani = _tekil(ham, ("62F",))
    for alan, ad in ((hesap, ":25: hesap"), (acilis_alani, ":60F: açılış"), (kapanis_alani, ":62F: kapanış")):
        if alan is None:
            raise OkumaHatasi("deger", f"satır {ham.satir}'deki ekstrede {ad} yok")
    hesap_iban, hesap_no = _hesap_kimligi(hesap)  # type: ignore[arg-type]
    acilis, _, acilis_pb = _bakiye(acilis_alani)  # type: ignore[arg-type]
    kapanis, tarih, para_birimi = _bakiye(kapanis_alani)  # type: ignore[arg-type]
    if acilis_pb != para_birimi:
        raise OkumaHatasi("deger", f"açılış ({acilis_pb}) ile kapanış ({para_birimi}) para birimi farklı")
    hareketler: list[Hareket] = []
    for alan in ham.alanlar:
        if alan.etiket == "61":
            hareketler.append(_hareket(alan, len(hareketler) + 1))
        elif alan.etiket == "86" and hareketler and not hareketler[-1].aciklama:
            onceki = hareketler[-1]
            hareketler[-1] = Hareket(onceki.sira, onceki.islem_tarihi, onceki.valor_tarihi, " ".join(alan.deger.split())[:500],
                                     onceki.referans, onceki.tutar, None, onceki.kaynak)
    kaynaklar = {"iban": Kaynak(hesap.satir, 1), "acilis": Kaynak(acilis_alani.satir, 1),  # type: ignore[union-attr]
                 "kapanis": Kaynak(kapanis_alani.satir, 1), "tarih": Kaynak(kapanis_alani.satir, 1),  # type: ignore[union-attr]
                 "para_birimi": Kaynak(kapanis_alani.satir, 1)}  # type: ignore[union-attr]
    return Ekstre(f"{AD}/{SURUM}", bic, hesap_iban, tarih, para_birimi, acilis, kapanis, tuple(hareketler), None, None, kaynaklar, hesap_no)


def _hesap_kimligi(hesap: _Alan) -> tuple[str, str]:
    """:25: alanından (IBAN, hesap no). IBAN gibi görünen değer (ülke + sağlama + gövde) doğrulanır: sağlaması tutmazsa OKUNAMADI —
    tek hane yanlış IBAN başka hesabın bakiyesini sokmasın. IBAN gibi görünmeyen değer (QNB "9999-99999/81518844", HSBC
    "9999-99999/24389457-351") bankanın hesap kimliğidir; IBAN boş kalır, hesaba bağlama hesap listesiyle yapılır (T-48)."""
    ham = hesap.deger.replace(" ", "").split("\n")[0]
    aday = ham.rsplit("/", 1)[-1]  # "BANKA/IBAN" yazımı
    if iban.iban_gibi_mi(aday):
        try:
            return iban.dogrula(aday), ""
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"satır {hesap.satir}: IBAN okunamadı ({hata.kod})") from None
    if not ham:
        raise OkumaHatasi("deger", f"satır {hesap.satir}: :25: hesap alanı boş")
    return "", ham.upper()


def oku(icerik: bytes) -> list[Ekstre]:
    """Dosyadaki bütün MT940 ekstreleri. Okunamayan bir alan varsa OkumaHatasi (belge OKUNAMADI; yarım okuma yok)."""
    metin = metin_coz(icerik)
    if metin is None:
        raise OkumaHatasi("dosya", "MT940 metni çözülemedi (UTF-8 ya da Windows-1254 değil)")
    ekstreler, bic = _alanlar(metin)
    if not ekstreler:
        raise OkumaHatasi("deger", "MT940 belgesinde ekstre (:20:) yok")
    return [_ekstre(e, bic) for e in ekstreler]
