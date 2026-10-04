"""
Gömülü belgenin simgesi (T-116): Excel'in "simge olarak göster"inde görünen resim — xl/media/imageN.png (gomme.py).

96 × 72 piksel PNG (1 inç × 0,75 inç @ 96 dpi; sayfadaki çapa da 1 inç × 4 satır), beyaz zemin: ortada kıvrık köşeli belge
çizimi, üstünde uzantı yazısı (PDF / MSG / XLSX / TXT …; PDF kırmızı, ötekiler lacivert), altında dosya adı 1–2 satır (sığmayan
kesilir, sonuna "..." konur). Excel'in kendi simgesi programın simgesi + altında dosya adıdır; burada program yok, belge çizimi var.

Yazı tipi: yazi_tipi.py (ekran_resmi.py ile ortak) — diskteki TrueType (önce Segoe UI, Excel'in simge yazısı); hiçbiri yoksa Pillow'un
gömülü yazı tipi, 🔴 o yalnız ASCII taşır (Ç, Ğ, İ, Ş kutu çıkıyordu, 03.10.2026): ad ASCII'ye çevrilir. Deterministik: aynı girdi →
aynı baytlar (PNG'ye zaman damgası yazılmaz).
"""

from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from .yazi_tipi import ascii_yazi, yazi_tipi

GENISLIK, YUKSEKLIK = 96, 72
AD_BOYU, UZANTI_BOYU = 11, 9
SATIR_ARALIGI, AD_UST = 13, 41  # ad satırları 41 ve 54. piksellerden başlar (ikincisi 67'de biter)
KENAR = 2
_BELGE = (34, 2, 61, 37)  # belge çiziminin dikdörtgeni (sol, üst, sağ, alt); üst sağ köşesi kıvrık
_KIVRIM = 8
_CIZGI, _ZEMIN = (90, 90, 90), (246, 246, 246)
_PDF_RENGI, _BELGE_RENGI, _AD_RENGI = (179, 38, 30), (11, 37, 69), (0, 0, 0)


def uzanti_yazisi(ad: str, tur: str) -> str:
    """Belgenin üstündeki kısa yazı: dosya uzantısı büyük harfle (en çok 4 harf); uzantı yoksa PDF nesnesinde PDF, ötekinde boş."""
    govde, nokta, uzanti = ad.rpartition(".")
    if nokta and govde and 1 <= len(uzanti) <= 4 and uzanti.isalnum():
        return uzanti.upper()
    return "PDF" if tur == "pdf" else ""


def ad_satirlari(ad: str, yazi: ImageFont.FreeTypeFont | ImageFont.ImageFont, en: int) -> list[str]:
    """Adı `en` piksele sığan en çok iki satıra böler; ikinciye sığmayan kısım kesilir ve sonuna "..." konur."""
    satirlar: list[str] = []
    kalan = ad
    for son_satir in (False, True):
        if not kalan:
            break
        if son_satir and yazi.getlength(kalan) > en:
            kalan = kalan[:-1]
            while kalan and yazi.getlength(kalan + "...") > en:
                kalan = kalan[:-1]
            satirlar.append(kalan + "...")
            break
        kes = len(kalan)
        while kes > 1 and yazi.getlength(kalan[:kes]) > en:
            kes -= 1
        if kes < len(kalan):  # sığmadı: satırın ikinci yarısında boşluk/alt çizgi/tire varsa ondan sonra böl (kelime bölünmesin)
            ayrac = max(kalan.rfind(a, kes // 2, kes) for a in " _-")
            kes = ayrac + 1 if ayrac > 0 else kes
        satirlar.append(kalan[:kes])
        kalan = kalan[kes:]
    return satirlar


def simge_png(ad: str, tur: str) -> bytes:
    """96×72 PNG: belge çizimi + uzantı + dosya adı. `tur`: "pdf" ya da "paket" (uzantısız adda yazıyı belirler)."""
    resim = Image.new("RGB", (GENISLIK, YUKSEKLIK), (255, 255, 255))
    cizim = ImageDraw.Draw(resim)
    sol, ust, sag, alt = _BELGE
    cizim.polygon([(sol, ust), (sag - _KIVRIM, ust), (sag, ust + _KIVRIM), (sag, alt), (sol, alt)], fill=_ZEMIN, outline=_CIZGI)
    cizim.polygon([(sag - _KIVRIM, ust), (sag - _KIVRIM, ust + _KIVRIM), (sag, ust + _KIVRIM)], fill=(220, 220, 220), outline=_CIZGI)
    for y in (14, 19, 24):  # belgedeki satır çizgileri
        cizim.line([(sol + 5, y), (sag - 5, y)], fill=(170, 170, 170))
    uzanti_yazi, turkce = yazi_tipi(UZANTI_BOYU)
    uzanti = uzanti_yazisi(ad, tur)
    if uzanti:
        en = uzanti_yazi.getlength(uzanti)
        cizim.text(((sol + sag) / 2 - en / 2, alt - 11), uzanti, fill=_PDF_RENGI if uzanti == "PDF" else _BELGE_RENGI, font=uzanti_yazi)
    ad_yazi, turkce = yazi_tipi(AD_BOYU)
    for i, satir in enumerate(ad_satirlari(ad if turkce else ascii_yazi(ad), ad_yazi, GENISLIK - 2 * KENAR)):
        cizim.text((GENISLIK / 2 - ad_yazi.getlength(satir) / 2, AD_UST + i * SATIR_ARALIGI), satir, fill=_AD_RENGI, font=ad_yazi)
    akis = io.BytesIO()
    resim.save(akis, "PNG", optimize=False)
    return akis.getvalue()
