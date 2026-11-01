"""
İş günü takvimi (T-38) — mutabakat iş günlerinde yapılır (hafta sonu ve resmî tatil yok); TEK istisna ay sonu günü (T-105).

- Hafta sonu Cumartesi ve Pazar'dır. Resmî tatiller `tatil` tablosundadır (göç 0016 Türkiye'nin 2026 tatillerini ve 2027 sabit
  tatillerini tohumlar); yönetici GET/PUT /api/tatiller ile değiştirir (takvim_api.py). Yarım günler (arife) iş günü sayılır.
- "Önceki iş günü": Pazartesi'nin öncesi Cuma; bayram ertesinin öncesi bayramdan önceki son iş günü.
- Gün adresleri mutabakat günü olmayan tarihi kabul etmez (422 gun_is_gunu_degil; cevap önceki iş gününü söyler). Hafta sonu gelen
  belge silinmez: ait olduğu güne (ekstrenin kendi tarihi) yüklenir; e-postanın geliş günü ayrı bir bilgidir.
- Ay sonu günü (T-105; Tuğçe 30.09.2026 07:54, T-97 cevabı: ay sonu hafta sonu / tatile denk gelse de O GÜN yapılır — "benim ay
  sonum o gündür"; o gün için T-Base dökümü ve ekstreler alınıp mutabakat yapılır): TAKVİMİN son günü (`ay_sonu_gunu`), tatil
  listesinden bağımsız. "Mutabakat günü" (`mutabakat_gunu_mu`) = iş günü YA DA ay sonu günü: ay sonu hafta sonu ya da tatil olsa da
  gün adresi açılır (`is_gunu_degilse_dur`). İlk gerçek durum 31.10.2026 Cumartesi; 24.10 Cumartesi ve 01.11 Pazar yine kapalı.
- Süreklilik ve pano yaşı iş günü sayar: iki belge arasında takvim günü değil, ATLANAN İŞ GÜNÜ önemlidir (`aradaki_is_gunleri`: Cuma
  → Pazartesi arada iş günü yok, süreklilik denenir — tutmazsa hafta sonu notu, T-172; Perşembe → Pazartesi Cuma belgesiz: zincir
  kesik — dogrulama.py, 04.10.2026; eskiden bir belgesiz iş günü hoş görülüyordu). Hafta sonuna düşen ay sonu günü bu sayımı
  DEĞİŞTİRMEZ: 30.10 Cuma → 31.10 Cumartesi 0, 31.10 → 02.11 Pazartesi 0, ay sonu belgesi yoksa 30.10 → 02.11 yine 0. Pano yaşının
  ve ay sonu kartının zinciri (`ardisik_is_gunleri`) aynı sayımla kurulur: ay sonu Cumartesi karşılaştırılmışsa zincirin halkasıdır,
  karşılaştırılmamışsa hafta sonu gibi boşluktur.
- Ekranın varsayılan günü (`son_is_gunu`) ve 422'nin söylediği "önceki iş günü" (`onceki_is_gunu`) iş günü kuralında kalır. Ay
  sonu kuralı ve kartı mutabakat/ay_sonu.py, ay_karti.py'dedir.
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


def aradaki_is_gunleri(bas: date, son: date, tatiller: Iterable[date] = ()) -> list[date]:
    """`bas` ile `son` arasındaki (ikisi hariç) iş günleri, eskiden yeniye — iki belge arasında belgesiz kalan günler (sürekliliğin
    "zincir kesik"i bunların sayısını ve ilkini söyler, dogrulama.py). Hafta sonu, tatil ve hafta sonuna düşen ay sonu günü sayılmaz."""
    if not bas < son:
        raise ValueError("başlangıç bitişten önce olmalı")
    kume = set(tatiller)
    gunler = (bas + timedelta(days=k) for k in range(1, (son - bas).days))
    return [t for t in gunler if is_gunu_mu(t, kume)]


def aradaki_is_gunu_sayisi(bas: date, son: date, tatiller: Iterable[date] = ()) -> int:
    """`bas` ile `son` arasında (ikisi hariç) kaç iş günü var — yani iki belge arasında kaç iş günü belgesiz kaldı."""
    return len(aradaki_is_gunleri(bas, son, tatiller))


def ardisik_is_gunleri(gunler: list[date], tatiller: Iterable[date] = ()) -> list[date]:
    """Yeniden eskiye sıralı günlerden, ilkinden başlayarak aralıksız zincir (pano yaşı, ay sonu kartı). Sıradaki gün zincire girer:
    mutabakat günüyse ve zincirin son gününden önceki iş günüyle o gün arasındaysa — yani iki halka arasında belgesiz İŞ GÜNÜ
    kalmadıysa (süreklilikle aynı sayım, `aradaki_is_gunu_sayisi` 0). Değilse zincir biter: karşılaştırması olmayan bir iş günü
    atlanamaz (o gün OK muydu bilinmez). Hafta sonu ve tatil boşluk sayılmaz. Hafta sonuna ya da tatile düşen ay sonu günü (T-105)
    karşılaştırılmışsa halkadır ([02.11 Pzt, 31.10 Cmt, 30.10 Cum]), karşılaştırılmamışsa hafta sonu gibi boşluktur ([02.11, 30.10]
    yine aralıksız; T-105'ten önceki aylarda o gün hiç açılamıyordu). Ay sonu olmayan hafta sonu / tatil gününün karşılaştırması
    (sonradan tatil ilan edilen gün) zinciri bitirir; ay sonu kartı onları önce süzer (ay_karti.acik_yaslari)."""
    kume = set(tatiller)
    zincir = gunler[:1]
    for onceki in gunler[1:]:
        son = zincir[-1]
        if not (onceki_is_gunu(son, kume) <= onceki < son and mutabakat_gunu_mu(onceki, kume)):
            break
        zincir.append(onceki)
    return zincir


def ay_sonu_gunu(yil: int, ay: int, tatiller: Iterable[date] = ()) -> date:
    """Ay sonu günü = TAKVİMİN son günü (T-105) — varsayım değil, Tuğçe'nin cevabı: 29.09 20:06 "ay sonu takvimin son günü; ay sonunda
    ayrı T-Base dökümü yok, aynı işlem"; 30.09 07:54 hafta sonu / tatile denk gelirse (ör. 31.10.2026 Cumartesi) de O GÜN yapılır
    ("benim ay sonum o gündür"), o gün için T-Base dökümü ve ekstreler alınır. `tatiller` sonucu DEĞİŞTİRMEZ (eski kural, ayın son
    iş günü, tatil listesiyle kayıyordu; imza çağıranlar için duruyor). Her ayın takvim sonu vardır: hata atmaz."""
    return date(yil, ay, calendar.monthrange(yil, ay)[1])


def ay_sonu_mu(tarih: date, tatiller: Iterable[date] = ()) -> bool:
    """Gün, ayının ay sonu günü mü (ay_sonu_gunu'ndan türer): takvimin son günü, hafta sonu ya da tatil olsa da (T-105). İş günü şartı
    yok; `tatiller` sonucu değiştirmez (imza için)."""
    return tarih == ay_sonu_gunu(tarih.year, tarih.month, tatiller)


def mutabakat_gunu_mu(tarih: date, tatiller: Iterable[date] = ()) -> bool:
    """Mutabakat günü (gün adresi açılır, o gün çalışılır): iş günü YA DA ay sonu günü (T-105). Hafta sonu ve tatil ancak ay sonuna
    denk gelirse mutabakat günüdür."""
    return is_gunu_mu(tarih, tatiller) or ay_sonu_mu(tarih)


def onceki_mutabakat_gunu(tarih: date, tatiller: Iterable[date] = ()) -> date:
    """Verilen günden önceki ilk mutabakat günü (iş günü ya da ay sonu günü). Sabah tek tuş (pencere, gün kararı) ve günün okuması
    (hazirlik.gune_cek kural 5: kendi gününe tarihli sabah cetveli) aynı kararı buradan alır."""
    kume = set(tatiller)
    gun = tarih - BIR_GUN
    while not mutabakat_gunu_mu(gun, kume):
        gun -= BIR_GUN
    return gun


def tatiller(bag: psycopg.Connection) -> Tatiller:
    return frozenset(t for (t,) in bag.execute("SELECT tarih FROM tatil").fetchall())


def is_gunu_degilse_dur(tarih: date, tatiller: Iterable[date] = ()) -> None:
    """Gün adreslerinin kapısı: hafta sonu ya da tatile gün açılmaz (T-38) — AY SONU GÜNÜ HARİÇ (T-105): takvimin son günü hafta sonu
    ya da tatile düşse de açılır (31.10.2026 Cumartesi; 24.10 Cumartesi ve 01.11 Pazar yine 422). 422'nin kodu ve mesajı değişmedi:
    mesaj önceki İŞ gününü söyler."""
    if not mutabakat_gunu_mu(tarih, tatiller):
        onceki = onceki_is_gunu(tarih, tatiller)
        raise UygulamaHatasi(422, "gun_is_gunu_degil",
                             f"{tarih:%d.%m.%Y} ({GUN_ADLARI[tarih.weekday()]}) iş günü değil; önceki iş günü {onceki:%d.%m.%Y}")
