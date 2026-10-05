"""
Pano (T-24) — GET /api/pano?tarih=2026-09-23&gun=7&dil=tr|en

Seçilen günün (verilmezse geçerli karşılaştırması olan son günün) özeti; sayılar motorun kaydettiği sonuçlardan (mutabakat,
geçerli çalıştırma) doğrudan sayılır, yeniden hesaplanmaz:
- sayilar: sonuç türüne göre hesap sayısı · toplam · ok · okOrani (yüzde, bir ondalık; kayan nokta yok — Decimal)
- bankalar / sirketler: her biri için toplam, OK, payroll ve incelenecek (= toplam − OK − payroll)
- payroll (T-147): ekstresi gelmeyen payroll hesabı (sorgular.payroll_mu) — incelenecek de açık da sayılmaz; `sayilar` ham kalır
- acikKalemler: OK olmayan her hesap (payroll hariç); yaşı = seçilen günden geriye, geçerli karşılaştırması olan günlerde üst üste kaç
  KARŞILAŞTIRMA GÜNÜDÜR OK değil (takvim günü değil). Günler aralıksız İŞ GÜNÜ zinciri olmalı (T-38): hafta sonu ve resmî
  tatil boşluk sayılmaz; karşılaştırması olmayan bir iş günü ya da OK bir gün diziyi bitirir; ilkGun o dizinin ilk günü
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
from .mutabakat.sorgular import PAYROLL_KOSULU, neden_metni, payroll_mu
from .sirketler import Sirket, gorunen_sirketler
from .veritabani import baglanti

yonlendirici = APIRouter()

_SONUCLAR = (
    "SELECT h.id, h.kisa_ad, h.iban, s.kod, s.ad, b.kod, b.ad, m.sonuc, m.sebep, m.ayrinti, h.ay_sonu_istisnasi FROM mutabakat m "
    "JOIN mutabakat_calismasi c ON c.id = m.calisma_id AND c.durum = 'gecerli' AND c.tarih = %s AND c.sirket_id = ANY(%s) "
    "JOIN hesap h ON h.id = m.hesap_id JOIN sirket s ON s.id = h.sirket_id JOIN banka b ON b.id = h.banka_id ORDER BY h.id"
)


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
        g["payroll"] = int(g["payroll"]) + (1 if payroll_mu(s[7], s[10]) else 0)  # type: ignore[call-overload]
    return [{**g, "incelenecek": int(g["toplam"]) - int(g["ok"]) - int(g["payroll"])}  # type: ignore[call-overload]
            for g in sorted(gruplar.values(), key=lambda g: str(g["kod"]))]


def _yaslar(bag: psycopg.Connection, gunler: list[date], acik: set[int], sirketler: list[int]) -> dict[int, tuple[int, date]]:
    """Hesap → (yaş, ilk gün): seçilen günden (gunler[0]) geriye aralıksız OK olmayan gün sayısı."""
    yas: dict[int, tuple[int, date]] = {h: (1, gunler[0]) for h in acik}
    devam = set(acik)
    for gun in gunler[1:]:
        if not devam:
            break
        sonuc = dict(bag.execute("SELECT m.hesap_id, m.sonuc FROM mutabakat m JOIN mutabakat_calismasi c ON c.id = m.calisma_id "
                                 "AND c.durum = 'gecerli' AND c.tarih = %s AND c.sirket_id = ANY(%s)", (gun, sirketler)).fetchall())
        for h in list(devam):
            if sonuc.get(h, "ok") == "ok":  # o gün OK ya da o gün listede yok: dizi biter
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
    satirlar = bag.execute(_SONUCLAR, (secilen, idler)).fetchall()
    sayilar = Counter(s[7] for s in satirlar)
    toplam, ok = len(satirlar), sayilar.get("ok", 0)
    payroll = sum(1 for s in satirlar if payroll_mu(s[7], s[10]))
    # Yaş için ardışık karşılaştırma günleri: seçilen günden geriye, aralıksız İŞ GÜNÜ zinciri (T-38): hafta sonu ve resmî tatil
    # boşluk sayılmaz; karşılaştırması olmayan bir iş günü zinciri bitirir (o gün OK muydu bilinmez)
    araliksiz = takvim.ardisik_is_gunleri(gecerli, takvim.tatiller(bag))
    acik = {s[0] for s in satirlar if s[7] != "ok" and not payroll_mu(s[7], s[10])}  # T-147: payroll açık değildir
    yas = _yaslar(bag, araliksiz, acik, idler)
    kalemler = sorted(
        ({"hesap": s[1] or s[2], "iban": s[2], "sirket": s[4], "banka": s[6], "sonuc": s[7], "sebep": neden_metni(s[8], s[9], dil),
          "yas": yas[s[0]][0], "ilkGun": yas[s[0]][1].isoformat()} for s in satirlar if s[0] in acik),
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
