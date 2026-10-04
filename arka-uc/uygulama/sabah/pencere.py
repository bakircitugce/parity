"""
Gün penceresi (T-135) — hangi e-posta hangi güne: alınma zamanı [günün kendisinde POSTA_PENCERE_BASLANGIC, N. sonraki mutabakat gününde
POSTA_PENCERE_BITIS) aralığındaysa o günün e-postasıdır (yerel saat; N = POSTA_PENCERE_BITIS_GUNU, 0 = aynı gün).

- Varsayılan 00:00 → ertesi mutabakat günü 12:00 (ayarlar.py). Varsayım: banka gün sonu ekstresini aynı akşam ya da ertesi sabah
  gönderir; Tuğçe geliş saatini söyleyince ayarlanır (sabah/__init__.py varsayım 3). Tuğçe'nin Power Automate akışı da günü e-postanın
  GELİŞ gününe göre seçiyordu (docs/gercek-akis.md); belgenin kendi tarihi yine okuyucudan gelir, karşılaştırma onu kullanır (T-38).
- "Sonraki mutabakat günü" hafta sonunu ve tatili atlar, ay sonu gününü SAYAR (takvim.mutabakat_gunu_mu, T-105). Neden: yalnız iş
  günü sayılsa Cuma 30.10.2026'nın penceresi Pazartesi'ye uzar ve Cumartesi 31.10 (ay sonu) gününün ekstrelerini de 30.10'a çekerdi;
  mutabakat günüyle pencere Cumartesi 12:00'de biter.
- Pencereler üst üste binebilir (00:00 başlangıçta sabah gelen e-posta iki günün penceresindedir): bir e-posta TEK güne yüklenir —
  önce başlatılan gün alır (secim.py). Kesin bölme için BASLANGIC = BITIS verilir (12:00 → ertesi 12:00).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

from .. import takvim
from ..ayarlar import Ayarlar
from .kaynak import Pencere


def sonraki_mutabakat_gunu(tarih: date, tatiller: Iterable[date] = ()) -> date:
    """Verilen günden sonraki ilk mutabakat günü (iş günü ya da ay sonu günü)."""
    kume = set(tatiller)
    gun = tarih + timedelta(days=1)
    while not takvim.mutabakat_gunu_mu(gun, kume):
        gun += timedelta(days=1)
    return gun


def gun_penceresi(tarih: date, baslangic: time, bitis: time, bitis_gunu: int, tatiller: Iterable[date] = ()) -> Pencere:
    """Günün e-posta penceresi (bkz. dosya başı)."""
    kume = set(tatiller)
    son_gun = tarih
    for _ in range(bitis_gunu):
        son_gun = sonraki_mutabakat_gunu(son_gun, kume)
    return Pencere(datetime.combine(tarih, baslangic), datetime.combine(son_gun, bitis))


def ayardan(tarih: date, ayarlar: Ayarlar, tatiller: Iterable[date] = ()) -> Pencere:
    return gun_penceresi(tarih, ayarlar.posta_pencere_baslangic, ayarlar.posta_pencere_bitis, ayarlar.posta_pencere_bitis_gunu, tatiller)
