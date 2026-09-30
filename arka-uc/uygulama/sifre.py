"""
Şifre özeti — bcrypt. Şifrenin kendisi hiçbir yerde saklanmaz ve günlüğe yazılmaz.

- En az 12 karakter; bcrypt en çok 72 bayt işler (5.x sürümü fazlasında hata verir), daha uzun şifre kabul edilmez.
- Olmayan kullanıcıyla deneme de aynı maliyette bir karşılaştırma yapar; cevap süresinden kullanıcı adı tahmin edilemesin.
"""

from __future__ import annotations

from functools import lru_cache

import bcrypt

EN_KISA = 12
EN_UZUN_BAYT = 72


class SifreHatasi(ValueError):
    """Şifre kurala uymuyor (çok kısa ya da çok uzun)."""


def sifre_ozeti(sifre: str, maliyet: int) -> str:
    """Kurala uyan şifrenin bcrypt özetini döner; uymayan şifre SifreHatasi."""
    bayt = sifre.encode("utf-8")
    if len(sifre) < EN_KISA:
        raise SifreHatasi(f"şifre en az {EN_KISA} karakter olmalı")
    if len(bayt) > EN_UZUN_BAYT:
        raise SifreHatasi(f"şifre en çok {EN_UZUN_BAYT} bayt olabilir")
    return bcrypt.hashpw(bayt, bcrypt.gensalt(maliyet)).decode("ascii")


@lru_cache(maxsize=4)
def _sahte_ozet(maliyet: int) -> bytes:
    return bcrypt.hashpw(b"parity-olmayan-kullanici", bcrypt.gensalt(maliyet))


def sifre_dogru_mu(sifre: str, ozet: str | None, maliyet: int) -> bool:
    """Şifre özetle eşleşiyor mu? Özet yoksa (olmayan kullanıcı) yine aynı maliyette karşılaştırıp False döner."""
    bayt = sifre.encode("utf-8")
    uygun = len(bayt) <= EN_UZUN_BAYT
    hedef = ozet.encode("ascii") if ozet else _sahte_ozet(maliyet)
    try:
        eslesti = bcrypt.checkpw(bayt if uygun else b"", hedef)
    except ValueError:
        return False
    return eslesti and uygun and ozet is not None
