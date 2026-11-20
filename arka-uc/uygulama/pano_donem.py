"""
Pano — dönem analizi (T-43): GET /api/pano/donem?bas=2026-09-01&son=2026-09-30&dil=tr|en

Seçilen tarih aralığındaki GEÇERLİ karşılaştırmalar üzerinden (kişinin görebildiği şirketler; ?sirket=KOD / X-Sirket ile tek şirket):
- gunler        aralıktaki her karşılaştırma günü: toplam, OK, payroll, incelenecek (= toplam − OK − payroll), OK oranı, kapalı mı
- payroll (T-147): ekstresi gelmeyen payroll hesabı (sorgular.payroll_mu) incelenecek de açık da sayılmaz; `sonuclar` ham kalır.
  T-171: T-Base ≠ SAP olan payroll payroll sayılmaz, incelenecektir (pano.kalem_mi); hesabın rozeti yine PAYROLL (sonPayroll: payroll
  hesabı) ve son günde "sonTbaseSapFarki" (yalnız varken) — rozet kırmızı. T-175: T-Base ya da SAP'ı boş payroll da incelenecektir; son
  günde "sonBosBakiye" (yalnız varken) — rozet kırmızı
- ozet          gün sayısı, kapanan gün, hesap-gün sayısı, OK hesap-gün, OK oranı, son gün ve son günün incelenecek sayısı
- sonuclar      hesap-gün sayıları sonuç türüne göre
- paraBirimleri her para birimi: hesap sayısı, hesap-gün, OK, OK oranı, SON GÜNDE OK hesapların banka kapanışı toplamı ("mutabık
                bakiye"), son gündeki FARK satırlarının |banka − SAP| (T-Base ayrılıyorsa |T-Base − SAP|) ve bankayla
                karşılaştırılamayan satırlarda T-Base ≠ SAP ise |T-Base − SAP| (T-171) toplamı ("açık fark") ve sayısı
- bankalar      hesap sayısı, hesap-gün, OK, OK oranı, incelenecek, en sık sorun (OK dışı en çok görülen sonuç)
- hesaplar      her hesap: gün sayısı, OK gün, OK oranı, son sonuç ve nedeni, kaç gündür açık (son gün OK değilse) — en kötü önde
- farkDagilimi  FARK hesap-günleri |banka − SAP| (T-Base ayrılıyorsa |T-Base − SAP|) ve bankayla karşılaştırılamayan T-Base ≠ SAP
                hesap-günleri |T-Base − SAP| (T-171) tutarına göre kovalarda (ekran ve Excel açıklaması da böyle der)
- yasDagilimi   son gündeki açık kalemler kaç gündür açık (1 · 2–3 · 4–7 · 8+)
Sayılar motorun kaydettiği sonuçlardan sayılır, yeniden hesaplanmaz; tutarlar Decimal ile toplanır ve düz metin döner
("1234.56"). Aralık verilmezse geçerli karşılaştırması olan son günle biten 30 gün; aralık en çok 366 gün. Aralıkta hiç
karşılaştırma yoksa hata değil boş dönem döner (ekran "bu dönemde karşılaştırma yok" der).
T-207 parça 12 (ayar YENI_TASARIM): uç gövdeye `hazirlik` ekler — günün ilk dosyasından hazırlayanın onayına geçen süre
(mutabakat/hazirlik_suresi.py; yalnız tek şirketlik kapsamda ölçülür). Kapalıyken alan yok: gövde bugünküyle aynı. Alan `donem_analizi`ne
değil uca eklenir: dönem raporu (Excel) aynı kalır.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

import psycopg
from fastapi import APIRouter, Depends, Request

from . import takvim
from .aciklama import dil_sec
from .hatalar import UygulamaHatasi
from .mutabakat.hazirlik_suresi import hazirlik_blogu
from .mutabakat.sorgular import neden_metni, payroll_bos_bakiye, payroll_hesabi_mi, payroll_mu, satir_tbase_sap_farki
from .pano import _kapali_mi, _yaslar, kalem_mi, oran
from .para import duz_yaz
from .sirketler import Sirket, gorunen_sirketler
from .veritabani import baglanti

yonlendirici = APIRouter()

EN_UZUN_DONEM_GUN = 366
VARSAYILAN_DONEM_GUN = 30
FARK_KOVALARI: tuple[tuple[str, Decimal | None], ...] = (
    ("0-100", Decimal("100")), ("100-1000", Decimal("1000")), ("1000-10000", Decimal("10000")), ("10000-100000", Decimal("100000")), ("100000+", None),
)
YAS_KOVALARI: tuple[tuple[str, int | None], ...] = (("1", 1), ("2-3", 3), ("4-7", 7), ("8+", None))

_SATIRLAR = (
    "SELECT c.tarih, h.id, h.kisa_ad, h.iban, h.para_birimi, b.kod, b.ad, m.sonuc, m.sebep, m.ayrinti, m.banka_kapanis, "
    "m.fark_banka_sap, m.fark_tbase_sap, m.tutmayan, h.ay_sonu_istisnasi, m.tbase_kapanis, m.sap_kapanis, c.ayarlar ->> 'tolerans' "
    "FROM mutabakat m "
    "JOIN mutabakat_calismasi c ON c.id = m.calisma_id AND c.durum = 'gecerli' AND c.tarih BETWEEN %s AND %s AND c.sirket_id = ANY(%s) "
    "JOIN hesap h ON h.id = m.hesap_id JOIN banka b ON b.id = h.banka_id ORDER BY c.tarih, h.id"
)


def _kova(deger: Decimal, kovalar: tuple[tuple[str, Decimal | None], ...]) -> str:
    for ad, ust in kovalar:
        if ust is None or deger <= ust:
            return ad
    return kovalar[-1][0]


def _yas_kovasi(yas: int) -> str:
    for ad, ust in YAS_KOVALARI:
        if ust is None or yas <= ust:
            return ad
    return YAS_KOVALARI[-1][0]


def _banka_sirasi(g: dict[str, object]) -> tuple[Fraction, str]:
    """Banka kırılımı sırası: OK oranı en düşük önde, eşitlikte ad. Oran KESİRLE karşılaştırılır.
    🔴 29.09.2026 (gerçek veride görüldü): oran() metin döndürür; metinle sıralanınca "100.0" < "20.0" oldu, ekran
    "%0, %100, %100, %20, %33…" diye dizdi, "en düşük önde" sözü tutmadı."""
    return Fraction(int(g["ok"]), max(int(g["hesapGun"]), 1)), str(g["ad"])


def _dogal(ad: object) -> tuple[object, ...]:
    """Doğal sıra: H1, H3, H6, H11 (metin sırası H1, H11, H14, H3 derdi)."""
    return tuple(int(p) if p.isdigit() else p.casefold() for p in re.split(r"(\d+)", str(ad)))


def _fark_tutari(sonuc: str, tutmayan: str, banka_sap: Decimal | None, tbase_sap: Decimal | None,
                 tbase_sap_farki: Decimal | None = None) -> Decimal | None:
    """Satırın gösterilen farkı, mutlak (ekranla aynı kural, gun/sonuclar.ts gosterilenFark): FARK satırında T-Base ayrılıyorsa
    T-Base − SAP, değilse banka − SAP; OK ve FARK dışı satırda T-Base ≠ SAP ise (T-171, `tbase_sap_farki` — sorgular.satir_tbase_sap_farki)
    T-Base − SAP. 🔴 T-171 incelemesi: para birimi kartı T-Base ≠ SAP açıkken yeşil "fark yok" diyordu."""
    if sonuc != "fark":
        return abs(tbase_sap_farki) if tbase_sap_farki is not None else None
    deger = tbase_sap if tutmayan == "tbase" else banka_sap
    return abs(deger) if deger is not None else None


def donem_satirlari(bag: psycopg.Connection, idler: list[int], bas: date, son: date) -> list[tuple]:
    """Aralıktaki GEÇERLİ karşılaştırmaların sonuç satırları (_SATIRLAR sırasıyla) + iki hesaplanan alan. T-171: satırın sonunda T-Base ≠
    SAP farkı (indeks 18; sorgular.satir_tbase_sap_farki — çalıştırmanın toleransıyla); T-175: payroll'da boş taraflar (indeks 19;
    sorgular.payroll_bos_bakiye — yoksa None). Dönem analizi ve ayın banka × gün görünümü (mutabakat/ay_bankalar.py, T-207) aynı
    satırları kullanır: iki ekran aynı günü farklı saymasın."""
    return [(*s, satir_tbase_sap_farki(s[7], s[9], s[15], s[16], Decimal(s[17]) if s[17] else Decimal("0.00")),
             payroll_bos_bakiye(s[7], s[14], s[15], s[16]))
            for s in bag.execute(_SATIRLAR, (bas, son, idler)).fetchall()]


def donem_analizi(bag: psycopg.Connection, sirketler: list[Sirket], bas: date, son: date, dil: str) -> dict[str, object]:
    idler = [s.id for s in sirketler]
    satirlar = donem_satirlari(bag, idler, bas, son)
    gunler = sorted({s[0] for s in satirlar})
    son_gun = gunler[-1] if gunler else None

    # Gün gün
    gun_sayilari: dict[date, Counter] = defaultdict(Counter)
    gun_payroll: Counter = Counter()
    for s in satirlar:
        gun_sayilari[s[0]][s[7]] += 1
        gun_payroll[s[0]] += 1 if payroll_mu(s[7], s[14], tbase_sap_ayri=s[18] is not None, bakiye_bos=s[19] is not None) else 0
    gun_listesi = []
    for g in gunler:
        toplam = sum(gun_sayilari[g].values())
        ok = gun_sayilari[g].get("ok", 0)
        gun_listesi.append({"tarih": g.isoformat(), "toplam": toplam, "ok": ok, "payroll": gun_payroll[g], "incelenecek": toplam - ok - gun_payroll[g],
                            "okOrani": oran(ok, toplam),
                            "kapali": _kapali_mi(bag, g, idler)})

    # Son günün açık kalemleri ve yaşları (pano ile aynı zincir kuralı: aralıksız iş günleri, tatil boşluk sayılmaz)
    son_satirlar = [s for s in satirlar if s[0] == son_gun]
    acik = {s[1] for s in son_satirlar if kalem_mi(s[7], s[14], s[18], s[19])}  # T-147: payroll açık değildir (T-171/T-175: tutmayan açık)
    yas: dict[int, tuple[int, date]] = {}
    if son_gun is not None and acik:
        tum_gecerli = [t for (t,) in bag.execute("SELECT DISTINCT tarih FROM mutabakat_calismasi WHERE durum = 'gecerli' AND sirket_id = ANY(%s) "
                                                 "AND tarih <= %s ORDER BY tarih DESC", (idler, son_gun)).fetchall()]
        yas = _yaslar(bag, takvim.ardisik_is_gunleri(tum_gecerli, takvim.tatiller(bag)), acik, idler)

    # Para birimi
    pb: dict[str, dict[str, object]] = {}
    pb_hesaplar: dict[str, set[int]] = defaultdict(set)
    for s in satirlar:
        g = pb.setdefault(s[4], {"kod": s[4], "hesapGun": 0, "ok": 0, "mutabikBakiye": Decimal("0"), "acikFark": Decimal("0"), "farkSayisi": 0})
        pb_hesaplar[s[4]].add(s[1])
        g["hesapGun"] = int(g["hesapGun"]) + 1  # type: ignore[call-overload]
        if s[7] == "ok":
            g["ok"] = int(g["ok"]) + 1  # type: ignore[call-overload]
        if s[0] == son_gun:
            if s[7] == "ok" and s[10] is not None:
                g["mutabikBakiye"] = g["mutabikBakiye"] + s[10]  # type: ignore[operator]
            fark = _fark_tutari(s[7], s[13], s[11], s[12], s[18])
            if fark is not None:
                g["acikFark"] = g["acikFark"] + fark  # type: ignore[operator]
                g["farkSayisi"] = int(g["farkSayisi"]) + 1  # type: ignore[call-overload]
    para_birimleri = [{"kod": g["kod"], "hesap": len(pb_hesaplar[str(g["kod"])]), "hesapGun": g["hesapGun"], "ok": g["ok"],
                       "okOrani": oran(int(g["ok"]), int(g["hesapGun"])), "mutabikBakiye": duz_yaz(g["mutabikBakiye"]),  # type: ignore[arg-type]
                       "acikFark": duz_yaz(g["acikFark"]), "farkSayisi": g["farkSayisi"]}  # type: ignore[arg-type]
                      for g in sorted(pb.values(), key=lambda g: (-int(g["hesapGun"]), str(g["kod"])))]  # type: ignore[call-overload]

    # Banka
    bk: dict[str, dict[str, object]] = {}
    bk_hesaplar: dict[str, set[int]] = defaultdict(set)
    bk_sorunlar: dict[str, Counter] = defaultdict(Counter)
    for s in satirlar:
        g = bk.setdefault(s[5], {"kod": s[5], "ad": s[6], "hesapGun": 0, "ok": 0, "payroll": 0})
        bk_hesaplar[s[5]].add(s[1])
        g["hesapGun"] = int(g["hesapGun"]) + 1  # type: ignore[call-overload]
        if s[7] == "ok":
            g["ok"] = int(g["ok"]) + 1  # type: ignore[call-overload]
        elif payroll_mu(s[7], s[14], tbase_sap_ayri=s[18] is not None, bakiye_bos=s[19] is not None):
            g["payroll"] = int(g["payroll"]) + 1  # type: ignore[call-overload]
        elif not payroll_hesabi_mi(s[7], s[14]):  # T-171: payroll'daki T-Base ≠ SAP bankanın sorunu değil ("EKSTRE YOK" sayılmaz)
            bk_sorunlar[s[5]][s[7]] += 1
    bankalar = [{"kod": g["kod"], "ad": g["ad"], "hesap": len(bk_hesaplar[str(g["kod"])]), "hesapGun": g["hesapGun"], "ok": g["ok"],
                 "payroll": g["payroll"], "incelenecek": int(g["hesapGun"]) - int(g["ok"]) - int(g["payroll"]),  # type: ignore[call-overload]
                 "okOrani": oran(int(g["ok"]), int(g["hesapGun"])),  # type: ignore[call-overload]
                 "enSikSorun": (bk_sorunlar[str(g["kod"])].most_common(1) or [(None, 0)])[0][0]}
                for g in sorted(bk.values(), key=_banka_sirasi)]

    # Hesap
    hs: dict[int, dict[str, object]] = {}
    for s in satirlar:
        g = hs.setdefault(s[1], {"hesap": s[2] or s[3], "iban": s[3], "banka": s[6], "paraBirimi": s[4], "gun": 0, "ok": 0,
                                 "sonSonuc": None, "sonPayroll": False, "sonSebep": "", "acikYas": 0})
        g["gun"] = int(g["gun"]) + 1  # type: ignore[call-overload]
        if s[7] == "ok":
            g["ok"] = int(g["ok"]) + 1  # type: ignore[call-overload]
        if s[0] == son_gun:
            g["sonSonuc"] = s[7]
            g["sonPayroll"] = payroll_hesabi_mi(s[7], s[14])  # ekranda ve Excel'de PAYROLL (T-171: T-Base ≠ SAP olsa da)
            g["_sorunlu"] = kalem_mi(s[7], s[14], s[18], s[19])  # en kötüler arasında mı (payroll kayıtları tutuyorsa değil); dönüşte silinir
            if s[18] is not None:
                g["sonTbaseSapFarki"] = duz_yaz(s[18])  # T-171: yalnız varken (sözleşme dosyası değişmesin)
            if s[19] is not None:
                g["sonBosBakiye"] = s[19]  # T-175: payroll'da boş taraflar, yalnız varken
            g["sonSebep"] = neden_metni(s[8], s[9], dil)
            g["acikYas"] = yas[s[1]][0] if s[1] in yas else 0
    hesaplar = [{**g, "okOrani": oran(int(g["ok"]), int(g["gun"]))} for g in hs.values()]  # type: ignore[call-overload]
    hesaplar.sort(key=lambda g: (0 if g.get("_sorunlu") else 1, -int(g["acikYas"]), int(g["ok"]) * 1000 // max(int(g["gun"]), 1), _dogal(g["hesap"])))  # type: ignore[call-overload]
    for g in hesaplar:
        g.pop("_sorunlu", None)

    # Fark ve yaş dağılımı
    fark_dagilimi: Counter = Counter()
    for s in satirlar:
        fark = _fark_tutari(s[7], s[13], s[11], s[12], s[18])
        if fark is not None:
            fark_dagilimi[_kova(fark, FARK_KOVALARI)] += 1
    yas_dagilimi: Counter = Counter(_yas_kovasi(y[0]) for h, y in yas.items())

    toplam = len(satirlar)
    ok = sum(1 for s in satirlar if s[7] == "ok")
    return {
        "bas": bas.isoformat(), "son": son.isoformat(), "kapsam": [s.kod for s in sirketler],
        "gunler": gun_listesi,
        "ozet": {"gunSayisi": len(gunler), "kapananGun": sum(1 for g in gun_listesi if g["kapali"]), "hesapGun": toplam, "ok": ok,
                 "okOrani": oran(ok, toplam), "sonGun": son_gun.isoformat() if son_gun else None,
                 "sonGunIncelenecek": sum(1 for s in son_satirlar if kalem_mi(s[7], s[14], s[18], s[19])),
                 "sonGunPayroll": sum(1 for s in son_satirlar if payroll_mu(s[7], s[14], tbase_sap_ayri=s[18] is not None,
                                                                             bakiye_bos=s[19] is not None)), "acikKalem": len(acik),
                 "enUzunAcik": max((y[0] for y in yas.values()), default=0)},
        "sonuclar": dict(Counter(s[7] for s in satirlar)),
        "paraBirimleri": para_birimleri,
        "bankalar": bankalar,
        "hesaplar": hesaplar,
        "farkDagilimi": [{"aralik": ad, "sayi": fark_dagilimi.get(ad, 0)} for ad, _ in FARK_KOVALARI],
        "yasDagilimi": [{"yas": ad, "sayi": yas_dagilimi.get(ad, 0)} for ad, _ in YAS_KOVALARI],
    }


def donemi_coz(bag: psycopg.Connection, idler: list[int], bas: date | None, son: date | None) -> tuple[date, date]:
    """Verilmeyen uçlar: son = geçerli karşılaştırması olan son gün (yoksa bugün); bas = son − 29 gün. Ters ya da çok uzun aralık açık hata."""
    if son is None:
        satir = bag.execute("SELECT max(tarih) FROM mutabakat_calismasi WHERE durum = 'gecerli' AND sirket_id = ANY(%s)", (idler,)).fetchone()
        son = satir[0] if satir and satir[0] else date.today()
    if bas is None:
        bas = son - timedelta(days=VARSAYILAN_DONEM_GUN - 1)
    if bas > son:
        raise UygulamaHatasi(422, "donem_gecersiz", "Dönemin başlangıcı bitişinden sonra olamaz")
    if (son - bas).days >= EN_UZUN_DONEM_GUN:
        raise UygulamaHatasi(422, "donem_uzun", f"Dönem en çok {EN_UZUN_DONEM_GUN} gün olabilir")
    return bas, son


@yonlendirici.get("/api/pano/donem")
def pano_donemi(istek: Request, bas: date | None = None, son: date | None = None, dil: str = "tr",
                sirketler: list[Sirket] = Depends(gorunen_sirketler), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    idler = [s.id for s in sirketler]
    bas, son = donemi_coz(bag, idler, bas, son)
    govde = donem_analizi(bag, sirketler, bas, son, dil_sec(dil))
    ayar = istek.app.state.ayarlar
    if ayar.yeni_tasarim:  # T-207 parça 12: yalnız yeni tasarım açıkken; kapalıyken gövde bugünküyle aynı
        gunler = [date.fromisoformat(str(g["tarih"])) for g in govde["gunler"]]  # type: ignore[union-attr]
        govde["hazirlik"] = hazirlik_blogu(bag, sirketler, gunler, ayar.el_isi_dakika)
    return govde
