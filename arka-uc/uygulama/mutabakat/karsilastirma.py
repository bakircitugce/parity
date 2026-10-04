"""
Karşılaştırma motoru (T-15) — her hesap için SAP, T-Base ve banka kapanışı; tek sonuç, nedeni ve tutmayan taraf.

Sonuç önceliği (bir hesapta ilk tutan kural; testler/ornekler/README.md):
  1 raporda_yok · 2 yanlis_gun / ekstre_yok · 3 mukerrer_belge · 4 okunamadi · 5 bakiye_bos · 6 para_birimi_farkli ·
  7 fark · 8 ok (notlu: ilk gün T-65 · zincir kesik 04.10 · ekstre zinciri doğrulanamadı T-119) · 9 ok
- İlk gün istisnası (T-65, ürün sahibi 28.09.2026): tutarlar eşit, belge kendi içinde tuttu ve doğrulamanın tek yapılamayan denetimi
  "önceki ekstre sistemde yok" ise sonuç OK, nedeni `ok_ilk_gun` (notlu).
- Zincir kesik (ürün sahibi onayı 04.10.2026): tutarlar eşit, belge kendi içinde tuttu ve tek yapılamayan denetim süreklilik — önceki ekstre
  bir önceki iş gününün değil (dogrulama.py) — ise sonuç OK, nedeni `ok_zincir_kesik` (denetim nedende; not: "zincir kesik: …").
  Tutarlar eşit değilse olağan FARK: zincirin kesik olması farkı ne açıklar ne örter. 🔴 Eylül toplu koşusu: bu hesaplar "ekstre
  kendi içinde tutmuyor" diye OKUNAMADI görünüyordu.
- Zincir doğrulanamadı (T-119, Tuğçe 02.10: "doğrulanmadı kısmını çıkarabiliriz, kafa karışıklığı olmasın"; ürün sahibi 03.10: OK + küçük not):
  üç tutar eşit ama ekstre zinciri başka bir nedenle doğrulanamadıysa (önceki gün belirsiz, açılış yok, başka para birimi, iki sorun…)
  sonuç OK, nedeni `ok_dogrulanamadi` (notlu: denetimler nedende durur, ekranda küçük not, geniş Excel'de tam cümle). DOĞRULANAMADI
  sonucu artık ÜRETİLMEZ; eski çalıştırmalarda kayıtlı duran satırlar için etiketler kalır. Ay sonu kuralı: notlu OK denk sayılır.
- Tolerans (varsayılan 0,00) ayarlardan gelir: |a − b| ≤ tolerans eşit sayılır. Varsayılan kuruşu kuruşuna.
- Fark kaynağı: `tutmayan` hangi tarafın ayrıldığını söyler (banka: SAP = T-Base ≠ banka · tbase · sap · hepsi);
  üç ikilinin farkı ayrıca tutulur (banka − SAP, banka − T-Base, T-Base − SAP).
- Güvenilmeyen banka kapanışı (okunamadı, mükerrer, yanlış gün) sonuçta gösterilmez; boş kalır.
- Tarih bazı ayarı çalıştırmayla birlikte kaydedilir; v1'de kapanışlar belgelerden olduğu gibi alınır.
- Neden kod ve değerle de tutulur (`ayrinti`); Türkçe cümle `sebep`, başka dildeki cümle aciklama.py'de aynı değerlerden kurulur.
Saf modüldür: veritabanına dokunmaz; aynı girdiyle hep aynı sonucu verir.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..aciklama import yaz, metin
from ..okuyucular.tbase import RaporSatiri
from ..para import duz_yaz
from .kapsam import BeklenenHesap, GunBelgesi, GunKapsami, HesapKapsami, Uyari


@dataclass(frozen=True)
class HesapSonucu:
    hesap: BeklenenHesap
    sonuc: str
    sap: Decimal | None
    tbase: Decimal | None
    banka: Decimal | None
    fark_banka_sap: Decimal | None
    fark_banka_tbase: Decimal | None
    fark_tbase_sap: Decimal | None
    tutmayan: str  # "" · banka · tbase · sap · hepsi
    sebep: str
    rapor_satiri: RaporSatiri | None
    belge: GunBelgesi | None  # karşılaştırmada kullanılan ekstre (tek ve güvenilir olduğunda)
    ayrinti: dict[str, object] = field(default_factory=dict, hash=False)  # nedenin kodu ve değerleri (aciklama.py)


@dataclass(frozen=True)
class GunSonucu:
    tarih: date
    rapor_dosyasi: str
    tolerans: Decimal
    sonuclar: tuple[HesapSonucu, ...]
    uyarilar: tuple[Uyari, ...]

    def sayilar(self) -> dict[str, int]:
        return dict(Counter(s.sonuc for s in self.sonuclar))


def _sonuc(k: HesapKapsami, sonuc: str, neden: tuple[str, dict[str, object]], rapor: RaporSatiri | None = None,
           belge: GunBelgesi | None = None, tutmayan: str = "", farklar: tuple[Decimal | None, ...] = (None, None, None)) -> HesapSonucu:
    """`neden`: (açıklama kodu, değerleri) — Türkçe cümle buradan kurulur, kod ve değerler `ayrinti`da saklanır."""
    kod, degerler = neden
    banka = belge.ekstre.kapanis if belge else None
    ayrinti: dict[str, object] = {"kod": kod, "degerler": degerler}
    if belge is not None and belge.ekstre.bakiye_kaynagi in ("onceki_gun", "sifir"):
        # T-118: bankanın bakiyesi ekstreden değil, hareketsiz gün kuralından — OK'ta da farkta da görünür (sessiz değil)
        tarih = belge.ekstre.bakiye_kaynagi_tarihi
        ayrinti["ek"] = {"kod": f"bakiye_kaynagi_{belge.ekstre.bakiye_kaynagi}", "degerler": {"tarih": tarih.isoformat()} if tarih else {}}
    return HesapSonucu(k.hesap, sonuc, rapor.sap if rapor else None, rapor.tbase if rapor else None, banka, *farklar, tutmayan,
                       metin(ayrinti, "tr"), rapor, belge, ayrinti)


def _tutmayan(sap: Decimal, tbase: Decimal, banka: Decimal, esit) -> str:  # type: ignore[no-untyped-def]
    if esit(sap, tbase) and not esit(sap, banka):
        return "banka"
    if esit(sap, banka) and not esit(sap, tbase):
        return "tbase"
    if esit(tbase, banka) and not esit(sap, tbase):
        return "sap"
    return "hepsi"


_DOGRULAMA_SIRASI = {"dogrulandi": 0, "dogrulanamadi": 1, "okunamadi": 2}


def ayni_kapanis(belgeler: tuple[GunBelgesi, ...]) -> bool:
    """Aynı hesap-gün için gelen belgelerin hepsi aynı kapanışı söylüyor mu? (Aynı ekstrenin iki kopyası — bankanın PDF + Excel eki,
    e-posta eki + klasöre kaydedilmiş hâli — insanın seçmesini gerektiren bir çelişki değildir; farklı kapanış çelişkidir.)"""
    return len({(b.ekstre.kapanis, b.ekstre.para_birimi) for b in belgeler}) == 1


def en_iyi_belge(belgeler: tuple[GunBelgesi, ...]) -> GunBelgesi:
    """Aynı kapanışlı kopyalar arasından en iyi doğrulanmış olan (doğrulandı > doğrulanamadı > okunamadı; eşitse ilk gelen)."""
    return min(belgeler, key=lambda b: _DOGRULAMA_SIRASI.get(b.dogrulama.sonuc, 3))


def hesap_karsilastir(k: HesapKapsami, tolerans: Decimal) -> HesapSonucu:
    """Bir hesabın sonucu (öncelik sırasıyla ilk tutan kural)."""
    tek_belge = k.o_gun[0] if len(k.o_gun) == 1 else None
    if not k.rapor_satirlari:
        guvenilir = tek_belge if tek_belge and tek_belge.dogrulama.sonuc != "okunamadi" else None
        return _sonuc(k, "raporda_yok", ("raporda_yok", {}), belge=guvenilir)
    rapor = k.rapor_satirlari[0]
    if not k.o_gun:
        if k.baska_gun:
            tarihler = sorted({b.ekstre.tarih.isoformat() for b in k.baska_gun})
            return _sonuc(k, "yanlis_gun", ("yanlis_gun", {"tarihler": tarihler}), rapor)
        return _sonuc(k, "ekstre_yok", ("ekstre_yok", {}), rapor)
    if len(k.rapor_satirlari) > 1:
        return _sonuc(k, "mukerrer_belge", ("mukerrer_rapor", {}), rapor)
    if len(k.o_gun) > 1 and not ayni_kapanis(k.o_gun):
        kapanislar = [duz_yaz(b.ekstre.kapanis) for b in k.o_gun]
        return _sonuc(k, "mukerrer_belge", ("mukerrer_ekstre", {"adet": len(k.o_gun), "kapanislar": kapanislar}), rapor)
    belge = en_iyi_belge(k.o_gun)  # tek belge ya da aynı kapanışı söyleyen kopyalar (Ziraat PDF + Excel eki, T-52): en iyi doğrulanmışı esas
    if belge.dogrulama.sonuc == "okunamadi":
        return _sonuc(k, "okunamadi", ("okunamadi", {"denetimler": belge.dogrulama.ayrinti()}), rapor)
    if rapor.sap is None or rapor.tbase is None:
        bos = [ad for ad, deger in (("sap", rapor.sap), ("tbase", rapor.tbase)) if deger is None]
        return _sonuc(k, "bakiye_bos", ("bakiye_bos", {"bos": bos}), rapor, belge)
    birimler = (k.hesap.para_birimi, rapor.para_birimi, belge.ekstre.para_birimi)
    if len(set(birimler)) > 1:
        neden = ("para_birimi_farkli", {"hesap": birimler[0], "rapor": birimler[1], "ekstre": birimler[2]})
        return _sonuc(k, "para_birimi_farkli", neden, rapor, belge)
    sap, tbase, banka = rapor.sap, rapor.tbase, belge.ekstre.kapanis
    farklar = (banka - sap, banka - tbase, tbase - sap)
    esit = lambda a, b: abs(a - b) <= tolerans  # noqa: E731
    if not (esit(sap, tbase) and esit(sap, banka) and esit(tbase, banka)):
        neden = ("fark", {"banka_sap": duz_yaz(farklar[0]), "banka_tbase": duz_yaz(farklar[1]), "tbase_sap": duz_yaz(farklar[2])})
        return _sonuc(k, "fark", neden, rapor, belge, _tutmayan(sap, tbase, banka, esit), farklar)
    if belge.dogrulama.yalniz_ilk_gun():  # T-65: sistemdeki ilk belge; tutarlar eşit ve belge kendi içinde tuttu → notlu OK
        return _sonuc(k, "ok", ("ok_ilk_gun", {}), rapor, belge, farklar=farklar)
    if belge.dogrulama.yalniz_zincir_kesik():  # 04.10: önceki ekstre bir önceki iş gününün değil; tutarlar eşit, belge tuttu → notlu OK
        return _sonuc(k, "ok", ("ok_zincir_kesik", {"denetimler": belge.dogrulama.ayrinti()}), rapor, belge, farklar=farklar)
    if belge.dogrulama.sonuc == "dogrulanamadi":  # T-119: notlu OK (eskiden DOĞRULANAMADI); denetimler nedende
        return _sonuc(k, "ok", ("ok_dogrulanamadi", {"denetimler": belge.dogrulama.ayrinti()}), rapor, belge, farklar=farklar)
    return _sonuc(k, "ok", ("ok", {}), rapor, belge, farklar=farklar)


def karsilastir(kapsam: GunKapsami, tolerans: Decimal = Decimal("0.00")) -> GunSonucu:
    """Günün bütün hesapları, beklenen hesap listesinin sırasıyla."""
    if tolerans < 0:
        raise ValueError("tolerans eksi olamaz")
    return GunSonucu(kapsam.tarih, kapsam.rapor_dosyasi, tolerans, tuple(hesap_karsilastir(k, tolerans) for k in kapsam.hesaplar),
                     kapsam.uyarilar)
