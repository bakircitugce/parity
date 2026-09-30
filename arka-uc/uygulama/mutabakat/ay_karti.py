"""
Ay sonu kartı (T-87) — GET /api/aylar/{ay} cevabının `aySonu` alanı: ay sonu gününün durumu, kaç hesabın denk olduğu ve açık
hesaplar (hesap, banka, para birimi, sonuç, neden, kaç iş günüdür açık, son OK günü).

- Durum, sayılar ve liste ay sonu gününün TEK geçerli çalıştırmasının aynı satırlarından çıkar (sorgular.sonuc_satirlari: günün
  sonuç tablosuyla aynı kaynak); ikinci bir sayım sorgusu yapılmaz. Kural (ay_sonu.ay_sonu_acik_hesaplari) burada çağrılmaz;
  kartın açık sayısı ile gün gövdesinin aySonuAcikHesap'ı eşit kalmalı — varsayım 3 değişirse ikisi birlikte değişir (test ölçer).
- Kaç gündür açık: ay sonundan geriye, aralıksız İŞ GÜNÜ zincirinde üst üste denk olmayan gün sayısı, ay sonu dahil (pano
  yaşıyla aynı zincir kuralı; birim iş günü). Güncel listeye göre iş günü olmayan günün (sonradan tatil ilan edilen) çalıştırması
  önce süzülür, yoksa zinciri koparırdı. Denk gün, hesabın satırı olmayan gün ya da karşılaştırılmamış bir iş günü sayımı bitirir.
- Son OK günü: ay sonundan önceki, güncel listeye göre iş günü olan günlerde hesabın denk olduğu en son gün; ay sınırı yok.
- Yaş ve son OK tek gün listesi + tek geçmiş sorgusuyla bulunur (gün gün sorgu yok); hesap kimliği IBAN'dan (IBAN tekil).
- pano._yaslar yeniden KULLANILMAZ: içine 'ok' gömülü (varsayım 2 iki yerde yaşamasın) ve T-57 alanında. Bu dosya pano ya da
  rapor içe aktarmaz; ay raporu (T-57'den sonra, ayrı iş) kartı buradan alır.
- Yaş ve son OK canlıdır: önceki bir gün sonradan yeniden hesaplanırsa (kapanmış ay sonunun kartında bile) değişebilir.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date

import psycopg

from .. import takvim
from .ay_sonu import ay_sonu_durumu, denk_mi
from .gun import Gun
from .gun_durumu import gecerli_calisma, gun_kapali_mi
from .sorgular import sonuc_satirlari

_GUNLER = "SELECT tarih FROM mutabakat_calismasi WHERE sirket_id = %s AND durum = 'gecerli' AND tarih <= %s ORDER BY tarih DESC"
_GECMIS = ("SELECT c.tarih, m.hesap_id, m.sonuc FROM mutabakat m JOIN mutabakat_calismasi c ON c.id = m.calisma_id "
           "WHERE c.sirket_id = %s AND c.durum = 'gecerli' AND c.tarih <= %s AND m.hesap_id = ANY(%s)")


def acik_yaslari(gunler: Sequence[date], gecmis: Mapping[date, Mapping[int, str]], acik: Iterable[int],
                 tatiller: Iterable[date]) -> dict[int, int]:
    """Saf: hesap → kaç iş günüdür açık. `gunler`: geçerli çalıştırması olan günler, yeniden eskiye (ilki ay sonu); `gecmis`:
    gün → {hesap: sonuç}. Güncel listeye göre iş günü olmayan günler süzülür, sonra aralıksız iş günü zinciri kurulur (hafta sonu
    ve tatil boşluk değil; karşılaştırması olmayan iş günü zinciri bitirir). Zincirde üst üste denk olmayan gün sayılır; denk gün
    ya da hesabın satırı olmayan gün sayımı bitirir (daha eski açık günler sayılmaz)."""
    kume = frozenset(tatiller)
    zincir = takvim.ardisik_is_gunleri([g for g in gunler if takvim.is_gunu_mu(g, kume)], kume)
    yaslar: dict[int, int] = {}
    for hesap in acik:
        sayi = 0
        for gun in zincir:
            sonuc = gecmis.get(gun, {}).get(hesap)
            if sonuc is None or denk_mi(sonuc):
                break
            sayi += 1
        yaslar[hesap] = sayi
    return yaslar


def son_ok_tarihleri(gecmis: Mapping[date, Mapping[int, str]], ay_sonu: date, acik: Iterable[int],
                     tatiller: Iterable[date]) -> dict[int, date]:
    """Saf: hesap → son OK günü: ay sonundan ÖNCEKİ, güncel listeye göre iş günü olan günlerde denk olduğu en son gün (ay sınırı
    yok). Sonradan tatil ilan edilen günün verisi takvimde görünmez ve güne bağlantısı yoktur: son OK günü oraya işaret etmez.
    Hiç denk günü olmayan hesap sonuçta yoktur (uçta null)."""
    kume, aranan = frozenset(tatiller), set(acik)
    son: dict[int, date] = {}
    for gun in sorted(gecmis, reverse=True):
        if gun >= ay_sonu or not takvim.is_gunu_mu(gun, kume):
            continue
        for hesap, sonuc in gecmis[gun].items():
            if hesap in aranan and hesap not in son and denk_mi(sonuc):
                son[hesap] = gun
    return son


def ay_sonu_karti(bag: psycopg.Connection, gun: Gun, tatiller: Iterable[date], dil: str) -> dict[str, object]:
    """Ay sonu gününün kartı: {tarih, durum, kapali, hesap, denk, acik[]}; durum ay_sonu.ay_sonu_durumu, neden `dil`de.
    Açıklar en uzun süredir açık olan önde; eşitlikte hesap listesi sırası (sonuc_satirlari h.id sırasıyla döner, sıralama kararlı)."""
    kume = frozenset(tatiller)
    kapali, calisma = gun_kapali_mi(bag, gun), gecerli_calisma(bag, gun)
    if calisma is None:
        return {"tarih": gun.tarih.isoformat(), "durum": ay_sonu_durumu(None, kapali), "kapali": kapali, "hesap": 0, "denk": 0, "acik": []}
    satirlar = sonuc_satirlari(bag, calisma, dil)
    aciklar = [s for s in satirlar if not denk_mi(str(s["sonuc"]))]
    kimlik: dict[str, int] = dict(bag.execute("SELECT iban, id FROM hesap WHERE iban = ANY(%s)",
                                              ([s["hesap"]["iban"] for s in aciklar],)).fetchall())  # type: ignore[index]
    gunler = [t for (t,) in bag.execute(_GUNLER, (gun.sirket_id, gun.tarih)).fetchall()]
    gecmis: dict[date, dict[int, str]] = defaultdict(dict)
    for tarih, hesap_no, sonuc in bag.execute(_GECMIS, (gun.sirket_id, gun.tarih, list(kimlik.values()))).fetchall():
        gecmis[tarih][hesap_no] = sonuc
    yas = acik_yaslari(gunler, gecmis, kimlik.values(), kume)
    son_ok = son_ok_tarihleri(gecmis, gun.tarih, kimlik.values(), kume)
    acik: list[dict[str, object]] = []
    for s in aciklar:
        h = s["hesap"]
        no = kimlik[h["iban"]]  # type: ignore[index]
        acik.append({"ad": h["ad"], "iban": h["iban"], "banka": h["banka"], "paraBirimi": h["paraBirimi"],  # type: ignore[index]
                     "sonuc": s["sonuc"], "neden": s["sebep"], "kacGundurAcik": yas[no],
                     "sonOkTarihi": son_ok[no].isoformat() if no in son_ok else None})
    acik.sort(key=lambda a: -int(a["kacGundurAcik"]))  # type: ignore[call-overload]
    return {"tarih": gun.tarih.isoformat(), "durum": ay_sonu_durumu(len(acik), kapali), "kapali": kapali, "hesap": len(satirlar),
            "denk": len(satirlar) - len(acik), "acik": acik}
