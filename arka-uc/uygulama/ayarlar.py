"""
Ayarlar — ortam değişkenlerinden okunur (tek kutuda compose verir, geliştirmede .env).

Gizli değerler (veritabanı şifresi, ilk yönetici şifresi) koda yazılmaz. Zorunlu ayar yoksa ya da bir değer
geçersizse uygulama açılışta açık hata verir; sessizce varsayılanla çalışmaz.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


class AyarEksik(RuntimeError):
    """Zorunlu bir ortam değişkeni yok ya da değeri geçersiz."""


@dataclass(frozen=True)
class Ayarlar:
    veritabani_url: str
    oturum_suresi_dk: int = 480
    sifre_maliyeti: int = 12
    cerez_guvenli: bool = False
    ilk_yonetici_kullanici: str = ""
    ilk_yonetici_sifre: str = ""
    kilit_esigi: int = 5
    kilit_suresi_dk: int = 15
    dosya_en_cok_mb: int = 50  # kapıdaki (nginx) sınırla aynı; bu ikinci kat
    marka_klasoru: str = ""  # kurum logosu (logo.png) buradan okunur; Excel raporuna girer (T-41). Boşsa logo yok.
    arayuz_klasoru: str = ""  # T-40 masaüstü paketi: derlenmiş ekran (arayuz/dist) buradan sunulur. Kutuda boş (ekranı kapı sunar).
    # T-42 işlem mutabakatı (vadeli mevduat listesi + kredi/döviz "bugün işlem yok" beyanı). Yeni özellik KAPALI başlar (AGENTS
    # kural 8): kapalıyken okuma, çalıştırma, API gövdeleri ve rapor bugünküyle birebir aynıdır. Değer istek boyunca islem_ayari.py'den okunur.
    islem_mutabakati: bool = False


def _tam_sayi(kaynak: Mapping[str, str], ad: str, varsayilan: int, en_az: int, en_cok: int) -> int:
    ham = kaynak.get(ad, "").strip()
    if not ham:
        return varsayilan
    if not ham.isdigit() or not en_az <= int(ham) <= en_cok:
        raise AyarEksik(f"{ad} geçersiz: {en_az}–{en_cok} arası tam sayı olmalı")
    return int(ham)


def _evet_hayir(kaynak: Mapping[str, str], ad: str, varsayilan: bool) -> bool:
    ham = kaynak.get(ad, "").strip().lower()
    if not ham:
        return varsayilan
    if ham in ("true", "1", "evet"):
        return True
    if ham in ("false", "0", "hayir", "hayır"):
        return False
    raise AyarEksik(f"{ad} geçersiz: true ya da false olmalı")


def ayarlari_oku(ortam: Mapping[str, str] | None = None) -> Ayarlar:
    """Ortamdan ayarları okur. Testlerde `ortam` ile sözlük verilir."""
    kaynak = os.environ if ortam is None else ortam
    url = kaynak.get("VERITABANI_URL", "").strip()
    if not url:
        raise AyarEksik("VERITABANI_URL tanımlı değil (kutu/.env ya da ortam değişkeni)")
    return Ayarlar(
        veritabani_url=url,
        oturum_suresi_dk=_tam_sayi(kaynak, "OTURUM_SURESI_DAKIKA", 480, 5, 24 * 60),
        sifre_maliyeti=_tam_sayi(kaynak, "SIFRE_MALIYETI", 12, 10, 15),
        cerez_guvenli=_evet_hayir(kaynak, "OTURUM_CEREZ_GUVENLI", False),
        ilk_yonetici_kullanici=kaynak.get("ILK_YONETICI_KULLANICI", "").strip(),
        ilk_yonetici_sifre=kaynak.get("ILK_YONETICI_SIFRE", ""),
        kilit_esigi=_tam_sayi(kaynak, "GIRIS_KILIT_ESIGI", 5, 3, 20),
        kilit_suresi_dk=_tam_sayi(kaynak, "GIRIS_KILIT_DAKIKA", 15, 1, 24 * 60),
        dosya_en_cok_mb=_tam_sayi(kaynak, "DOSYA_EN_COK_MB", 50, 1, 200),
        marka_klasoru=kaynak.get("MARKA_KLASORU", "").strip(),
        arayuz_klasoru=kaynak.get("ARAYUZ_KLASORU", "").strip(),
        islem_mutabakati=_evet_hayir(kaynak, "ISLEM_MUTABAKATI", False),
    )
