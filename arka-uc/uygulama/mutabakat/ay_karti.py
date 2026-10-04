"""
Ay sonu kartı (T-87) — GET /api/aylar/{ay} cevabının `aySonu` alanı: ay sonu gününün durumu, kaç hesabın denk olduğu ve açık
hesaplar (hesap, banka, para birimi, sonuç, neden, kaç karşılaştırma günüdür açık, son OK günü).

- Durum, sayılar ve liste ay sonu gününün TEK geçerli çalıştırmasının aynı satırlarından çıkar (sorgular.sonuc_satirlari: günün
  sonuç tablosuyla aynı kaynak); ikinci bir sayım sorgusu yapılmaz. Kural (ay_sonu.ay_sonu_acik_hesaplari) burada çağrılmaz;
  kartın açık sayısı ile gün gövdesinin aySonuAcikHesap'ı eşit kalmalı — varsayım 3 değişirse ikisi birlikte değişir (test ölçer).
- Kaç gündür açık: ay sonundan geriye, aralıksız zincirde (takvim.ardisik_is_gunleri: arada belgesiz İŞ GÜNÜ kalmayan
  karşılaştırma günleri) üst üste denk olmayan gün sayısı, ay sonu dahil (pano yaşıyla aynı zincir kuralı). Hafta sonuna ya da tatile
  düşen ay sonu günü (T-105, ör. 31.10.2026 Cumartesi) karşılaştırıldıysa zincirin halkasıdır ve sayılır. Güncel listeye göre mutabakat
  günü olmayan günün (sonradan tatil ilan edilen) çalıştırması önce süzülür, yoksa zinciri koparırdı; ay sonu günü tatil ilan edilse
  de mutabakat günüdür, süzülmez. Denk gün, hesabın satırı olmayan gün ya da karşılaştırılmamış bir iş günü sayımı bitirir.
- Son OK günü: ay sonundan önceki, güncel listeye göre mutabakat günü olan günlerde hesabın denk olduğu en son gün; ay sınırı yok
  (önceki ayın hafta sonuna düşen ay sonu günü de sayılır).
- Yaş ve son OK tek gün listesi + tek geçmiş sorgusuyla bulunur (gün gün sorgu yok); hesap kimliği IBAN'dan (IBAN tekil).
- pano._yaslar yeniden KULLANILMAZ: içine 'ok' gömülü (varsayım 2 iki yerde yaşamasın) ve T-57 alanında. Bu dosya pano ya da
  rapor içe aktarmaz; ay raporu (T-57'den sonra, ayrı iş) kartı buradan alır.
- Yaş ve son OK canlıdır: önceki bir gün sonradan yeniden hesaplanırsa (kapanmış ay sonunun kartında bile) değişebilir.
- "islem" bölümü (T-107): işlem mutabakatı açıkken ay sonu gününün aynı çalıştırmasının işlem denkliği {acik, kalemler, kontrolEdilmedi}
  (ay_sonu_islem.gunun_islem_denkligi — gün gövdesinin aySonuAcikIslem'i ile aynı sayım); çalıştırma yoksa None. Kapalıyken bölüm HİÇ yok.
  Kartın `durum`u bakiye denkliğidir, işlemle değişmez: işlem tarafı kendi satırında söylenir (ekran AySonuKarti.tsx).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal

import psycopg

from .. import takvim
from .ay_sonu import acik_hesap_mi, ay_sonu_durumu, denk_mi
from .ay_sonu_islem import ay_sonu_islem_karti
from .gun import Gun
from .gun_durumu import gecerli_calisma, gun_kapali_mi
from .sorgular import sonuc_satirlari


def _tutar(metin: object) -> Decimal | None:
    """sonuc_satirlari'nın düz yazımı ("-1234.56") → Decimal; yok (None) → None."""
    return None if metin is None else Decimal(str(metin))


_GUNLER = "SELECT tarih FROM mutabakat_calismasi WHERE sirket_id = %s AND durum = 'gecerli' AND tarih <= %s ORDER BY tarih DESC"
_GECMIS = ("SELECT c.tarih, m.hesap_id, m.sonuc FROM mutabakat m JOIN mutabakat_calismasi c ON c.id = m.calisma_id "
           "WHERE c.sirket_id = %s AND c.durum = 'gecerli' AND c.tarih <= %s AND m.hesap_id = ANY(%s)")


def acik_yaslari(gunler: Sequence[date], gecmis: Mapping[date, Mapping[int, str]], acik: Iterable[int],
                 tatiller: Iterable[date]) -> dict[int, int]:
    """Saf: hesap → kaç gündür açık. `gunler`: geçerli çalıştırması olan günler, yeniden eskiye (ilki ay sonu); `gecmis`:
    gün → {hesap: sonuç}. Güncel listeye göre mutabakat günü olmayan günler süzülür (ay sonu günü hafta sonu / tatil olsa da kalır,
    T-105), sonra aralıksız zincir kurulur (takvim.ardisik_is_gunleri: hafta sonu ve tatil boşluk değil; karşılaştırması olmayan iş
    günü zinciri bitirir). Zincirde üst üste denk olmayan gün sayılır; denk gün ya da hesabın satırı olmayan gün sayımı bitirir (daha
    eski açık günler sayılmaz)."""
    kume = frozenset(tatiller)
    zincir = takvim.ardisik_is_gunleri([g for g in gunler if takvim.mutabakat_gunu_mu(g, kume)], kume)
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
    """Saf: hesap → son OK günü: ay sonundan ÖNCEKİ, güncel listeye göre mutabakat günü olan günlerde denk olduğu en son gün (ay
    sınırı yok; önceki ayın hafta sonuna düşen ay sonu günü de sayılır — T-105). Sonradan tatil ilan edilen günün verisi takvimde
    görünmez ve güne bağlantısı yoktur: son OK günü oraya işaret etmez. Hiç denk günü olmayan hesap sonuçta yoktur (uçta null)."""
    kume, aranan = frozenset(tatiller), set(acik)
    son: dict[int, date] = {}
    for gun in sorted(gecmis, reverse=True):
        if gun >= ay_sonu or not takvim.mutabakat_gunu_mu(gun, kume):
            continue
        for hesap, sonuc in gecmis[gun].items():
            if hesap in aranan and hesap not in son and denk_mi(sonuc):
                son[hesap] = gun
    return son


def ay_sonu_karti(bag: psycopg.Connection, gun: Gun, tatiller: Iterable[date], dil: str) -> dict[str, object]:
    """Ay sonu gününün kartı: {tarih, durum, kapali, hesap, denk, istisna, acik[]}; durum ay_sonu.ay_sonu_durumu, neden `dil`de.
    denk = motorun 'ok' dediği hesap; istisna = denk olmayan ama kapanışı engellemeyen hesap (T-114: listede işaretli ya da sıfır
    bakiyeli); hesap = denk + istisna + açık — ekran "OK 8 · istisna 1 · açık 1" diyebilsin, istisnalı hesap OK sanılmasın.
    İstisna bayrağı GÜNCEL hesap listesinden okunur: kapanmış ay sonunun kartı da bugünkü işarete göre hesaplanır (liste değişirse
    kapanmış ayın kartı değişebilir; bilinçli — kapanan günün verisine dokunulmaz).
    Açıklar en uzun süredir açık olan önde; eşitlikte hesap listesi sırası (sonuc_satirlari h.id sırasıyla döner, sıralama kararlı)."""
    kume = frozenset(tatiller)
    kapali, calisma = gun_kapali_mi(bag, gun), gecerli_calisma(bag, gun)
    if calisma is None:
        return {"tarih": gun.tarih.isoformat(), "durum": ay_sonu_durumu(None, kapali), "kapali": kapali, "hesap": 0, "denk": 0, "istisna": 0,
                "acik": [], **ay_sonu_islem_karti(bag, gun, None)}
    satirlar = sonuc_satirlari(bag, calisma, dil)
    # Açık = kuralla aynı tanım (ay_sonu.acik_hesap_mi; T-114 istisnaları: listede işaretli hesap, sıfır bakiyeli hesap)
    istisna: dict[str, bool] = dict(bag.execute("SELECT iban, ay_sonu_istisnasi FROM hesap WHERE iban = ANY(%s)",
                                                ([s["hesap"]["iban"] for s in satirlar],)).fetchall())  # type: ignore[index]
    aciklar = [s for s in satirlar if acik_hesap_mi(str(s["sonuc"]), _tutar(s["tbase"]), _tutar(s["sap"]), _tutar(s["banka"]),
                                                    istisna.get(str(s["hesap"]["iban"]), False))]  # type: ignore[index]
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
    denk = sum(1 for s in satirlar if denk_mi(str(s["sonuc"])))
    return {"tarih": gun.tarih.isoformat(), "durum": ay_sonu_durumu(len(acik), kapali), "kapali": kapali, "hesap": len(satirlar),
            "denk": denk, "istisna": len(satirlar) - denk - len(acik), "acik": acik, **ay_sonu_islem_karti(bag, gun, calisma)}
