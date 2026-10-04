"""
T-Base görünüm resimleri (T-116) — standart Excel'deki ekran görüntülerinin yerine.

Tuğçe'nin Excel'inde "Daily Transactions - Screen" sayfasında T-Base ekranının resmi, Investment / Loan / FX sayfalarında T-Base
listelerinin ekran görüntüleri var. Parity'de T-Base ekranı yok; karar (ürün sahibi, 03.10.2026): T-Base dökümünün PARITY GÖRÜNÜMÜ resim
olarak konur. Resim bir T-Base ekran görüntüsü DEĞİLDİR ve öyle görünmez: başlığı "… — Parity görünümü" der (dürüstlük: yüklenen
dökümden Parity'nin kurduğu tablo). Sayfaya yerleştirme standart.py'de (openpyxl ws.add_image).

Üç resim:
- tbase_tablosu_png: günün hesapları — # · Bank · Branch · Currency · Account No · SAP Account No · TBASE Begin · TBASE End · SAP Begin ·
  SAP End; Daily Transactions sayfasıyla aynı kaynak alanları ve aynı yazım (standart_ortak.py'nin yardımcıları: TL, dörtlü boşluklu IBAN).
- vadeli_tablosu_png: T-Base vadeli listesi, okuyucunun 16 sütunu (islem_etiketleri.VADELI_KOLONLARI sırası), tarih gg/aa/yyyy.
- bos_liste_png: Loan / FX — yalnız başlık bandı, sütun başlıkları ve TEK durum satırı (cümle islem_etiketleri.ISLEM'den, Türkçe kalır;
  başlıklar T-Base'in dilinde).
Görünüm T-Base'e benzer sade ızgara: beyaz zemin, açık gri sütun başlığı bandı, ince gri çizgiler, 13 px Calibri (yoksa yazi_tipi.py'nin
sırası; gömülü yazı tipinde yazı ASCII'ye çevrilir). Sütun genişliği içeriğe göre, toplam en az 1100 px (eksik sütunlara eşit dağıtılır),
satır 22 px. Tutarlar Türkçe yazımla (para.tutar_yaz: "1.234,56") sağa dayalı; boş hücre boş kalır (sıfır yazılmaz). Deterministik:
zaman damgası yok, aynı girdi → aynı baytlar (aynı makinede). Resme yazılan hücre yazıları tbase_satirlari / vadeli_satirlari ile
ayrıca alınır: yazım testi resimden harf okumadan yapılır.
"""

from __future__ import annotations

import io
import math
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

from ..para import tutar_coz, tutar_yaz
from .islem_etiketleri import VADELI_KOLONLARI
from .standart_islem import tarih_yazisi
from .standart_ortak import iban_bosluklu, tbase_para_birimi
from .veri import RaporVerisi
from .yazi_tipi import TABLO_KALIN_YAZI_TIPLERI, TABLO_YAZI_TIPLERI, ascii_yazi, yazi_tipi

GORUNUM = "Parity görünümü"
TBASE_SUTUNLARI = ("#", "Bank", "Branch", "Currency", "Account No", "SAP Account No", "TBASE Begin", "TBASE End", "SAP Begin", "SAP End")
_TBASE_SAGA = frozenset({0, 5, 6, 7, 8, 9})  # #, SAP Account No ve tutarlar sağa dayalı (T-Base'de sayı hücreleri)
_VADELI_SAGA = frozenset({0, 7, 9, 10, 11, 12, 13, 14, 15})  # Active, Amount, oran ve tutarlar
YAZI_BOYU, SATIR_YUKSEKLIGI, BASLIK_BANDI, SUTUN_BASLIGI = 13, 22, 30, 24
EN_AZ_GENISLIK, KENAR, HUCRE_PAYI, EN_AZ_SUTUN = 1100, 8, 10, 40
_BEYAZ, _BASLIK_ZEMINI, _CIZGI = (255, 255, 255), (242, 242, 242), (200, 200, 200)
_YAZI, _BASLIK_YAZISI, _DURUM_YAZISI = (0, 0, 0), (40, 40, 40), (70, 70, 70)


def baslik(ad: str, *ekler: str) -> str:
    """Resmin üst satırı: "<ad> — Parity görünümü · ek · ek" (boş ek yazılmaz)."""
    return " · ".join((f"{ad} — {GORUNUM}", *(e for e in ekler if e)))


def _tutar(deger: object) -> str:
    """Sözleşmenin düz yazımı ("1234.56") → Türkçe yazım ("1.234,56"); boş → boş (sıfır değil)."""
    return "" if deger in (None, "") else tutar_yaz(tutar_coz(str(deger), "en"), "tr")


def _yazi(deger: object) -> str:
    return "" if deger is None else str(deger).strip()


def tbase_satirlari(veri: RaporVerisi) -> list[list[str]]:
    """Resme yazılan satırlar (TBASE_SUTUNLARI sırasında): Daily Transactions sayfasıyla aynı kaynak alanları ve aynı yazım."""
    satirlar = []
    for sira, s in enumerate(veri.sonuclar, start=1):
        h, k = s["hesap"], s["kaynak"]  # type: ignore[index]
        satirlar.append([str(sira), _yazi(k.get("bankaMetni") or h.get("banka")), _yazi(k.get("sube")), tbase_para_birimi(str(h["paraBirimi"])),  # type: ignore[union-attr]
                         iban_bosluklu(str(h["iban"])), _yazi(k.get("sapHesapNo")), _tutar(k.get("tbaseAcilis")), _tutar(s["tbase"]),  # type: ignore[union-attr]
                         _tutar(k.get("sapAcilis")), _tutar(s["sap"])])  # type: ignore[union-attr]
    return satirlar


def vadeli_satirlari(satirlar: Sequence[dict[str, object]]) -> list[list[str]]:
    """Resme yazılan vadeli satırları (VADELI_KOLONLARI sırasında), Investment sayfasıyla aynı yazım: Active olduğu gibi ("0" dahil),
    IBAN dörtlü boşluklu, TL, tarih gg/aa/yyyy, tutarlar Türkçe yazımla (yardımcılar sayfayla tek kaynak: standart_ortak / _islem)."""
    sonuc = []
    for s in satirlar:
        hesap = s.get("hesap") or {}
        tarih = [_yazi(tarih_yazisi(s.get(alan))) for alan in ("islemTarihi", "valorTarihi", "vadeTarihi")]
        tutar = [_tutar(s.get(alan)) for alan in ("anapara", "faizOrani", "faiz", "stopaj", "digerVergi", "fon", "netKazanc", "donusTutari")]
        sonuc.append([_yazi(s.get("aktif")), _yazi(s.get("banka")), iban_bosluklu(str(hesap.get("iban") or s.get("iban") or "")),  # type: ignore[union-attr]
                      tbase_para_birimi(str(s.get("paraBirimi") or "")), _yazi(s.get("tur")), tarih[0], tarih[1], tutar[0], tarih[2], *tutar[1:]])
    return sonuc


def _yazi_tipleri() -> tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont, bool]:
    """(düz, kalın, Türkçe harf taşır mı). Kalın bulunmazsa düz yazı tipi kalın yerine de kullanılır (karışık yazı tipi olmasın)."""
    duz, turkce = yazi_tipi(YAZI_BOYU, TABLO_YAZI_TIPLERI)
    kalin, kalin_var = yazi_tipi(YAZI_BOYU, TABLO_KALIN_YAZI_TIPLERI)
    return duz, (kalin if kalin_var else duz), turkce


def _genislikler(sutunlar: Sequence[str], satirlar: Sequence[Sequence[str]], duz: ImageFont.FreeTypeFont, kalin: ImageFont.FreeTypeFont,
                 en_az_toplam: int) -> list[int]:
    """Sütun genişlikleri (px): en geniş yazı (başlık kalın) + iki yan pay, en az EN_AZ_SUTUN. Toplam `en_az_toplam`dan azsa eksik
    sütunlara eşit dağıtılır (kalan piksel soldan)."""
    genislikler = []
    for j, b in enumerate(sutunlar):
        en = max([kalin.getlength(b), *(duz.getlength(satir[j]) for satir in satirlar)])
        genislikler.append(max(EN_AZ_SUTUN, math.ceil(en) + 2 * HUCRE_PAYI))
    eksik = en_az_toplam - 2 * KENAR - sum(genislikler)
    if eksik > 0:
        pay, kalan = divmod(eksik, len(genislikler))
        genislikler = [g + pay + (1 if j < kalan else 0) for j, g in enumerate(genislikler)]
    return genislikler


def _hucre_yaz(cizim: ImageDraw.ImageDraw, metin: str, x: int, genislik: int, y: int, yukseklik: int, yazi: ImageFont.FreeTypeFont,
               renk: tuple[int, int, int], saga: bool = False) -> None:
    """Yazı hücrede dikeyde ortalı; sola (pay kadar içeride) ya da sağa dayalı. Koordinatlar tam sayı (deterministik)."""
    if not metin:
        return
    cikinti, inis = yazi.getmetrics()
    sol = x + genislik - HUCRE_PAYI - math.ceil(yazi.getlength(metin)) if saga else x + HUCRE_PAYI
    cizim.text((sol, y + (yukseklik - (cikinti + inis)) // 2), metin, fill=renk, font=yazi)


def _tablo_png(ust_yazi: str, sutunlar: Sequence[str], satirlar: Sequence[Sequence[str]], saga: frozenset[int], durum: str = "") -> bytes:
    """Başlık satırı + açık gri sütun başlığı bandı + satırlar (ya da `durum`: sütunları aşan tek cümle satırı); ince ızgara."""
    duz, kalin, turkce = _yazi_tipleri()
    if not turkce:
        ust_yazi, durum = ascii_yazi(ust_yazi), ascii_yazi(durum)
        sutunlar, satirlar = [ascii_yazi(b) for b in sutunlar], [[ascii_yazi(h) for h in satir] for satir in satirlar]
    serbest = [math.ceil(kalin.getlength(ust_yazi)), math.ceil(duz.getlength(durum))]  # sütuna bağlı olmayan yazılar da sığsın
    genislikler = _genislikler(sutunlar, satirlar, duz, kalin, max(EN_AZ_GENISLIK, max(serbest) + 2 * HUCRE_PAYI + 2 * KENAR))
    satir_sayisi = len(satirlar) + (1 if durum else 0)
    en, boy = sum(genislikler) + 2 * KENAR, 2 * KENAR + BASLIK_BANDI + SUTUN_BASLIGI + satir_sayisi * SATIR_YUKSEKLIGI
    resim = Image.new("RGB", (en, boy), _BEYAZ)
    cizim = ImageDraw.Draw(resim)
    _hucre_yaz(cizim, ust_yazi, KENAR, en - 2 * KENAR, KENAR, BASLIK_BANDI, kalin, _BASLIK_YAZISI)
    sol, sag, ust = KENAR, en - KENAR - 1, KENAR + BASLIK_BANDI
    govde_ustu, alt = ust + SUTUN_BASLIGI, ust + SUTUN_BASLIGI + satir_sayisi * SATIR_YUKSEKLIGI
    cizim.rectangle([sol, ust, sag, govde_ustu], fill=_BASLIK_ZEMINI, outline=_CIZGI)
    cizim.rectangle([sol, ust, sag, alt], outline=_CIZGI)
    x = sol
    for j, (b, g) in enumerate(zip(sutunlar, genislikler)):
        _hucre_yaz(cizim, b, x, g, ust, SUTUN_BASLIGI, kalin, _YAZI, j in saga)
        for i, satir in enumerate(satirlar):
            _hucre_yaz(cizim, satir[j], x, g, govde_ustu + i * SATIR_YUKSEKLIGI, SATIR_YUKSEKLIGI, duz, _YAZI, j in saga)
        x += g
        if j < len(sutunlar) - 1:  # sütun ayracı: başlık bandı boyunca, satırlar varsa gövde boyunca da (durum cümlesi bölünmez)
            cizim.line([(x, ust), (x, govde_ustu if durum or not satirlar else alt)], fill=_CIZGI)
    for i in range(1, satir_sayisi):
        y = govde_ustu + i * SATIR_YUKSEKLIGI
        cizim.line([(sol, y), (sag, y)], fill=_CIZGI)
    if durum:
        _hucre_yaz(cizim, durum, sol, en - 2 * KENAR, govde_ustu, SATIR_YUKSEKLIGI, duz, _DURUM_YAZISI)
    akis = io.BytesIO()
    resim.save(akis, "PNG", optimize=False)
    return akis.getvalue()


def tbase_tablosu_png(veri: RaporVerisi) -> bytes:
    """"Daily Transactions - Screen" için: günün T-Base dökümünün Parity görünümü — başlık şirket kodu ve gün (gg.aa.yyyy) ile."""
    return _tablo_png(baslik("T-Base raporu", veri.sirket_kodu, f"{veri.tarih:%d.%m.%Y}"), TBASE_SUTUNLARI, tbase_satirlari(veri), _TBASE_SAGA)


def vadeli_tablosu_png(satirlar: Sequence[dict[str, object]], dosya_adi: str) -> bytes:
    """"Investment (Vadeli)" için: T-Base vadeli listesinin Parity görünümü — başlıkta listenin dosya adı."""
    return _tablo_png(baslik("T-Base Investment listesi", dosya_adi), VADELI_KOLONLARI, vadeli_satirlari(satirlar), _VADELI_SAGA)


def bos_liste_png(ust_yazi: str, sutunlar: Sequence[str], durum_cumlesi: str) -> bytes:
    """"Loan (Kredi)" / "FX (Döviz)" için: yalnız başlık, sütun başlıkları ve tek durum satırı (işlem yok beyanı ya da kontrol edilmedi)."""
    return _tablo_png(ust_yazi, sutunlar, [], frozenset(), durum=durum_cumlesi)
