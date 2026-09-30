"""
IBAN yardımcıları — yazımı eşitleme ve ISO 13616 sağlama (mod 97) denetimi.

- Bankalar IBAN'ı dörtlü gruplarla basar ("TR33 0006 1005 ..."); rapor boşluksuz yazar. Karşılaştırma için ikisi de
  boşluksuz büyük harfe çevrilir (`esitle`). Boşluk ve harf dışında işaret varsa hata.
- `dogrula` biçimi, bilinen ülkelerde uzunluğu ve sağlama hanelerini denetler: tek hane yanlış okunmuş IBAN başka bir
  hesabın bakiyesini karşılaştırmaya sokmasın (sağlama bu hataların neredeyse hepsini yakalar).
- `sagla` örnek (uydurma) IBAN üretmek içindir: ülke + hesap kısmından doğru sağlama hanelerini hesaplar.
"""

from __future__ import annotations

import re

_BICIM = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
_BOSLUKLAR = re.compile(r"[\s  ]+")
# Bilinen ülke uzunlukları (ISO 13616 kaydından; gerektikçe eklenir)
UZUNLUK = {"TR": 26, "DE": 22, "GB": 22, "NL": 18, "FR": 27, "CH": 21, "AT": 20, "BE": 16, "IT": 27, "ES": 24, "LU": 20}


class IbanHatasi(ValueError):
    """IBAN geçersiz. `kod`: bicim · uzunluk · saglama."""

    def __init__(self, kod: str, mesaj: str) -> None:
        super().__init__(mesaj)
        self.kod = kod


def esitle(metin: str) -> str:
    """Boşlukları atar, büyük harfe çevirir (Türkçe "i" sorunu yok: IBAN'da yalnız ASCII harf olur)."""
    return _BOSLUKLAR.sub("", metin).upper()


def _kalan(iban: str) -> int:
    duzenli = iban[4:] + iban[:4]
    return int("".join(str(int(harf, 36)) for harf in duzenli)) % 97


def iban_gibi_mi(metin: str) -> bool:
    """Değer IBAN biçiminde mi (iki harf, iki hane, 11–30 karakter gövde)? Sağlama denetlenmez: "IBAN gibi görünen ama tutmayan"
    değer hata, hiç IBAN'a benzemeyen değer (banka hesap no) başka bir kimliktir (T-48)."""
    return bool(_BICIM.fullmatch(esitle(metin)))


def dogrula(metin: str) -> str:
    """Eşitlenmiş ve denetlenmiş IBAN'ı döner; geçersizse IbanHatasi."""
    iban = esitle(metin)
    if not _BICIM.fullmatch(iban):
        raise IbanHatasi("bicim", f"IBAN biçimi geçersiz: '{metin[:40]}'")
    beklenen = UZUNLUK.get(iban[:2])
    if beklenen is not None and len(iban) != beklenen:
        raise IbanHatasi("uzunluk", f"{iban[:2]} IBAN'ı {beklenen} karakter olmalı, {len(iban)} karakter")
    if _kalan(iban) != 1:
        raise IbanHatasi("saglama", f"IBAN sağlama haneleri tutmuyor: '{iban}' (yanlış okunmuş olabilir)")
    return iban


def sagla(ulke: str, hesap_kismi: str) -> str:
    """Ülke kodu + hesap kısmından (BBAN) sağlama haneleri doğru IBAN kurar (örnek veri üretimi için)."""
    taslak = f"{ulke.upper()}00{hesap_kismi.upper()}"
    haneler = 98 - _kalan(taslak)
    return dogrula(f"{ulke.upper()}{haneler:02d}{hesap_kismi.upper()}")


def grupla(iban: str) -> str:
    """Basılı yazım: dörtlü gruplar ("TR33 0006 1005 ...")."""
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))
