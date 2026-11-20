"""
Parity işareti ve masaüstü simgesi — tek çizim (Mehmet 20.11: "logo bu olsun" — lacivert kare, beyaz halkalar).

İşaret değişmedi: iç içe üç halka + ortak alan kurum renginde (arayuz/src/bilesenler/UrunIsareti.tsx ile aynı ölçüler, 48 birim).
Değişen sunuluş: simge dolu, yuvarlak köşeli lacivert bir karedir (marka.json'un ana → anaKoyu renkleri), halkalar beyaz. Neden: eski simge
şeffaf zeminde ince koyu çizgiydi; koyu görev çubuğunda ve 16–32 px'te kayboluyordu (docs/tasarim/baslatici önizlemesinde görüldü).
Her boy KENDİ ölçüsünde çizilir (küçük boyda çizgi kalın, boşluk az); büyük resim küçültülmez — küçültülen ince çizgi bulanıklaşıyordu.

Kullananlar: paketle.py (parity.ico — kurulum programı, kısayol, pencere simgesi), baslatici_cizim.py (başlatıcı penceresinin işareti).
Pillow ister (pakette arka uçla gelir).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

MERKEZLER = ((24, 16.5), (17.5, 27.75), (30.5, 27.75))  # 48 birimlik çizim alanı
YARICAP = 11
KAT = 8  # yumuşak kenar için her resim bu katla büyük çizilip küçültülür
ICO_BOYLARI = (16, 20, 24, 32, 40, 48, 64, 128, 256)


@dataclass(frozen=True)
class Renkler:
    """marka.json → renkler (ana, anaKoyu, kurum). Okunamazsa PMI'nın renkleri."""

    ana: str = "#1F3C84"
    ana_koyu: str = "#172C61"
    kurum: str = "#0074C0"


def rgba(hex_: str, saydamlik: int = 255) -> tuple[int, int, int, int]:
    h = hex_.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), saydamlik


def marka_renkleri(marka_json: Path) -> Renkler:
    """marka.json'daki renkler; dosya ya da alan yoksa varsayılan (sessiz değil: çağıran günlüğe yazabilir diye None dönmez)."""
    import json

    try:
        r = json.loads(marka_json.read_text(encoding="utf-8")).get("renkler", {})
    except (OSError, ValueError):
        return Renkler()
    return Renkler(r.get("ana", Renkler.ana), r.get("anaKoyu", Renkler.ana_koyu), r.get("kurum", Renkler.kurum))


def isaret_ciz(resim: Image.Image, sol: float, ust: float, kenar: float, halka: tuple, orta: tuple, kalinlik: float) -> None:
    """`resim` üstüne işaret: kutu (sol, üst, kenar) piksel; kalınlık 48 birimde."""
    olcek = kenar / 48
    w, h = resim.size
    kesisim = Image.new("L", (w, h), 255)
    for x, y in MERKEZLER:
        maske = Image.new("L", (w, h), 0)
        ImageDraw.Draw(maske).ellipse([sol + (x - YARICAP) * olcek, ust + (y - YARICAP) * olcek,
                                       sol + (x + YARICAP) * olcek, ust + (y + YARICAP) * olcek], fill=255)
        kesisim = ImageChops.multiply(kesisim, maske)
    resim.paste(Image.new("RGBA", (w, h), orta), (0, 0), kesisim)
    cizim = ImageDraw.Draw(resim)
    k = kalinlik * olcek
    for x, y in MERKEZLER:
        r = YARICAP * olcek + k / 2
        cx, cy = sol + x * olcek, ust + y * olcek
        cizim.ellipse([cx - r, cy - r, cx + r, cy + r], outline=halka, width=max(1, round(k)))


def isaret(boy: int, renkler: Renkler, halka: str = "#FFFFFF", kalinlik: float = 3.0) -> Image.Image:
    """Şeffaf zeminde boy × boy işaret (başlatıcı penceresinin lacivert sahnesi için beyaz halkalar)."""
    n = boy * KAT
    resim = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    isaret_ciz(resim, 0, 0, n, rgba(halka), rgba(renkler.kurum), kalinlik)
    return resim.resize((boy, boy), Image.LANCZOS)


def _olcu(boy: int) -> tuple[float, float, float]:
    """Boya göre (zemin boşluğu px, işaretin zemindeki payı, halka kalınlığı 48 birimde) — küçükte kalın çizgi, az boşluk."""
    if boy <= 20:
        return 0, 0.86, 5.2
    if boy <= 24:
        return 1, 0.84, 4.6
    if boy <= 40:
        return 1, 0.80, 4.0
    if boy <= 64:
        return boy * 0.04, 0.76, 3.4
    return boy * 0.04, 0.72, 3.0


def simge(boy: int, renkler: Renkler) -> Image.Image:
    """Lacivert kare simge: yuvarlak köşe (kenarın %22'si), yukarıdan aşağı ana → anaKoyu, beyaz halkalar, ortası kurum rengi."""
    bosluk, pay, kalinlik = _olcu(boy)
    n, b = boy * KAT, bosluk * KAT
    kenar = n - 2 * b
    resim = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ust_renk, alt_renk = rgba(renkler.ana), rgba(renkler.ana_koyu)
    dolgu = Image.new("RGBA", (n, n))
    cizim = ImageDraw.Draw(dolgu)
    for y in range(n):
        t = min(1.0, max(0.0, (y - b) / max(1.0, kenar)))
        cizim.line([(0, y), (n, y)], fill=tuple(round(ust_renk[i] + (alt_renk[i] - ust_renk[i]) * t) for i in range(3)) + (255,))
    sekil = Image.new("L", (n, n), 0)
    ImageDraw.Draw(sekil).rounded_rectangle([b, b, b + kenar - 1, b + kenar - 1], radius=kenar * 0.22, fill=255)
    resim.paste(dolgu, (0, 0), sekil)
    olcu = kenar * pay
    sol = b + (kenar - olcu) / 2
    isaret_ciz(resim, sol, sol + olcu * 0.02, olcu, rgba("#FFFFFF"), rgba(renkler.kurum), kalinlik)  # göz için hafif aşağı
    return resim.resize((boy, boy), Image.LANCZOS)


def ico_yaz(yol: Path, renkler: Renkler) -> None:
    """Çok boylu .ico: her boy kendi çizimiyle (Pillow append_images — küçültme yok)."""
    kareler = {boy: simge(boy, renkler) for boy in ICO_BOYLARI}
    kareler[256].save(yol, format="ICO", sizes=[(b, b) for b in ICO_BOYLARI], append_images=[kareler[b] for b in ICO_BOYLARI if b != 256])
