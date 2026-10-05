"""
Günün e-posta aralıkları (T-135, T-168).

- Arama aralığı (arama_penceresi, T-168 — ürün sahibi 05.10.2026, Tuğçe'nin yöntemi: "4'ünün mutabakatı için 3, 4 ve 5'ine bakıyorum"):
  günün e-postaları önceki mutabakat gününün 00:00'ından şimdiye kadar (en çok ARAMA_SONRASI_GUN İŞ günü sonrasının sonuna kadar)
  gelenler arasında aranır; hangisinin bu güne ait olduğuna e-postanın İÇİNDEKİ ekstrenin sahibi olan gün karar verir (gun_karari.py).
  Sonradan gelen ya da bankadan sonradan istenen ekstre "E-postaları yeniden kontrol et" ile alınır; aralıktan da sonra geleni elle yüklenir.
  Sonu İŞ günüyle sayılır: 🔴 T-168 incelemesi (05.10.2026) — mutabakat günüyle sayılınca ay sonu Cumartesisinden önceki Cuma'nın
  (30.10.2026, 29.01.2027) aralığı Cumartesi biter, Pazartesi gelen Cuma ekstresi hiçbir güne girmezdi. Aralık ay sonu gününün
  e-postalarını da kapsar ama onları almaz: ay sonu belgesinin sahibi ay sonu günüdür (gun_karari.sahip_gunu).
- Geliş saati penceresi (gun_penceresi — eski kural, artık yalnız içinden tarih okunamayan e-posta için): alınma zamanı [günün kendisinde
  POSTA_PENCERE_BASLANGIC, N. sonraki mutabakat gününde POSTA_PENCERE_BITIS) aralığındaysa o günün e-postasıdır (yerel saat;
  N = POSTA_PENCERE_BITIS_GUNU, 0 = aynı gün). 🔴 Yalnız buna göre seçmek yanlıştı (1 Eylül denemesi, 05.10.2026): günün sabahı gelen
  e-postalarla önceki günün ekstreleri de güne giriyordu; bir gün önce gelen (Garanti) ya da geç gelen ekstre dışarıda kalıyordu.
- Varsayılan 00:00 → ertesi mutabakat günü 12:00 (ayarlar.py). Tuğçe'nin Power Automate akışı günü e-postanın GELİŞ gününe göre
  seçiyordu (docs/gercek-akis.md); Parity'de karar belgenin kendi tarihinin (T-38).
- Geliş saati penceresinin "sonraki mutabakat günü" hafta sonunu ve tatili atlar, ay sonu gününü SAYAR (takvim.mutabakat_gunu_mu,
  T-105). Neden: tarihsiz e-postada karar geliş saatinindir; yalnız iş günü sayılsa Cuma 30.10.2026'nın penceresi Pazartesi'ye uzar ve
  Cumartesi 31.10 (ay sonu) gününün e-postalarını da 30.10'a çekerdi; mutabakat günüyle pencere Cumartesi 12:00'de biter.
- Aralıklar üst üste biner (sabah gelen e-posta iki günün aralığındadır): bir e-posta TEK güne yüklenir — günü içindeki ekstrenin
  sahibidir; iki günün ekstresini taşıyan ya da tarihsiz e-postayı önce başlatılan gün alır (secim.py). Geliş saati penceresinde kesin
  bölme için BASLANGIC = BITIS verilir (12:00 → ertesi 12:00).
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


# T-168: günden sonra kaç İŞ günü boyunca gelen e-postaya bakılır. 1 = Tuğçe'nin 3-4-5'i (4'ünün ekstresi çoğunlukla 5'i gece / sabah
# gelir; Cuma'nınki hafta sonu ya da Pazartesi): ürün sahibi 05.10.2026 "abartma". Daha geç gelen ekstre elle yüklenir. 🔴 Önce 7 takvim
# günüydü: ilk çalıştırmada aralıktaki her e-postanın belgesi okunur (görüntüden okunan PDF'ler dahil), ekranın beklemesine yaklaşıyordu.
ARAMA_SONRASI_GUN = 1


def onceki_mutabakat_gunu(tarih: date, tatiller: Iterable[date] = ()) -> date:
    """Verilen günden önceki ilk mutabakat günü (iş günü ya da ay sonu günü)."""
    kume = set(tatiller)
    gun = tarih - timedelta(days=1)
    while not takvim.mutabakat_gunu_mu(gun, kume):
        gun -= timedelta(days=1)
    return gun


def arama_penceresi(tarih: date, simdi: datetime, tatiller: Iterable[date] = ()) -> Pencere:
    """T-168: önceki mutabakat gününün 00:00'ı → şimdi (en çok ARAMA_SONRASI_GUN iş günü sonrasının sonu); bkz. dosya başı."""
    kume = set(tatiller)
    son = tarih
    for _ in range(ARAMA_SONRASI_GUN):
        son = takvim.sonraki_is_gunu(son, kume)
    baslangic = datetime.combine(onceki_mutabakat_gunu(tarih, kume), time(0, 0))
    bitis = min(simdi, datetime.combine(son + timedelta(days=1), time(0, 0)))
    return Pencere(baslangic, max(bitis, baslangic))
