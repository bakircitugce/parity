"""
Belgeyi hesaba bağlama (T-48) — ekstre hesabını her banka aynı biçimde yazmaz; belge IBAN dışı bir kimlikle geldiğinde
hesap listesinden TEK hesaba bağlanır, bağlanamazsa insana düşer.

Kimlik biçimleri:
- Tam IBAN (örnek banka, MT940'ın çoğu): doğrudan hesap listesindeki IBAN (mod 97 sağlamalı).
- Banka hesap numarası (QNB, HSBC MT940 `:25:` — "9999-99999/81518844", "9999-99999/24389457-351"): hesap listesinin
  `hesap_no` kolonundan (hesap_kimligi tablosu; bir hesabın birden çok yazımı olabilir, `|` ile ayrılır). Eşleme boşluksuz,
  büyük harfle; belgedeki değerin kendisi, "/"tan sonrası ya da "/"tan sonrasının "-" öncesi listedeki değere eşitse aday.
- Maskeli IBAN (Garanti gövdesi "TR01 9999 9000 000* **** ***1 01"; Citi PDF'i yalnız son 2 hane "************************16"):
  `*` her hane yerine geçer; listedeki IBAN'lar desenle süzülür — ayrı liste gerekmez.
Bütün yollarda: belgenin bankası biliniyorsa (`Ekstre.banka_kodu`, ör. Citi "CITI") adaylar o bankanın hesaplarıyla sınırlanır
(listedeki banka kodu eşit ya da banka adında geçiyor; başka bankanın hesabına asla bağlanmaz), sonra aynı para biriminin
hesapları öne alınır; SIFIR ya da BİRDEN ÇOK aday kalırsa belge bağlanmaz (`eslesmeyen`), çalıştırma `hesap_eslesmedi` uyarısı
verir, karşılaştırmaya girmez — tahmin yok.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

import psycopg

from .okuyucular.ekstre import Ekstre

_BOSLUK = re.compile(r"\s+")


@dataclass(frozen=True)
class Aday:
    hesap_id: int
    iban: str
    para_birimi: str
    banka_kodu: str
    banka_adi: str = ""


@dataclass(frozen=True)
class Eslesme:
    """Bir ekstrenin hesaba bağlanma sonucu: `ekstre` IBAN'ı doldurulmuş kopya (bağlandıysa); `adaylar` bulunanlar."""

    ekstre: Ekstre
    durum: str  # iban · tek · yok · coklu
    adaylar: tuple[Aday, ...] = ()

    @property
    def bagli(self) -> bool:
        return self.durum in ("iban", "tek")


def normalle(deger: str) -> str:
    return _BOSLUK.sub("", deger).upper()


def hesap_no_yazimlari(deger: str) -> set[str]:
    """Belgedeki hesap kimliğinin listede aranacak yazımları: kendisi, '/' sonrası, '/' sonrasının '-' öncesi."""
    d = normalle(deger)
    yazimlar = {d}
    if "/" in d:
        son = d.rsplit("/", 1)[-1]
        yazimlar.add(son)
        if "-" in son:
            yazimlar.add(son.split("-", 1)[0])
    return {y for y in yazimlar if y}


def maskeli_desen(maskeli: str) -> re.Pattern[str] | None:
    """Maskeli IBAN ("TR01 9999 9000 000* **** ***1 01", Citi "************************16") → tam IBAN'ı süzen desen;
    maske yoksa None. Baştan sona maskeli desen (yalnız son haneler bilinir) çok hesabı süzer: banka ve para birimi daraltır."""
    d = normalle(maskeli)
    if "*" not in d:
        return None
    return re.compile("^" + "".join("[A-Z0-9]" if ch == "*" else re.escape(ch) for ch in d) + "$")


def _adaylar(bag: psycopg.Connection, kosul: str, parametreler: tuple) -> list[Aday]:
    return [Aday(*s) for s in bag.execute(
        "SELECT DISTINCT h.id, h.iban, h.para_birimi, b.kod, b.ad FROM hesap h JOIN banka b ON b.id = h.banka_id "
        f"WHERE h.etkin AND {kosul} ORDER BY h.id", parametreler).fetchall()]


def bankaya_daralt(adaylar: list[Aday], banka_kodu: str) -> list[Aday]:
    """Belgenin bankası biliniyorsa yalnız o bankanın hesapları kalır (listedeki banka kodu eşit ya da banka adında geçiyor,
    büyük/küçük harf gözetilmez); hiçbiri uymuyorsa boş — başka bankanın hesabına bağlanmaz."""
    ipucu = banka_kodu.strip().lower()
    if not ipucu:
        return adaylar
    return [a for a in adaylar if a.banka_kodu.lower() == ipucu or ipucu in a.banka_adi.lower()]


def hesap_no_adaylari(bag: psycopg.Connection, hesap_no: str) -> list[Aday]:
    yazimlar = sorted(hesap_no_yazimlari(hesap_no))
    if not yazimlar:
        return []
    return _adaylar(bag, "EXISTS (SELECT 1 FROM hesap_kimligi k WHERE k.hesap_id = h.id AND k.tur = 'hesap_no' AND k.deger = ANY(%s))",
                    (yazimlar,))


def maskeli_iban_adaylari(bag: psycopg.Connection, maskeli: str) -> list[Aday]:
    desen = maskeli_desen(maskeli)
    if desen is None:
        return []
    return [a for a in _adaylar(bag, "true", ()) if desen.match(a.iban)]


def _daralt(adaylar: list[Aday], para_birimi: str) -> list[Aday]:
    """Birden çok aday varsa belgenin para birimi ayırır (aynı hesap no'nun TRY ve USD kolları); yine çoksa hepsi kalır."""
    if len(adaylar) <= 1:
        return adaylar
    ayni = [a for a in adaylar if a.para_birimi == para_birimi]
    return ayni if ayni else adaylar


def esle(bag: psycopg.Connection, e: Ekstre) -> Eslesme:
    """Ekstreyi hesaba bağlar. IBAN'lı ekstre olduğu gibi kalır; IBAN'sız ekstre hesap no ya da maskeli IBAN ile TEK hesaba
    bağlanırsa IBAN'ı doldurulur; sıfır ya da birden çok adayda bağlanmaz."""
    if e.iban:
        if not e.para_birimi:  # belge para birimi yazmıyor (İş Bankası metin biçimi, T-52): listedeki hesabın para birimi; listede yoksa bağlanmaz
            adaylar = _adaylar(bag, "h.iban = %s", (e.iban,))
            if len(adaylar) == 1:
                return Eslesme(replace(e, para_birimi=adaylar[0].para_birimi), "iban", tuple(adaylar))
            return Eslesme(e, "yok", tuple(adaylar))
        return Eslesme(e, "iban")
    if not e.hesap_no:
        return Eslesme(e, "yok")
    adaylar = hesap_no_adaylari(bag, e.hesap_no) or maskeli_iban_adaylari(bag, e.hesap_no)
    adaylar = _daralt(bankaya_daralt(adaylar, e.banka_kodu), e.para_birimi)
    if len(adaylar) == 1:
        [aday] = adaylar
        return Eslesme(replace(e, iban=aday.iban), "tek", tuple(adaylar))
    return Eslesme(e, "coklu" if adaylar else "yok", tuple(adaylar))
