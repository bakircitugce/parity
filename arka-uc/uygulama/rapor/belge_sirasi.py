"""
Belgelerin sırası (T-189, Tuğçe 10.10 Word 1 madde 2) — standart Excel'e gömülen ekstreler (veri.gomulecek_dosyalar), kanıt paketinin
kaynak/ dosyaları (veri.kaynak_dosyalar: "<no>_" numarası bu sıraya göre) ve geniş raporun Dosyalar sayfası (veri.topla → excel.py)
hep AYNI sırayla: önce banka adı, aynı bankada IBAN, sonra dosya numarası. Eskiden dosya numarasıydı (yükleme sırası); Tuğçe
belgeyi bankasından arıyor.

- Banka adı hesap listesindeki banka tablosunun adıdır. Türkçe harfler doğru sıralansın diye ad önce ASCII eşine indirilir (İ→I, I→I,
  Ş→S, Ğ→G, Ç→C, Ö→O, Ü→U; küçükleri de), sonra casefold — `locale` kullanılmaz (sunucuda yerel ayar yok; Linux kutuda başka çıkardı).
  "İş Bankası" "Akbank"tan sonra "Ziraat"tan önce; "Şekerbank" S'de. Sade bir anahtar: Türk alfabesinin Ş > S kuralı aranmaz.
- Bankası olmayan belge (T-Base raporu, vadeli listesi, tanınmayan dosya, listede olmayan hesabın ekstresi) EN ÖNE: boş anahtar — T-Base
  raporu zaten günün ilk dosyasıdır; kendi aralarında dosya numarasıyla.
- Birden çok hesabı olan belge ilk (en küçük) IBAN'ına göre (`ilk_ekstre`; görünen adın bankası da odur — ekstre_adi.py).
- Dosya numarası son anahtar: iki belge hiç eşit olmaz → aynı girdi → aynı sıra (kanıt paketi bayt bayt aynı kalır).
`EkstreBilgisi` bir dosyadaki bir ekstrenin sıra (ve T-188'de ad) için gerekenleridir; veritabanından veri.py doldurur.
Saf modüldür: veritabanına dokunmaz.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable, Iterable, Sequence, TypeVar

T = TypeVar("T")
_TURKCE_HARFLER = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


@dataclass(frozen=True)
class EkstreBilgisi:
    """Bir dosyadaki bir ekstre: IBAN, kendi tarihi, para birimi (hesap listesindeki hesabınki — görünen ad için, T-188; listede olmayan
    hesapta ekstrenin kendi para birimi), hesap listesindeki bankası (listede olmayan hesapta kod ve ad boş)."""

    iban: str
    tarih: date
    para_birimi: str
    banka_kodu: str = ""
    banka_adi: str = ""


def turkce_harfsiz(metin: str) -> str:
    """Türkçe harfler ASCII eşine (İ→I, ı→i, Ş→S …); öteki karakterler olduğu gibi."""
    return (metin or "").translate(_TURKCE_HARFLER)


def sade_anahtar(metin: str) -> str:
    """Sıralama anahtarı: Türkçe harfler ASCII eşine, sonra casefold ("İş Bankası" → "is bankasi")."""
    return turkce_harfsiz(metin).casefold()


def ilk_ekstre(ekstreler: Sequence[EkstreBilgisi]) -> EkstreBilgisi | None:
    """Belgenin bankasını belirleyen ekstre: en küçük IBAN'lı (çok hesaplı belgede tek ve deterministik seçim); yoksa None."""
    return min(ekstreler, key=lambda e: e.iban) if ekstreler else None


def sira_anahtari(ekstreler: Sequence[EkstreBilgisi], dosya_no: int) -> tuple[str, str, int]:
    """(banka adı anahtarı, ilk IBAN, dosya numarası) — ekstresiz ya da bankası bilinmeyen belgede ilk iki parça boş (öne gelir)."""
    ilk = ilk_ekstre(ekstreler)
    if ilk is None or not ilk.banka_adi:
        return "", "", dosya_no
    return sade_anahtar(ilk.banka_adi), ilk.iban, dosya_no


def sirala(belgeler: Iterable[T], ekstreler: Callable[[T], Sequence[EkstreBilgisi]], dosya_no: Callable[[T], int]) -> list[T]:
    """Belgeleri banka → IBAN → dosya numarası sırasına koyar; `ekstreler` ve `dosya_no` belgeden o bilgiyi okur."""
    return sorted(belgeler, key=lambda b: sira_anahtari(ekstreler(b), dosya_no(b)))
