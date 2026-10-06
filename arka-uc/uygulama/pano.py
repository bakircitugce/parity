"""
Pano (T-24) — GET /api/pano?tarih=2026-09-23&gun=7&dil=tr|en

Seçilen günün (verilmezse geçerli karşılaştırması olan son günün) özeti; sayılar motorun kaydettiği sonuçlardan (mutabakat,
geçerli çalıştırma) doğrudan sayılır, yeniden hesaplanmaz:
- sayilar: sonuç türüne göre hesap sayısı · toplam · ok · okOrani (yüzde, bir ondalık; kayan nokta yok — Decimal)
- bankalar / sirketler: her biri için toplam, OK, payroll ve incelenecek (= toplam − OK − payroll)
- payroll (T-147): ekstresi gelmeyen payroll hesabı (sorgular.payroll_mu) — incelenecek de açık da sayılmaz; `sayilar` ham kalır.
  T-171: T-Base ≠ SAP olan payroll payroll sayılmaz: incelenecek ve açık kalemdir (kalemde "istisna" ve "tbaseSapFarki" — rozet kırmızı PAYROLL)
  T-175: T-Base ya da SAP'ı boş payroll da (kalemde "bosBakiye")
- acikKalemler: OK olmayan her hesap (payroll hariç); yaşı = seçilen günden geriye, geçerli karşılaştırması olan günlerde üst üste kaç
  KARŞILAŞTIRMA GÜNÜDÜR açık kalem (OK değil, payroll değil). Günler aralıksız İŞ GÜNÜ zinciri olmalı (T-38): hafta sonu ve resmî
  tatil boşluk sayılmaz; karşılaştırması olmayan bir iş günü, OK ya da payroll (T-Base = SAP) bir gün diziyi bitirir; ilkGun o dizinin
  ilk günü (T-171: payroll'un T-Base = SAP günleri yaşa sayılmaz — yoksa ilk farkın gününde yaş bütün geçmiş kadar çıkardı)
- gunler: en yeni `gun` günün (geçerli karşılaştırması olanlar) toplam/OK sayısı — eğilim. Pencere seçilen güne bağlı
  değildir; seçilen gün pencerede değilse pencere ona kadar kayar (GPT S11) · sonGun: en yeni gün ("son güne dön")
Oturum açmış herkes görebilir (okuma). Neden cümlesi `dil`de (mutabakat/sorgular.py neden_metni).
Şirket (T-36): X-Sirket / ?sirket=KOD söylenirse yalnız o şirket; söylenmezse kişinin görebildiği bütün şirketler birlikte
(bir tarihte birden çok şirketin çalıştırması varsa hepsi sayılır; "kapalı" = o tarihteki bütün çalıştırmalar kapandı).
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import psycopg
from fastapi import APIRouter, Depends

from . import takvim
from .aciklama import dil_sec
from .hatalar import UygulamaHatasi
from .mutabakat.sorgular import PAYROLL_KOSULU, neden_metni, payroll_bos_bakiye, payroll_mu, satir_tbase_sap_farki
from .para import duz_yaz
from .sirketler import Sirket, gorunen_sirketler
from .veritabani import baglanti

yonlendirici = APIRouter()

_SONUCLAR = (
    "SELECT h.id, h.kisa_ad, h.iban, s.kod, s.ad, b.kod, b.ad, m.sonuc, m.sebep, m.ayrinti, h.ay_sonu_istisnasi, "
    "m.tbase_kapanis, m.sap_kapanis, c.ayarlar ->> 'tolerans' FROM mutabakat m "
    "JOIN mutabakat_calismasi c ON c.id = m.calisma_id AND c.durum = 'gecerli' AND c.tarih = %s AND c.sirket_id = ANY(%s) "
    "JOIN hesap h ON h.id = m.hesap_id JOIN sirket s ON s.id = h.sirket_id JOIN banka b ON b.id = h.banka_id ORDER BY h.id"
)
# T-171: satırın sonuna T-Base ≠ SAP farkı eklenir (indeks 14; sorgular.satir_tbase_sap_farki — çalıştırmanın toleransıyla)
_FARK = 14
# T-175: ardından payroll'da boş taraflar (indeks 15; sorgular.payroll_bos_bakiye — yoksa None)
_BOS = 15


def tbase_sap_ekle(satirlar: list[tuple]) -> list[tuple]:
    """(…, sonuc[7], …, ayrinti[9], istisna[10], tbase[11], sap[12], tolerans[13]) satırlarına T-Base ≠ SAP farkını (indeks 14) ve
    payroll'da boş tarafları (indeks 15, T-175) ekler."""
    return [(*s, satir_tbase_sap_farki(s[7], s[9], s[11], s[12], Decimal(s[13]) if s[13] else Decimal("0.00")),
             payroll_bos_bakiye(s[7], s[10], s[11], s[12])) for s in satirlar]


def kalem_mi(sonuc: object, istisna: object, tbase_sap: object, bos: object) -> bool:
    """Açık kalem (incelenecek): OK değil ve payroll değil (T-147; kayıtları tutmayan payroll kalemdir — T-Base ≠ SAP, T-171; T-Base ya
    da SAP boş, T-175). `tbase_sap`: satir_tbase_sap_farki; `bos`: payroll_bos_bakiye."""
    return sonuc != "ok" and not payroll_mu(sonuc, istisna, tbase_sap_ayri=tbase_sap is not None, bakiye_bos=bool(bos))


def oran(ok: int, toplam: int) -> str:
    """Yüzde, bir ondalık, yarım yukarı ("92.0"); toplam 0 ise "0.0"."""
    if toplam == 0:
        return "0.0"
    return str((Decimal(ok) * 100 / Decimal(toplam)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _kirilim(satirlar: list[tuple], kod_yeri: int, ad_yeri: int) -> list[dict[str, object]]:
    gruplar: dict[str, dict[str, object]] = {}
    for s in satirlar:
        g = gruplar.setdefault(s[kod_yeri], {"kod": s[kod_yeri], "ad": s[ad_yeri], "toplam": 0, "ok": 0, "payroll": 0})
        g["toplam"] = int(g["toplam"]) + 1  # type: ignore[call-overload]
        g["ok"] = int(g["ok"]) + (1 if s[7] == "ok" else 0)  # type: ignore[call-overload]
        g["payroll"] = int(g["payroll"]) + (1 if payroll_mu(s[7], s[10], tbase_sap_ayri=s[_FARK] is not None, bakiye_bos=s[_BOS] is not None) else 0)  # type: ignore[call-overload]
    return [{**g, "incelenecek": int(g["toplam"]) - int(g["ok"]) - int(g["payroll"])}  # type: ignore[call-overload]
            for g in sorted(gruplar.values(), key=lambda g: str(g["kod"]))]


def _yaslar(bag: psycopg.Connection, gunler: list[date], acik: set[int], sirketler: list[int]) -> dict[int, tuple[int, date]]:
    """Hesap → (yaş, ilk gün): seçilen günden (gunler[0]) geriye aralıksız açık kalem (kalem_mi) olunan gün sayısı."""
    yas: dict[int, tuple[int, date]] = {h: (1, gunler[0]) for h in acik}
    devam = set(acik)
    for gun in gunler[1:]:
        if not devam:
            break
        satirlar = bag.execute(
            "SELECT m.hesap_id, m.sonuc, m.ayrinti, h.ay_sonu_istisnasi, m.tbase_kapanis, m.sap_kapanis, c.ayarlar ->> 'tolerans' "
            "FROM mutabakat m JOIN mutabakat_calismasi c ON c.id = m.calisma_id AND c.durum = 'gecerli' AND c.tarih = %s "
            "AND c.sirket_id = ANY(%s) JOIN hesap h ON h.id = m.hesap_id", (gun, sirketler)).fetchall()
        kalem = {h: kalem_mi(sonuc, istisna, satir_tbase_sap_farki(sonuc, ayrinti, tbase, sap, Decimal(tol) if tol else Decimal("0.00")),
                             payroll_bos_bakiye(sonuc, istisna, tbase, sap))
                 for h, sonuc, ayrinti, istisna, tbase, sap, tol in satirlar}
        for h in list(devam):
            if not kalem.get(h, False):  # o gün OK, payroll (T-Base = SAP) ya da o gün listede yok: dizi biter
                devam.discard(h)
            else:
                yas[h] = (yas[h][0] + 1, gun)
    return yas


def _kapali_mi(bag: psycopg.Connection, tarih: date, sirketler: list[int]) -> bool:
    """O tarihteki (görünen şirketlerin) bütün geçerli çalıştırmaları son onayla kapandıysa True (tek kademede hazırlayanın onayı, T-62)."""
    return bag.execute(
        "SELECT NOT EXISTS (SELECT 1 FROM mutabakat_calismasi c WHERE c.durum = 'gecerli' AND c.tarih = %s AND c.sirket_id = ANY(%s) "
        "AND NOT EXISTS (SELECT 1 FROM onay o WHERE o.calisma_id = c.id "
        "AND o.kademe = CASE WHEN c.ayarlar ->> 'onay_kademesi' = 'tek' THEN 'hazirlayan' ELSE 'onaylayan' END))", (tarih, sirketler)).fetchone()[0]


@yonlendirici.get("/api/pano")
def pano(tarih: date | None = None, gun: int = 7, dil: str = "tr", sirketler: list[Sirket] = Depends(gorunen_sirketler),
         bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    dil = dil_sec(dil)
    idler = [s.id for s in sirketler]
    tum = [t for (t,) in bag.execute("SELECT DISTINCT tarih FROM mutabakat_calismasi WHERE durum = 'gecerli' AND sirket_id = ANY(%s) "
                                     "ORDER BY tarih DESC", (idler,)).fetchall()]
    gecerli = [t for t in tum if tarih is None or t <= tarih]
    if not gecerli:
        raise UygulamaHatasi(404, "calisma_yok", "Henüz geçerli bir karşılaştırma yok")
    secilen = gecerli[0]
    satirlar = tbase_sap_ekle(bag.execute(_SONUCLAR, (secilen, idler)).fetchall())
    sayilar = Counter(s[7] for s in satirlar)
    toplam, ok = len(satirlar), sayilar.get("ok", 0)
    payroll = sum(1 for s in satirlar if payroll_mu(s[7], s[10], tbase_sap_ayri=s[_FARK] is not None, bakiye_bos=s[_BOS] is not None))
    # Yaş için ardışık karşılaştırma günleri: seçilen günden geriye, aralıksız İŞ GÜNÜ zinciri (T-38): hafta sonu ve resmî tatil
    # boşluk sayılmaz; karşılaştırması olmayan bir iş günü zinciri bitirir (o gün OK muydu bilinmez)
    araliksiz = takvim.ardisik_is_gunleri(gecerli, takvim.tatiller(bag))
    acik = {s[0] for s in satirlar if kalem_mi(s[7], s[10], s[_FARK], s[_BOS])}  # T-147: payroll açık değildir (T-171/T-175: kayıtları tutmayan açıktır)
    yas = _yaslar(bag, araliksiz, acik, idler)
    kalemler = sorted(
        ({"hesap": s[1] or s[2], "iban": s[2], "sirket": s[4], "banka": s[6], "sonuc": s[7], "sebep": neden_metni(s[8], s[9], dil),
          "yas": yas[s[0]][0], "ilkGun": yas[s[0]][1].isoformat(),
          # T-171: payroll rozeti (PAYROLL, T-Base ≠ SAP ise kırmızı) için — alanlar yalnız gerektiğinde (sözleşme dosyası değişmesin)
          **({"istisna": True} if s[10] else {}), **({"tbaseSapFarki": duz_yaz(s[_FARK])} if s[_FARK] is not None else {}),
          **({"bosBakiye": s[_BOS]} if s[_BOS] is not None else {})}
         for s in satirlar if s[0] in acik),
        key=lambda k: (-int(k["yas"]), str(k["hesap"])))  # type: ignore[call-overload]
    # Eğilim penceresi seçilen güne bağlı değil: en yeni `gun` gün (eski güne gidince yeniler listeden düşmez — GPT S11);
    # seçilen gün pencerede değilse pencere ona kadar kayar
    genislik = max(1, min(gun, 31))
    pencere = tum[:genislik] if secilen in tum[:genislik] else gecerli[:genislik]
    egilim = []
    for t in sorted(pencere):
        t_toplam, t_ok, t_payroll = bag.execute(
            f"SELECT count(*), count(*) FILTER (WHERE m.sonuc = 'ok'), count(*) FILTER (WHERE {PAYROLL_KOSULU}) FROM mutabakat m "
            "JOIN mutabakat_calismasi c ON c.id = m.calisma_id AND c.durum = 'gecerli' AND c.tarih = %s AND c.sirket_id = ANY(%s) "
            "JOIN hesap h ON h.id = m.hesap_id", (t, idler)).fetchone()
        egilim.append({"tarih": t.isoformat(), "toplam": t_toplam, "ok": t_ok, "payroll": t_payroll, "okOrani": oran(t_ok, t_toplam),
                       "kapali": _kapali_mi(bag, t, idler)})
    return {"tarih": secilen.isoformat(), "sonGun": tum[0].isoformat(), "kapali": _kapali_mi(bag, secilen, idler), "toplam": toplam, "ok": ok,
            "payroll": payroll,
            "okOrani": oran(ok, toplam), "sayilar": dict(sayilar), "bankalar": _kirilim(satirlar, 5, 6), "sirketler": _kirilim(satirlar, 3, 4),
            "acikKalemler": kalemler, "gunler": egilim, "kapsam": [s.kod for s in sirketler]}
