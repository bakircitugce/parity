"""
Resimlerdeki yazı tipi (T-116) — gömülü belgenin simgesi (simge.py) ve T-Base görünüm resimleri (ekran_resmi.py) aynı yolu kullanır;
iki ayrı uygulama iki ayrı hata olmasın diye tek yerde.

Diskteki bir TrueType dosyası aranır (Pillow bilgisayarın yazı tipi klasörlerinde adıyla bulur): simge için önce Segoe UI (Windows;
Excel'in simge yazısı da budur), tablo resimleri için önce Calibri (T-Base'in ve Excel'in yazısı); ardından DejaVu Sans / Liberation Sans /
Noto Sans / Arial (Linux kutusu: fonts-dejavu-core, arka-uc/Dockerfile). Hiçbiri yoksa Pillow'un gömülü yazı tipi — 🔴 bu yazı tipi yalnız
ASCII harfleri taşır (Ç, Ğ, İ, Ş kutu olarak çıkıyordu, 03.10.2026); o durumda yazı ASCII'ye çevrilir (ascii_yazi: Ç→C, ğ→g, ı→i …;
başlıktaki — ve · da - ve . olur). Aynı makinede aynı girdi → aynı yazı tipi (önbellek) → aynı baytlar; makineden makineye yazı tipi,
dolayısıyla PNG değişebilir (kabul edilen: kanıt "aynı çalıştırma → aynı bayt" aynı sunucuda ölçülür).
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

from PIL import ImageFont

YAZI_TIPLERI = ("segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "NotoSans-Regular.ttf", "arial.ttf")  # simge
TABLO_YAZI_TIPLERI = ("calibri.ttf", *YAZI_TIPLERI)  # tablo resimleri: T-Base ve Excel'in yazısı Calibri; yoksa simgenin sırası
TABLO_KALIN_YAZI_TIPLERI = ("calibrib.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "NotoSans-Bold.ttf", "arialbd.ttf")
_ASCII_KARSILIKLARI = str.maketrans("çÇğĞıİöÖşŞüÜ—–·", "cCgGiIoOsSuU--.")


@lru_cache(maxsize=None)
def yazi_tipi(boy: int, adlar: tuple[str, ...] = YAZI_TIPLERI) -> tuple[ImageFont.FreeTypeFont, bool]:
    """(yazı tipi, Türkçe harf taşır mı). `adlar` sırasıyla diskte ilk bulunan TrueType; hiçbiri yoksa Pillow'un gömülüsü (yalnız
    ASCII, ikinci değer False)."""
    for ad in adlar:
        try:
            return ImageFont.truetype(ad, boy), True
        except OSError:
            continue
    return ImageFont.load_default(size=boy), False


def ascii_yazi(metin: str) -> str:
    """Gömülü yazı tipi için: Türkçe harfler ve başlık ayraçları ASCII karşılığına, kalan özel harfler ayrıştırılıp düşürülür,
    yazdırılamayan "?" olur."""
    duz = unicodedata.normalize("NFKD", metin.translate(_ASCII_KARSILIKLARI)).encode("ascii", errors="replace").decode("ascii")
    return "".join(c if c.isprintable() else "?" for c in duz)
