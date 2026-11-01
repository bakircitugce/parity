"""
Karşılaştırma motoru (T-15) — her hesap için SAP, T-Base ve banka kapanışı; tek sonuç, nedeni ve tutmayan taraf.

Sonuç önceliği (bir hesapta ilk tutan kural; testler/ornekler/README.md):
  1 raporda_yok · 2 yanlis_gun / ekstre_yok · 3 mukerrer_belge · 4 okunamadi · 5 bakiye_bos · 6 para_birimi_farkli ·
  7 fark · 8 ok (notlu: ilk gün T-65 · zincir kesik 04.10 · hafta sonu arası T-172 · ekstre zinciri doğrulanamadı T-119 · günün sonundan
  önceki anın bakiyesi P1 01.11 — `ok_anlik`, saat cümlede; FARK'ta da cümlenin sonunda) · 9 ok
- İlk gün istisnası (T-65, ürün sahibi 28.09.2026): tutarlar eşit, belge kendi içinde tuttu ve doğrulamanın tek yapılamayan denetimi
  "önceki ekstre sistemde yok" ise sonuç OK, nedeni `ok_ilk_gun` (notlu).
- Zincir kesik (ürün sahibi onayı 04.10.2026): tutarlar eşit, belge kendi içinde tuttu ve tek yapılamayan denetim süreklilik — önceki ekstre
  bir önceki iş gününün değil (dogrulama.py) — ise sonuç OK, nedeni `ok_zincir_kesik` (denetim nedende; not: "zincir kesik: …").
  Tutarlar eşit değilse olağan FARK: zincirin kesik olması farkı ne açıklar ne örter. 🔴 Eylül toplu koşusu: bu hesaplar "ekstre
  kendi içinde tutmuyor" diye OKUNAMADI görünüyordu.
- Hafta sonu / tatil arası (T-172, ürün sahibi onayı 05.10.2026): önceki ekstreyle arada iş günü yok ama takvim günü var ve açılış önceki
  kapanışı tutmuyor (o günlerin hareketi) — tutarlar eşitse OK, nedeni `ok_hafta_sonu` (not: iki tutar ve aradaki fark); değilse olağan FARK.
- Zincir doğrulanamadı (T-119, Tuğçe 02.10: "doğrulanmadı kısmını çıkarabiliriz, kafa karışıklığı olmasın"; ürün sahibi 03.10: OK + küçük not):
  üç tutar eşit ama ekstre zinciri başka bir nedenle doğrulanamadıysa (önceki gün belirsiz, açılış yok, başka para birimi, iki sorun…)
  sonuç OK, nedeni `ok_dogrulanamadi` (notlu: denetimler nedende durur, ekranda küçük not, geniş Excel'de tam cümle). DOĞRULANAMADI
  sonucu artık ÜRETİLMEZ; eski çalıştırmalarda kayıtlı duran satırlar için etiketler kalır. Ay sonu kuralı: notlu OK denk sayılır.
- Tolerans (varsayılan 0,00) ayarlardan gelir: |a − b| ≤ tolerans eşit sayılır. Varsayılan kuruşu kuruşuna.
- Fark kaynağı: `tutmayan` hangi tarafın ayrıldığını söyler (banka: SAP = T-Base ≠ banka · tbase · sap · hepsi);
  üç ikilinin farkı ayrıca tutulur (banka − SAP, banka − T-Base, T-Base − SAP).
- Güvenilmeyen banka kapanışı (okunamadı, mükerrer, yanlış gün) sonuçta gösterilmez; boş kalır.
- Bankayla karşılaştırılamayan satırda T-Base − SAP (T-171, ürün sahibi onayı 05.10.2026): ekstre yok (payroll dahil), yanlış gün,
  mükerrer ekstre, okunamadı ve para birimi farklı satırlarında T-Base ile SAP tek rapor satırından ikisi de varsa T-Base − SAP farkı
  yazılır (banka farkları boş); toleransı aşıyorsa nedenin sonuna "T-Base ile SAP farklı: …" eklenir (ek). Mükerrer raporda ve iki T-Base
  satırlı ekstresiz hesapta yazılmaz (hangi satır bilinmez). Bilinen sınır (bilerek, gerçek veride görülmedi): T-Base satırının para
  birimi hesap listesindekinden farklıysa fark o satırın para birimindedir ama hesabın para birimiyle gösterilir ve Pano'da onunla
  toplanır (hesap listesi ile T-Base çelişiyorsa ekstre gelen günde PARA BİRİMİ FARKLI zaten görünür). Karar tek yerde: tbase_sap_farki (sonuç satırı ve SQL eşi de onu izler —
  sorgular.py). 🔴 Yeni 7 gün denemesi (05.10): 09.03 ve 02.10'da payroll ve ekstresi gelmeyen hesaplarda T-Base ≠ SAP hiçbir yerde
  görünmüyordu; Tuğçe'nin Excel'i S sütunuyla yakalıyordu.
- Ekstresi gelmeyen hesapta T-Base ya da SAP boşsa (T-175, ürün sahibi 06.10.2026): tek rapor satırında nedenin sonuna "raporda SAP End
  boş (sıfır sayılmaz)" eklenir (ek; motor payroll'u bilmez — her ekstre yok satırına). Payroll'da bu satır incelenecek ve ay sonunda
  açıktır (sorgular.payroll_mu, ay_sonu.acik_hesap_mi).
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
from ..okuyucular.ekstre import gun_ici_saati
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


def tbase_sap_farki(tbase: Decimal | None, sap: Decimal | None, tolerans: Decimal) -> Decimal | None:
    """T-171: T-Base − SAP — ikisi de varsa ve fark toleransı AŞIYORSA (motorun `esit` kuralının T-Base / SAP ikilisi: |a − b| ≤ tolerans
    eşittir); eşitse ya da biri boşsa None. "T-Base ≠ SAP mi?" kararı tek yerde: motor (aşağıda), sonuç satırı
    (sorgular.satir_tbase_sap_farki) ve SQL eşi (sorgular.TBASE_SAP_AYRI; eşlik testi test_tbase_sap_ekstresiz_api.py
    test_sql_sayimi_ile_satir_karari_…) bunu izler."""
    if tbase is None or sap is None:
        return None
    fark = tbase - sap
    return fark if abs(fark) > tolerans else None


def _sonuc(k: HesapKapsami, sonuc: str, neden: tuple[str, dict[str, object]], rapor: RaporSatiri | None = None,
           belge: GunBelgesi | None = None, tutmayan: str = "", farklar: tuple[Decimal | None, ...] = (None, None, None),
           tbase_sap: Decimal | None = None, ek: dict[str, object] | None = None) -> HesapSonucu:
    """`neden`: (açıklama kodu, değerleri) — Türkçe cümle buradan kurulur, kod ve değerler `ayrinti`da saklanır. `tbase_sap` (T-171):
    bankayla karşılaştırılamayan satırda toleransı aşan T-Base − SAP — nedenin sonuna eklenir (ek). `ek`: nedene eklenecek bir denetim
    cümlesi (kod + değerler; T-172: hafta sonu arasından çıkan FARK)."""
    kod, degerler = neden
    banka = belge.ekstre.kapanis if belge else None
    ayrinti: dict[str, object] = {"kod": kod, "degerler": degerler}
    ekler: list[dict[str, object]] = [ek] if ek else []
    if tbase_sap is not None:  # T-171: kayıtlar arasında fark — ekstre gelmese de görünür (sessiz değil)
        ekler.append({"kod": "tbase_sap_farkli", "degerler": {"tbase_sap": duz_yaz(tbase_sap)}})
    if belge is not None and belge.ekstre.bakiye_kaynagi in ("onceki_gun", "sifir"):
        # T-118: bankanın bakiyesi ekstreden değil, hareketsiz gün kuralından — OK'ta da farkta da görünür (sessiz değil)
        tarih = belge.ekstre.bakiye_kaynagi_tarihi
        ekler.append({"kod": f"bakiye_kaynagi_{belge.ekstre.bakiye_kaynagi}", "degerler": {"tarih": tarih.isoformat()} if tarih else {}})
    if belge is not None and sonuc != "ok" and (saat := gun_ici_saati(belge.ekstre)):
        # P1 (01.11.2026): bankanın bakiyesi günün sonundan önceki bir ana ait (Yapı Kredi 16:46 cetveli kendi gününde) — FARK'ta ve öteki
        # sonuçlarda cümlenin sonunda söylenir; OK'ta nedenin kendisi söyler (ok_anlik, notlu)
        ekler.append({"kod": "bakiye_ani_gun_ici", "degerler": {"saat": saat}})
    zincir: dict[str, object] | None = None
    for ek in reversed(ekler):  # iki ek birlikte gerekebilir (para birimi farklı + hareketsiz gün): iç içe, sırayla yazılır (aciklama.metin)
        zincir = {**ek, "ek": zincir} if zincir else ek
    if zincir:
        ayrinti["ek"] = zincir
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
    # T-171: bankayla karşılaştırılamayan dallarda T-Base − SAP (tek rapor satırı ve iki değer de varsa; mükerrer raporda hangi satır bilinmez)
    tek_rapor = len(k.rapor_satirlari) == 1 and rapor.sap is not None and rapor.tbase is not None
    ekstresiz = (None, None, rapor.tbase - rapor.sap) if tek_rapor else (None, None, None)  # type: ignore[operator]
    ayri = tbase_sap_farki(rapor.tbase, rapor.sap, tolerans) if tek_rapor else None
    if not k.o_gun:
        if k.baska_gun:
            tarihler = sorted({b.ekstre.tarih.isoformat() for b in k.baska_gun})
            return _sonuc(k, "yanlis_gun", ("yanlis_gun", {"tarihler": tarihler}), rapor, farklar=ekstresiz, tbase_sap=ayri)
        # T-175: tek rapor satırında T-Base ya da SAP boşsa nedende söylenir ("raporda SAP End boş") — payroll'da bu satır incelenecek
        bos = [ad for ad, deger in (("sap", rapor.sap), ("tbase", rapor.tbase)) if deger is None] if len(k.rapor_satirlari) == 1 else []
        return _sonuc(k, "ekstre_yok", ("ekstre_yok", {}), rapor, farklar=ekstresiz, tbase_sap=ayri,
                      ek={"kod": "bakiye_bos", "degerler": {"bos": bos}} if bos else None)
    if len(k.rapor_satirlari) > 1:
        return _sonuc(k, "mukerrer_belge", ("mukerrer_rapor", {}), rapor)
    if len(k.o_gun) > 1 and not ayni_kapanis(k.o_gun):
        kapanislar = [duz_yaz(b.ekstre.kapanis) for b in k.o_gun]
        neden = ("mukerrer_ekstre", {"adet": len(k.o_gun), "kapanislar": kapanislar})
        return _sonuc(k, "mukerrer_belge", neden, rapor, farklar=ekstresiz, tbase_sap=ayri)
    belge = en_iyi_belge(k.o_gun)  # tek belge ya da aynı kapanışı söyleyen kopyalar (Ziraat PDF + Excel eki, T-52): en iyi doğrulanmışı esas
    if belge.dogrulama.sonuc == "okunamadi":
        return _sonuc(k, "okunamadi", ("okunamadi", {"denetimler": belge.dogrulama.ayrinti()}), rapor, farklar=ekstresiz, tbase_sap=ayri)
    if rapor.sap is None or rapor.tbase is None:
        bos = [ad for ad, deger in (("sap", rapor.sap), ("tbase", rapor.tbase)) if deger is None]
        return _sonuc(k, "bakiye_bos", ("bakiye_bos", {"bos": bos}), rapor, belge)
    birimler = (k.hesap.para_birimi, rapor.para_birimi, belge.ekstre.para_birimi)
    if len(set(birimler)) > 1:
        neden = ("para_birimi_farkli", {"hesap": birimler[0], "rapor": birimler[1], "ekstre": birimler[2]})
        return _sonuc(k, "para_birimi_farkli", neden, rapor, belge, farklar=ekstresiz, tbase_sap=ayri)
    sap, tbase, banka = rapor.sap, rapor.tbase, belge.ekstre.kapanis
    farklar = (banka - sap, banka - tbase, tbase - sap)
    esit = lambda a, b: abs(a - b) <= tolerans  # noqa: E731
    if not (esit(sap, tbase) and esit(sap, banka) and esit(tbase, banka)):
        neden = ("fark", {"banka_sap": duz_yaz(farklar[0]), "banka_tbase": duz_yaz(farklar[1]), "tbase_sap": duz_yaz(farklar[2])})
        # T-172 incelemesi: fark hafta sonu / tatil arasındaki hareketten olabilir — denetimin cümlesi (iki tutar, aradaki fark) nedende kalsın
        hafta_sonu = belge.dogrulama.ayrinti()[0] if belge.dogrulama.yalniz_hafta_sonu() else None
        return _sonuc(k, "fark", neden, rapor, belge, _tutmayan(sap, tbase, banka, esit), farklar, ek=hafta_sonu)
    notlu = _notlu_ok(belge)
    if saat := gun_ici_saati(belge.ekstre):
        # P1 (01.11.2026): bakiye günün sonundan önceki anın (16:46) — OK ama notlu, saat cümlede; başka not da varsa cümlenin sonuna eklenir
        ek = {"kod": "not_" + notlu[0][3:], "degerler": notlu[1]} if notlu else None
        return _sonuc(k, "ok", ("ok_anlik", {"saat": saat}), rapor, belge, farklar=farklar, ek=ek)
    return _sonuc(k, "ok", notlu or ("ok", {}), rapor, belge, farklar=farklar)


def _notlu_ok(belge: GunBelgesi) -> tuple[str, dict[str, object]] | None:
    """Üç tutar eşitken OK'ın notu (kod + değerler); nota gerek yoksa None. Sıra öncelik sırasıdır."""
    if belge.dogrulama.yalniz_ilk_gun():  # T-65: sistemdeki ilk belge; tutarlar eşit ve belge kendi içinde tuttu → notlu OK
        return "ok_ilk_gun", {}
    if belge.dogrulama.yalniz_zincir_kesik():  # 04.10: önceki ekstre bir önceki iş gününün değil; tutarlar eşit, belge tuttu → notlu OK
        return "ok_zincir_kesik", {"denetimler": belge.dogrulama.ayrinti()}
    if belge.dogrulama.yalniz_hafta_sonu():  # T-172: hafta sonu / tatil arasında açılış önceki kapanışı tutmuyor; tutarlar eşit → notlu OK
        return "ok_hafta_sonu", {"denetimler": belge.dogrulama.ayrinti()}
    if belge.dogrulama.sonuc == "dogrulanamadi":  # T-119: notlu OK (eskiden DOĞRULANAMADI); denetimler nedende
        return "ok_dogrulanamadi", {"denetimler": belge.dogrulama.ayrinti()}
    return None


def karsilastir(kapsam: GunKapsami, tolerans: Decimal = Decimal("0.00")) -> GunSonucu:
    """Günün bütün hesapları, beklenen hesap listesinin sırasıyla."""
    if tolerans < 0:
        raise ValueError("tolerans eksi olamaz")
    return GunSonucu(kapsam.tarih, kapsam.rapor_dosyasi, tolerans, tuple(hesap_karsilastir(k, tolerans) for k in kapsam.hesaplar),
                     kapsam.uyarilar)
