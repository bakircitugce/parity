"""
Başlatıcı penceresinin çizimleri (Mehmet 20.11 "işte bu olsun": tam lacivert pencere, SAP · T-Base · banka çizgileri Parity işaretinde
buluşur — docs/tasarim/baslatici önizlemesindeki B). Yalnız resim üretir (Pillow); pencereyi baslatici_pencere.py kurar.

Neden resim: Tk'nın kendi çizgisi ve köşesi yumuşatılmıyor (tırtıklı); zemin, kutular, düğmeler ve çizgiler Pillow'la büyük çizilip
küçültülür. Yazılar resme girmez — Tk yazar (Windows'un net yazısı). Düğme resmi arkasındaki zeminin parçasıyla birleştirilir: köşede
renk farkı kalmaz, Tk'nın saydamlık desteğine dayanılmaz. Bütün ölçüler 96 dpi'de piksel; `o` ekranın ölçeği (125 % → 1,25).

Sahnenin hâlleri — hareket bir şey anlatır: açılırken çizgiler akar (kesik çizgi kayar), çalışırken buluşmuş durur, kapanırken söner,
açılamazsa banka çizgisi kırmızı ve kopuk kalır, ilk açılışta noktalı (henüz bağlanmadı).
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from isaret import Renkler, rgba

KAT = 4  # yumuşak kenar: büyük çiz, küçült
GENISLIK = 520
SAHNE_YUKSEKLIGI = 112
ALT_SERIT = 34
CIZGI_Y = (30, 56, 82)  # SAP, T-BASE, BANKA
ISARET_X, ISARET_Y, ISARET_BOY = 206, 32, 48
KIRMIZI = "#FF8A80"
KARE_SAYISI = 8  # açılış akışının kare sayısı (kesik çizgi bir döngüde 16 px kayar)


def px(n: float, o: float) -> int:
    return round(n * o)


def karisim(on: str, arka: str, oran: float) -> str:
    """Saydam rengin düz karşılığı (Tk yazısı saydamlık bilmez): `on` rengi `oran` kadar, `arka` üstünde."""
    a, b = rgba(on), rgba(arka)
    return "#%02X%02X%02X" % tuple(round(a[i] * oran + b[i] * (1 - oran)) for i in range(3))


def zemin(genislik: int, yukseklik: int, renkler: Renkler, alt_serit: int) -> Image.Image:
    """Yukarıdan aşağı ana → anaKoyu; altta güven notunun koyu şeridi ve üstünde ince çizgi."""
    ust, alt = rgba(renkler.ana), rgba(renkler.ana_koyu)
    resim = Image.new("RGB", (genislik, yukseklik))
    cizim = ImageDraw.Draw(resim)
    for y in range(yukseklik):
        t = y / max(1, yukseklik - 1)
        cizim.line([(0, y), (genislik, y)], fill=tuple(round(ust[i] + (alt[i] - ust[i]) * t) for i in range(3)))
    serit = Image.new("RGBA", (genislik, alt_serit), (0, 0, 0, 41))  # %16 siyah
    ImageDraw.Draw(serit).line([(0, 0), (genislik, 0)], fill=(255, 255, 255, 26))
    resim.paste(serit, (0, yukseklik - alt_serit), serit)
    return resim


def yuvarlak(genislik: int, yukseklik: int, yaricap: float, dolgu: tuple, cizgi: tuple | None = None, kalinlik: float = 1) -> Image.Image:
    """Yumuşak kenarlı yuvarlak köşeli kutu (saydam zeminde)."""
    n = Image.new("RGBA", (genislik * KAT, yukseklik * KAT), (0, 0, 0, 0))
    ImageDraw.Draw(n).rounded_rectangle([0, 0, genislik * KAT - 1, yukseklik * KAT - 1], radius=yaricap * KAT, fill=dolgu,
                                        outline=cizgi, width=max(1, round(kalinlik * KAT)) if cizgi else 0)
    return n.resize((genislik, yukseklik), Image.LANCZOS)


def kutu_ekle(zemin_: Image.Image, x: int, y: int, genislik: int, yukseklik: int, yaricap: float, dolgu: tuple,
              cizgi: tuple | None = None) -> None:
    """Zemine yerinde kutu (bilgi kutusu, ilerleme izi) — zemin RGB, kutu saydam."""
    k = yuvarlak(genislik, yukseklik, yaricap, dolgu, cizgi)
    zemin_.paste(k, (x, y), k)


def ikon(ad: str, boy: int, renk: str) -> Image.Image:
    """Düğme simgeleri (16 birimlik çizim): dis (Parity'yi aç), yedek (Yedek al), kapat (Kapat), kilit (güven notu)."""
    n = boy * 8
    olc = n / 16
    resim = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    c = ImageDraw.Draw(resim)
    r = rgba(renk)
    k = max(1, round(1.6 * olc))

    def cizgi(*noktalar: float) -> None:
        c.line([(noktalar[i] * olc, noktalar[i + 1] * olc) for i in range(0, len(noktalar), 2)], fill=r, width=k, joint="curve")

    if ad == "dis":
        cizgi(9, 3, 13, 3, 13, 7)
        cizgi(13, 3, 7.5, 8.5)
        cizgi(12, 9.5, 12, 13, 3, 13, 3, 4, 6.5, 4)
    elif ad == "yedek":
        cizgi(8, 2.5, 8, 9.5)
        cizgi(5, 7, 8, 10, 11, 7)
        cizgi(3, 12.5, 13, 12.5)
    elif ad == "kapat":
        cizgi(8, 2.5, 8, 7.5)
        c.arc([3 * olc, 3.2 * olc, 13 * olc, 13.2 * olc], start=-50, end=230, fill=r, width=k)
    elif ad == "kilit":
        c.rounded_rectangle([3.5 * olc, 7 * olc, 12.5 * olc, 13.5 * olc], radius=1.5 * olc, outline=r, width=max(1, round(1.5 * olc)))
        c.arc([5.5 * olc, 2.5 * olc, 10.5 * olc, 9.5 * olc], start=180, end=360, fill=r, width=max(1, round(1.5 * olc)))
    return resim.resize((boy, boy), Image.LANCZOS)


DUGME_DOLGU = {  # (dolgu, çizgi) — hâl: normal, uzeri, basili
    "ana": {"normal": ((255, 255, 255, 255), None), "uzeri": ((233, 238, 248, 255), None), "basili": ((220, 228, 243, 255), None)},
    "ikincil": {"normal": ((255, 255, 255, 15), (255, 255, 255, 82)), "uzeri": ((255, 255, 255, 36), (255, 255, 255, 115)),
                "basili": ((255, 255, 255, 52), (255, 255, 255, 130))},
}


def dugme(zemin_parcasi: Image.Image, tur: str, hal: str, o: float, simge: Image.Image | None) -> Image.Image:
    """Düğmenin resmi, arkasındaki zemin parçasıyla birleşik (opak): yuvarlak kutu + soldaki simge. Yazıyı Tk yazar."""
    dolgu, cizgi = DUGME_DOLGU[tur][hal]
    g, y = zemin_parcasi.size
    resim = zemin_parcasi.convert("RGBA")
    k = yuvarlak(g, y, 10 * o, dolgu, cizgi, max(1.0, o))
    resim.alpha_composite(k)
    if simge is not None:
        resim.alpha_composite(simge, (px(14, o), (y - simge.size[1]) // 2))
    return resim.convert("RGB")


def nokta(renk: str, o: float, hale: float = 0.22) -> Image.Image:
    """Durum noktası: 10 px dolu daire + 4 px saydam hale (yeşil çalışıyor, amber açılıyor, gri kapanıyor, kırmızı açılamadı)."""
    boy = px(18, o)
    n = boy * KAT
    resim = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    c = ImageDraw.Draw(resim)
    c.ellipse([0, 0, n - 1, n - 1], fill=rgba(renk, round(255 * hale)))
    ic = n * 4 / 18
    c.ellipse([ic, ic, n - 1 - ic, n - 1 - ic], fill=rgba(renk))
    return resim.resize((boy, boy), Image.LANCZOS)


def _egri(y0: float, bitis: tuple[float, float] = (ISARET_X, 56)) -> list[tuple[float, float]]:
    """Etiketten işarete giden eğri (kübik Bézier; önizlemedeki yol: M80 y C140 y 150 56 206 56)."""
    p0, p1, p2, p3 = (80, y0), (140, y0), (150, bitis[1]), bitis
    noktalar = []
    for i in range(121):
        t = i / 120
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        noktalar.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return noktalar


def _kesik(noktalar: list[tuple[float, float]], acik: float, kapali: float, kayma: float) -> list[list[tuple[float, float]]]:
    """Çizgiyi kesik parçalara böler (`kayma` px öne kaydırılmış: akış)."""
    parcalar, simdiki, yol, donem = [], [], 0.0, acik + kapali
    for (x0, y0), (x1, y1) in zip(noktalar, noktalar[1:]):
        uzunluk = math.hypot(x1 - x0, y1 - y0)
        acik_mi = ((yol - kayma) % donem) < acik
        if acik_mi:
            simdiki = simdiki or [(x0, y0)]
            simdiki.append((x1, y1))
        elif simdiki:
            parcalar.append(simdiki)
            simdiki = []
        yol += uzunluk
    if simdiki:
        parcalar.append(simdiki)
    return parcalar


def sahne(durum: str, o: float, kare: int = 0) -> Image.Image:
    """Üst sahnenin çizgileri (saydam): durum calisiyor | acilis | kapaniyor | ilk | hata; `kare` açılış akışının karesi."""
    g, y = px(GENISLIK, o) * KAT, px(SAHNE_YUKSEKLIGI, o) * KAT
    resim = Image.new("RGBA", (g, y), (0, 0, 0, 0))
    c = ImageDraw.Draw(resim)
    olc = o * KAT
    kalinlik = max(1, round(2 * olc))
    saydamlik = {"calisiyor": 0.85, "acilis": 0.85, "kapaniyor": 0.3, "ilk": 0.5, "hata": 0.85}[durum]
    beyaz = (255, 255, 255, round(255 * saydamlik))
    for sira, y0 in enumerate(CIZGI_Y):
        noktalar = [(x * olc, yy * olc) for x, yy in _egri(y0)]
        if durum == "hata" and sira == 2:  # banka çizgisi kopuk ve kırmızı
            kirik = [(x * olc, yy * olc) for x, yy in _egri(y0, (146, 70))][:70]
            c.line(kirik, fill=rgba(KIRMIZI), width=kalinlik, joint="curve")
            x, yy = kirik[-1]
            r = 3 * olc
            c.ellipse([x - r, yy - r, x + r, yy + r], fill=rgba(KIRMIZI))
            continue
        if durum == "acilis":
            parcalar = _kesik(noktalar, 7 * olc, 9 * olc, kare * 16 / KARE_SAYISI * olc)
        elif durum == "ilk":
            parcalar = _kesik(noktalar, 3 * olc, 7 * olc, 0)
        else:
            parcalar = [noktalar]
        for parca in parcalar:
            c.line(parca, fill=beyaz, width=kalinlik, joint="curve")
    return resim.resize((px(GENISLIK, o), px(SAHNE_YUKSEKLIGI, o)), Image.LANCZOS)


def solgun(resim: Image.Image, oran: float) -> Image.Image:
    """Resmin saydamlığını `oran` kadar kısar (kapanırken işaret söner)."""
    kanal = resim.getchannel("A").point(lambda a: round(a * oran))
    yeni = resim.copy()
    yeni.putalpha(kanal)
    return yeni


def ilerleme_cubugu(genislik: int, yukseklik: int) -> Image.Image:
    """İlerleme izinin içinde gidip gelen beyaz çubuk."""
    return yuvarlak(genislik, yukseklik, yukseklik / 2, (255, 255, 255, 255))
