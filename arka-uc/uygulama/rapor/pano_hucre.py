"""
Pano dönem raporunun hücre kuralları (T-69; görünüm T-57).

- Sayılar pano_donem.donem_analizi'nden METİN gelir ("87.3", "2026-09-23"); burada yalnız hücreye çevrilir, hesap yapılmaz:
  yüzde metni → yüzde hücresi (0.873), ISO gün → gerçek tarih hücresi, dönem yazısı "GG.AA.YYYY".
- Oran ve sayı sütunlarında Excel'in kendi veri çubuğu (koşullu biçim): hücrenin değeri ve formülü yoktur, değişmez; ekrandaki
  çubukların karşılığı. Renkler ekrandaki çubuklarla aynı (Tailwind 4): OK oranı emerald-500 (DonemGrafigi, DonemKirilimlari),
  fark dağılımı rose-400, açık kalem yaşı amber-400. Çubuk düz dolgulu ve çerçevesizdir (Excel 2010 uzantısı, cubuk.py).
- Oran çubuğunun ölçeği sabit 0–%100: çubuk boyu oranın kendisi (ekrandaki gibi; en yükseğe göre ölçeklense %97 ile %99 aynı boyda
  görünürdü). Oran çubuğu hücrenin en çok yarısını kaplar: sağdaki oran yazısı çubuğun üstüne binmesin (T-57 denetimi: yazı çubuğa
  biniyordu, "eski Excel" görünümü). Sayı çubuğu en büyük değere göre (ekrandaki dağılım çubukları gibi); en uzun sayı çubuğu
  hücrenin %85'i (sağdaki sayıya değmesin).
- Satır yoksa çubuk eklenmez: boş dönemde sayfaya başlıktan başka hiçbir şey girmez (test_pano_rapor boş dönemi böyle ölçer).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from openpyxl.formatting.rule import DataBarRule
from openpyxl.utils import get_column_letter

CUBUK_YESIL, CUBUK_KIRMIZI, CUBUK_AMBER = "00BC7D", "FF637E", "FFB900"  # emerald-500, rose-400, amber-400 (Tailwind 4)
ORAN_CUBUGU_EN_COK, SAYI_CUBUGU_EN_COK = 45, 85  # hücre genişliğinin yüzdesi ("100,0%" yazısına değmesin)


def yuzde(metin: object) -> Decimal | None:
    """Sunucunun yüzde metni ("87.3") → yüzde hücresi (0.873)."""
    return None if metin is None else Decimal(str(metin)) / Decimal(100)


def gun(metin: object) -> datetime | None:
    """ISO gün ("2026-09-23") → tarih hücresi; boş → None."""
    if not metin:
        return None
    t = date.fromisoformat(str(metin))
    return datetime(t.year, t.month, t.day)


def kisa(metin: object) -> str:
    """ISO gün → "GG.AA.YYYY" (dönem yazısı; iki dilde aynı, ekrandaki gibi)."""
    t = date.fromisoformat(str(metin))
    return f"{t.day:02d}.{t.month:02d}.{t.year}"


def veri_cubugu(ws, sutun: int, ilk: int, son: int, renk: str, oran: bool = True, en_cok: int | None = None,  # type: ignore[no-untyped-def]
                yazisiz: bool = False) -> None:
    """`sutun`un ilk..son satırlarına veri çubuğu. `oran`: ölçek 0–1 (yüzde hücresi); değilse 0–en büyük. `en_cok`: en uzun çubuk
    hücre genişliğinin yüzdesi. `yazisiz`: hücrenin değeri görünmez, yalnız çubuk (Özet'teki ilerleme çubuğu)."""
    if son < ilk:
        return
    # 🔴 T-57 son denetimi (29.09, Excel'de görüldü): ölçek "en büyük" iken bütün sayılar 0 ise Excel her satıra yarım boy çubuk
    # çiziyordu; "0" yazan satırda çubuk, olmayan bir değeri varmış gibi gösterir. Böyle tabloya çubuk konmaz.
    if not oran and not any(isinstance(d, (int, float)) and d > 0 for d in (ws.cell(row=r, column=sutun).value for r in range(ilk, son + 1))):
        return
    harf = get_column_letter(sutun)
    en_cok = en_cok or (ORAN_CUBUGU_EN_COK if oran else SAYI_CUBUGU_EN_COK)
    kural = DataBarRule(start_type="num", start_value=0, end_type="num" if oran else "max", end_value=1 if oran else None,
                        color=f"FF{renk}", minLength=0, maxLength=en_cok, showValue=None if not yazisiz else False)
    ws.conditional_formatting.add(f"{harf}{ilk}:{harf}{son}", kural)
