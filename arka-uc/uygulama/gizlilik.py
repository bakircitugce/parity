"""
Gizli bilgi ayıklama — günlüğe (log) yazılacak metinden şifreleri çıkarır.

🔴 GPT incelemesi (26.09.2026, bulgu 1): bozuk bağlantı adresinde sürücünün hata metni adresi olduğu gibi içeriyordu;
şifre günlüğe düşüyordu. Günlüğe yazılan her dış hata metni önce buradan geçer.

Üç katman: adres içindeki "kullanıcı:şifre@", anahtar biçimindeki "password=…", ve bilinen şifrenin kendisi
(adresten çözülür; yüzde kodlu hâli de aranır).
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

GIZLI = "***"

_ADRES_KIMLIGI = re.compile(r"(?P<on>[a-z][a-z0-9+.\-]*://[^:/@\s]*:)[^@\s]*@", re.IGNORECASE)
_ANAHTAR_SIFRE = re.compile(r"(?P<on>\bpassword\s*=\s*)('[^']*'|\"[^\"]*\"|\S+)", re.IGNORECASE)


def _adresteki_sifre(adres: str) -> str | None:
    try:
        return urlsplit(adres).password
    except ValueError:
        # Bozuk adres (ör. geçersiz kapı numarası): şifre çözülemez; desen katmanları yine çalışır
        return None


def gizli_ayikla(metin: str, adres: str = "") -> str:
    """`metin` içindeki şifreleri GIZLI ile değiştirir. `adres` verilirse içindeki şifre de ayrıca aranır."""
    temiz = _ADRES_KIMLIGI.sub(lambda m: m.group("on") + GIZLI + "@", metin)
    temiz = _ANAHTAR_SIFRE.sub(lambda m: m.group("on") + GIZLI, temiz)
    sifre = _adresteki_sifre(adres) if adres else None
    if sifre:
        for bicim in {sifre, unquote(sifre)}:
            if bicim:
                temiz = temiz.replace(bicim, GIZLI)
    return temiz
