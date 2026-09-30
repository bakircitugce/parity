"""
İş günü takvimi (T-38) — mutabakat yalnız iş günlerinde yapılır: hafta sonu ve resmî tatil günü yoktur.

- Hafta sonu Cumartesi ve Pazar'dır. Resmî tatiller `tatil` tablosundadır (göç 0016 Türkiye'nin 2026 tatillerini ve 2027 sabit
  tatillerini tohumlar); yönetici GET/PUT /api/tatiller ile değiştirir (takvim_api.py). Yarım günler (arife) iş günü sayılır.
- "Önceki iş günü": Pazartesi'nin öncesi Cuma; bayram ertesinin öncesi bayramdan önceki son iş günü.
- Gün adresleri iş günü olmayan tarihi kabul etmez (422 gun_is_gunu_degil; cevap önceki iş gününü söyler). Hafta sonu gelen
  belge silinmez: ait olduğu iş gününe (ekstrenin kendi tarihi) yüklenir; e-postanın geliş günü ayrı bir bilgidir.
- Süreklilik ve pano yaşı iş günü sayar: iki belge arasında takvim günü değil, ATLANAN İŞ GÜNÜ sayısı önemlidir
  (Cuma → Pazartesi arada iş günü yok; süreklilikte en çok bir belgesiz iş günü hoş görülür — dogrulama.py).
- Ay sonu günü (T-87): ayın son İŞ günü (varsayım 1, `ay_sonu_gunu`; Tuğçe'nin cevabı gelince yalnız o değişir). Güncel tatil
  listesiyle hesaplanır: liste değişirse ay sonu kayar. Ay sonu kuralı ve kartı mutabakat/ay_sonu.py, ay_karti.py'dedir.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from datetime import date, timedelta

import psycopg

from .hatalar import UygulamaHatasi

Tatiller = frozenset[date]
BIR_GUN = timedelta(days=1)
GUN_ADLARI = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def hafta_sonu_mu(tarih: date) -> bool:
    return tarih.weekday() >= 5


def is_gunu_mu(tarih: date, tatiller: Iterable[date] = ()) -> bool:
    return not hafta_sonu_mu(tarih) and tarih not in set(tatiller)


def onceki_is_gunu(tarih: date, tatiller: Iterable[date] = ()) -> date:
    """Verilen günden önceki ilk iş günü (verilen günün kendisi sayılmaz)."""
    kume = set(tatiller)
    t = tarih - BIR_GUN
    while not is_gunu_mu(t, kume):
        t -= BIR_GUN
    return t


def sonraki_is_gunu(tarih: date, tatiller: Iterable[date] = ()) -> date:
    kume = set(tatiller)
    t = tarih + BIR_GUN
    while not is_gunu_mu(t, kume):
        t += BIR_GUN
    return t


def son_is_gunu(tarih: date, tatiller: Iterable[date] = ()) -> date:
    """Verilen gün iş günüyse kendisi, değilse önceki iş günü (ekranda varsayılan gün)."""
    return tarih if is_gunu_mu(tarih, tatiller) else onceki_is_gunu(tarih, tatiller)


def aradaki_is_gunu_sayisi(bas: date, son: date, tatiller: Iterable[date] = ()) -> int:
    """`bas` ile `son` arasında (ikisi hariç) kaç iş günü var — yani iki belge arasında kaç iş günü belgesiz kaldı."""
    if not bas < son:
        raise ValueError("başlangıç bitişten önce olmalı")
    kume = set(tatiller)
    sayi, t = 0, bas + BIR_GUN
    while t < son:
        if is_gunu_mu(t, kume):
            sayi += 1
        t += BIR_GUN
    return sayi


def ardisik_is_gunleri(gunler: list[date], tatiller: Iterable[date] = ()) -> list[date]:
    """Yeniden eskiye sıralı günlerden, ilkinden başlayarak aralıksız iş günü zinciri: sıradaki gün öncekinin "önceki iş günü"
    değilse zincir biter (pano yaşı: hafta sonu ve tatil boşluk sayılmaz, atlanan iş günü sayılır)."""
    kume = set(tatiller)
    zincir = gunler[:1]
    for onceki in gunler[1:]:
        if onceki != onceki_is_gunu(zincir[-1], kume):
            break
        zincir.append(onceki)
    return zincir


def ay_sonu_gunu(yil: int, ay: int, tatiller: Iterable[date] = ()) -> date:
    """Ay sonu günü (T-87 varsayım 1). Tuğçe 29.09 20:06: "ay sonu takvimin son günü; ay sonunda ayrı T-Base dökümü yok, aynı işlem."
    Takvim sonu iş günüyse bu fonksiyon onu döndürür (cevapla birebir). Takvim sonu hafta sonu / tatile denk gelirse (ör. 31.10.2026
    cumartesi) o tarih için döküm ve ekstre alınıp mutabakat o günle mi yapılıyor — Tuğçe'ye soruldu, cevap bekleniyor; o gelene
    kadar ayın son İŞ günü (hafta sonu ve tatil atlanır; arife iş günüdür). Cevap "o günle" olursa bu fonksiyon takvim sonunu döndürür
    ve takvim o günü çalışılan gün sayar. Ayın hiç iş günü yoksa ValueError: önceki aydan bir gün sessizce ay sonu sayılmaz."""
    kume = frozenset(tatiller)
    son = son_is_gunu(date(yil, ay, calendar.monthrange(yil, ay)[1]), kume)
    if (son.year, son.month) != (yil, ay):
        raise ValueError(f"{yil}-{ay:02d} ayında iş günü yok; ay sonu günü bulunamadı")
    return son


def ay_sonu_mu(tarih: date, tatiller: Iterable[date] = ()) -> bool:
    """Gün, ayının ay sonu günü mü (ay_sonu_gunu'ndan türer; kendisi varsayım değil). Önce iş günü bakar: iş günü olan bir tarihin
    ayında en az bir iş günü vardır, bu yüzden hiç ValueError atmaz."""
    kume = frozenset(tatiller)
    return is_gunu_mu(tarih, kume) and tarih == ay_sonu_gunu(tarih.year, tarih.month, kume)


def tatiller(bag: psycopg.Connection) -> Tatiller:
    return frozenset(t for (t,) in bag.execute("SELECT tarih FROM tatil").fetchall())


def is_gunu_degilse_dur(tarih: date, tatiller: Iterable[date] = ()) -> None:
    """Gün adreslerinin kapısı: hafta sonu ya da tatile gün açılmaz (T-38)."""
    if not is_gunu_mu(tarih, tatiller):
        onceki = onceki_is_gunu(tarih, tatiller)
        raise UygulamaHatasi(422, "gun_is_gunu_degil",
                             f"{tarih:%d.%m.%Y} ({GUN_ADLARI[tarih.weekday()]}) iş günü değil; önceki iş günü {onceki:%d.%m.%Y}")
