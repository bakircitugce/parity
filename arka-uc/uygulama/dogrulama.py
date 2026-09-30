"""
Ekstre doğrulaması (T-13) — okunan belgenin kendi içinde ve bir önceki belgeyle tutarlı olup olmadığı.

Üç denetim, birbirinden bağımsız kaynaklarla (aynı sayının iki kez okunması doğrulama sayılmaz):
1. hareketler        açılış + hareketler = kapanış (belgenin üç ayrı yerinden). Hareketsiz belgede açılış = kapanış.
2. süreklilik        önceki ekstrenin kapanışı = bu ekstrenin açılışı (iki ayrı belgeden). İki belge arasında en çok BİR belgesiz
                     İŞ GÜNÜ hoş görülür (T-38, takvim.py; eski kural 4 takvim günüydü): Cuma → Pazartesi 0, Perşembe → Pazartesi 1
                     (Cuma) → denenir; Çarşamba → Pazartesi 2 → denenemez, arada eksik belge olabilir. Hafta sonu ve tatil (liste)
                     boşluk sayılmaz; bir günlük hoşgörü listede olmayan tatili ve tek günlük aksamayı karşılar.
                     Önceki ekstre başka para birimindeyse denenemez (sayıların eşitliği kanıt değildir — GPT S4).
3. banka toplamları  bankanın belgeye yazdığı borç/alacak toplamları = hareketlerin toplamları (varsa; zorunlu değil).

Sonuç: herhangi biri TUTMADIYSA belge OKUNAMADI (kendi içinde tutarsız; karşılaştırmaya giremez). Hiçbiri tutmazlık
göstermediyse ve 1 ile 2 tuttuysa DOĞRULANDI. Biri YAPILAMADIYSA (ilk gün, açılış yok…) DOĞRULANAMADI: yanlış
demek değildir; otomatik OK verilmez, insan bakar. Her denetim tutarlarıyla birlikte açıklanır (ekranda gösterilir).
İlk gün istisnası (T-65, ürün sahibi 28.09.2026): belge kendi içinde tuttuysa ve tek yapılamayan denetim süreklilikse — o da
yalnız "önceki ekstre sistemde yok" yüzündense — karşılaştırma motoru tutarları eşit hesabı notlu OK sayar
(`yalniz_ilk_gun`). Önceki günün kapanışı BELİRSİZSE (o gün için farklı kapanışlı birden çok belge, `OncekiBelirsiz`)
bu "ilk gün" değildir: süreklilik yine yapılamaz ama hesap DOĞRULANAMADI kalır; dünkü çatışma çözülünce düzelir.
Toplamlar iki bağımsız yoldan hesaplanır (para.topla).
Açıklama kod ve değerle tutulur; cümle aciklama.py'de iki dilde kurulur (Türkçesi `aciklama` alanında da durur).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .okuyucular.ekstre import Ekstre
from .aciklama import yaz
from .para import duz_yaz, topla
from .takvim import aradaki_is_gunu_sayisi

EN_COK_BELGESIZ_IS_GUNU = 1  # iki belge arasında hoş görülen belgesiz iş günü (eski kural: 4 takvim günü)


@dataclass(frozen=True)
class OncekiBelirsiz:
    """Aynı hesabın önceki en yeni gününde farklı kapanışlı birden çok belge var (mükerrer): hangisinin doğru olduğu tahmin edilmez.
    None'dan ("önceki ekstre hiç yok", ilk gün) ayrı tutulur: ilk gün istisnası (T-65) buna uygulanmaz."""

    tarih: date


# Önceki ekstre: (tarih, kapanış) ya da (tarih, kapanış, para birimi); para birimi verilmezse bugünküyle aynı sayılır (saf sınama).
# None: önceki ekstre sistemde yok (ilk gün). OncekiBelirsiz: önceki gün var ama kapanışı belirsiz.
OncekiEkstre = tuple[date, Decimal] | tuple[date, Decimal, str] | OncekiBelirsiz


@dataclass(frozen=True)
class Denetim:
    ad: str  # hareketler · sureklilik · banka_toplamlari
    durum: str  # tuttu · tutmadi · yapilamadi
    aciklama: str  # Türkçe cümle (aciklama.yaz ile kurulur)
    kod: str = ""  # açıklamanın kodu (aciklama.py); boşsa cümle olduğu gibi kullanılır (yalnız elle kurulan sınamada)
    degerler: dict[str, object] = field(default_factory=dict, hash=False)

    def metin(self, dil: str = "tr") -> str:
        return yaz(self.kod, self.degerler, dil) if self.kod else self.aciklama


@dataclass(frozen=True)
class Dogrulama:
    sonuc: str  # dogrulandi · dogrulanamadi · okunamadi
    denetimler: tuple[Denetim, ...]

    def sorunlular(self) -> list[Denetim]:
        """Tutmayan ya da yapılamayan denetimler. Bankanın toplamları zorunlu değildir: yalnız TUTMADIYSA sayılır."""
        return [d for d in self.denetimler if d.durum == "tutmadi" or (d.durum == "yapilamadi" and d.ad != "banka_toplamlari")]

    def ozet(self, dil: str = "tr") -> str:
        """Ekranda gösterilecek tek satır: sorunlu denetimlerin açıklamaları."""
        return "; ".join(d.metin(dil) for d in self.sorunlular())

    def ayrinti(self) -> list[dict[str, object]]:
        """Sorunlu denetimler kod ve değerleriyle (sonucun nedenine girer; her dilde yeniden kurulur)."""
        return [{"kod": d.kod, "degerler": d.degerler} for d in self.sorunlular() if d.kod]

    def yalniz_ilk_gun(self) -> bool:
        """DOĞRULANAMADI'nın tek nedeni "önceki ekstre sistemde yok" mu? (belge kendi içinde tuttu; ilk gün istisnası, T-65).
        Açılışı olmayan belge, çok eski ya da başka para birimindeki önceki ekstre, belirsiz önceki gün: hayır."""
        sorunlular = self.sorunlular()
        return self.sonuc == "dogrulanamadi" and len(sorunlular) == 1 and sorunlular[0].ad == "sureklilik"             and sorunlular[0].kod == "sureklilik_ilk_gun"


def _d(ad: str, durum: str, kod: str, **degerler: object) -> Denetim:
    return Denetim(ad, durum, yaz(kod, degerler, "tr"), kod, degerler)


def _hareketler(e: Ekstre) -> Denetim:
    if e.acilis is None:
        return _d("hareketler", "yapilamadi", "hareketler_acilis_yok")
    hesaplanan = topla([e.acilis, *(h.tutar for h in e.hareketler)])
    if hesaplanan == e.kapanis:
        kod = "hareketler_tuttu" if e.hareketler else "hareketler_tuttu_hareketsiz"
        return _d("hareketler", "tuttu", kod, acilis=duz_yaz(e.acilis), kapanis=duz_yaz(e.kapanis))
    return _d("hareketler", "tutmadi", "hareketler_tutmadi", hesaplanan=duz_yaz(hesaplanan), kapanis=duz_yaz(e.kapanis))


def _sureklilik(e: Ekstre, onceki: OncekiEkstre | None, tatiller: Iterable[date] = ()) -> Denetim:
    if onceki is None:
        return _d("sureklilik", "yapilamadi", "sureklilik_ilk_gun")
    if isinstance(onceki, OncekiBelirsiz):  # dünün kapanışı belirsiz (mükerrer belge): ilk gün değil, tahmin de yok
        if not onceki.tarih < e.tarih:
            raise ValueError("önceki ekstre bu ekstreden önceki bir güne ait olmalı")
        return _d("sureklilik", "yapilamadi", "sureklilik_onceki_belirsiz", onceki_tarih=onceki.tarih.isoformat())
    onceki_tarih, onceki_kapanis = onceki[0], onceki[1]
    onceki_para_birimi = onceki[2] if len(onceki) > 2 else e.para_birimi  # type: ignore[misc]
    if not onceki_tarih < e.tarih:
        raise ValueError("önceki ekstre bu ekstreden önceki bir güne ait olmalı")
    if aradaki_is_gunu_sayisi(onceki_tarih, e.tarih, tatiller) > EN_COK_BELGESIZ_IS_GUNU:  # T-38: iş günü sayılır, takvim günü değil
        return _d("sureklilik", "yapilamadi", "sureklilik_cok_eski", onceki_tarih=onceki_tarih.isoformat())
    if onceki_para_birimi != e.para_birimi:  # GPT S4: USD 100 ile TRY 100 "sürekli" değildir
        return _d("sureklilik", "yapilamadi", "sureklilik_para_birimi", onceki_tarih=onceki_tarih.isoformat(),
                  onceki_para_birimi=onceki_para_birimi, para_birimi=e.para_birimi)
    if e.acilis is None:
        return _d("sureklilik", "yapilamadi", "sureklilik_acilis_yok")
    degerler = {"onceki_tarih": onceki_tarih.isoformat(), "onceki_kapanis": duz_yaz(onceki_kapanis)}
    if e.acilis == onceki_kapanis:
        return _d("sureklilik", "tuttu", "sureklilik_tuttu", **degerler)
    return _d("sureklilik", "tutmadi", "sureklilik_tutmadi", **degerler, acilis=duz_yaz(e.acilis))


def _banka_toplamlari(e: Ekstre) -> Denetim:
    if e.banka_borc_toplami is None and e.banka_alacak_toplami is None:
        return _d("banka_toplamlari", "yapilamadi", "banka_toplamlari_yok")
    borc = topla([-h.tutar for h in e.hareketler if h.tutar < 0])
    alacak = topla([h.tutar for h in e.hareketler if h.tutar > 0])
    tutmayan = [{"taraf": taraf, "banka": duz_yaz(banka), "hareketler": duz_yaz(bizim)}
                for taraf, banka, bizim in (("borc", e.banka_borc_toplami, borc), ("alacak", e.banka_alacak_toplami, alacak))
                if banka is not None and banka != bizim]
    if tutmayan:
        return _d("banka_toplamlari", "tutmadi", "banka_toplamlari_tutmadi", tutmayanlar=tutmayan)
    return _d("banka_toplamlari", "tuttu", "banka_toplamlari_tuttu")


def dogrula(e: Ekstre, onceki: OncekiEkstre | None, tatiller: Iterable[date] = ()) -> Dogrulama:
    """Ekstreyi üç denetimden geçirir. `onceki`: aynı IBAN'ın bundan önceki en yeni ekstresinin (tarih, kapanış[, para birimi]);
    `tatiller`: resmî tatil günleri (süreklilikte boşluk sayılmaz)."""
    denetimler = (_hareketler(e), _sureklilik(e, onceki, tatiller), _banka_toplamlari(e))
    durum = {d.ad: d.durum for d in denetimler}
    if "tutmadi" in durum.values():
        sonuc = "okunamadi"
    elif durum["hareketler"] == "tuttu" and durum["sureklilik"] == "tuttu":
        sonuc = "dogrulandi"
    else:
        sonuc = "dogrulanamadi"
    return Dogrulama(sonuc, denetimler)
