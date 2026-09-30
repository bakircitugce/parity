"""
İşlem mutabakatı sayfalarının ortak parçaları (T-42) — "Investment (Vadeli)", "Loan (Kredi)", "FX (Döviz)" aynı iskelette:
başlık bloğu (logo A1; başlık, şirket, gün alt alta — Daily Transactions'la aynı yazı; Loan / FX'te C'de, üç kimlik sütunu tekrar eden
Investment'ta D'de), 5. satırda başlık bandı, liste yoksa ya da boşsa tablonun ilk satırında tek satırlık durum cümlesi. Hücre görünümü
T-57 stil katmanından (stil.py): ekrandaki durum renkleri, ızgarasız tablo, yazı tipi adları.

- Başlık bandının yüksekliği en uzun başlığın satır sayısından (stil.satir_sayisi; kalın yazı ~%10 geniş sayılır): uzun kontrol
  başlıkları ("Return (Amount + Interest − …)") kesilmeden sarılır. Başlık metnine satır sonu konmaz (makinece okunan başlık tek yazı).
- Durum cümlesi TEK hücrede, yazdırmada her kâğıtta tekrar eden sütunlardan SONRAKİ ilk sütunda (`sutun`) başlar ve sağdaki boş
  hücrelere taşar; satırın bütün tablo sütunları durumun açık tonunda. Tekrar eden sütuna konsaydı ikinci kâğıtta kesik tekrarlanırdı
  (Daily Transactions'ın toplam notunun kuralı).
- Tarih hücresi gerçek tarih (sözleşmede "YYYY-AA-GG"); görünen saat Türkiye saati (stil.yerel_saat), yazıda gg.aa.yyyy ss:dd.
"""

from __future__ import annotations

from datetime import datetime

from openpyxl.styles import Alignment

from .sayfa import logo_ekle, piksel
from .stil import TARIH_BICIMI, RaporStili, baslik_bandi, dolgu, durum_rengi, satir_sayisi, yazi, yerel_saat
from .veri import RaporVerisi

BASLIK_SATIRI = 5  # 1–3 başlık bloğu, 4 boşluk (Daily Transactions ile aynı)
_SATIR_PT, _KALIN_PAYI, _GIRINTI_PX = 13.5, 1.1, 12
_SOL = Alignment(horizontal="left", vertical="center")


def baslik_blogu(ws, veri: RaporVerisi, baslik: str, stil: RaporStili, logo: bytes | None, sutun: int = 3) -> None:  # type: ignore[no-untyped-def]
    """Logo A1'de (sayfada tek resim); `sutun`da (varsayılan C) 1. satır sayfanın başlığı, 2. şirket, 3. gün. Sütun genişlikleri önce
    verilmiş olmalı. `sutun` yazdırmada her kâğıtta tekrar eden sütunlardan SONRA olmalı: yazı sağdaki boş hücrelere taşar, tekrar eden
    sütundaysa öteki kâğıtlarda kesik tekrarlanır (🔴 T-42 önizlemesi, Excel PDF'i: Investment'ın 2. ve 3. kâğıdında "Vadeli Mevdı")."""
    logo_ekle(ws, logo)
    ust, orta, alt = (ws.cell(row=r, column=sutun) for r in (1, 2, 3))
    ust.value, orta.value = baslik, f"{veri.sirket_adi} ({veri.sirket_kodu})" if veri.sirket_kodu else ""
    alt.value = datetime(veri.tarih.year, veri.tarih.month, veri.tarih.day)
    ust.font, orta.font, alt.font = yazi(16, stil.marka.ana, kalin=True), stil.alt_baslik, stil.alt_baslik
    alt.number_format = TARIH_BICIMI
    for hucre in (ust, orta, alt):
        hucre.alignment = _SOL
    for satir, yukseklik in ((1, 24), (2, 17), (3, 17), (4, 10)):
        ws.row_dimensions[satir].height = yukseklik


def tablo_basligi(ws, basliklar: tuple[str, ...], stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """5. satır: başlıklar ve bandı; yükseklik en uzun sarılan başlığa göre (en az iki satır, Daily Transactions gibi)."""
    satirlar = 2
    for sutun, metin in enumerate(basliklar, start=1):
        ws.cell(row=BASLIK_SATIRI, column=sutun, value=metin)
        satirlar = max(satirlar, satir_sayisi(metin, (piksel(ws, sutun) - _GIRINTI_PX) / _KALIN_PAYI))
    baslik_bandi(ws, BASLIK_SATIRI, len(basliklar), stil, yukseklik=max(30, satirlar * _SATIR_PT + 3))


def durum_satiri(ws, satir: int, metin: str, kod: str, sutun: int, son: int, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Tek satırlık durum cümlesi: `sutun`da kalın, durum renginde; satırın 1..`son` sütunları durumun açık tonunda, altında çizgi.
    Bilinmeyen `kod` gri (stil.durum_rengi)."""
    yazi_rengi, _, ton = durum_rengi(kod)
    zemin = dolgu(ton)
    for s in range(1, son + 1):
        h = ws.cell(row=satir, column=s)
        h.fill, h.border = zemin, stil.satir_cizgisi
    h = ws.cell(row=satir, column=sutun, value=metin)
    h.font, h.alignment = yazi(10, yazi_rengi, kalin=True), Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[satir].height = 22


def tarih_degeri(iso: object) -> datetime | None:
    """Sözleşmenin "YYYY-AA-GG" tarihi → gerçek tarih hücresi (saatsiz); boş → None."""
    if iso in (None, ""):
        return None
    yil, ay, gun = (int(p) for p in str(iso)[:10].split("-"))
    return datetime(yil, ay, gun)


def saat_yazisi(zaman: object) -> str:
    """Cümle içindeki zaman: Türkiye saati, gg.aa.yyyy ss:dd (raporun saat hücreleriyle aynı görünüm, iki dilde)."""
    an = yerel_saat(zaman)
    return "" if an is None else f"{an:%d.%m.%Y %H:%M}"
