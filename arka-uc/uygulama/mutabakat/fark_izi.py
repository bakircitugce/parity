"""
Farkın izi (T-126, Perşembe vuruşu 1) — FARK çıkan hesapta günün ekstre hareketlerinden farkı açıklayanı bulur.

Sonuç FARK olduğunda ilk soru "fark nereden?"dır. Bankanın hareketleri zaten saklıdır (ekstre_hareket, göç 0004); burada aranan
tutara eşit TEK hareket bulunur, yoksa iki hareketin TOPLAMI, yoksa açıkça "yok" denir — tahmin yok, uydurma yok.

Aranan tutar BANKANIN hareketlerinde aranır; bu yüzden işareti "banka − ayrılan sistem" biçiminde kurulur: bankada görülen ama ayrılan
sisteme işlenmemiş bir hareket, bankanın bakiyesini o sistemden tam o tutarla (ve o işaretle) ayırır.
  tutmayan banka (SAP = T-Base ≠ banka) → banka − SAP     · "SAP ve T-Base'e işlenmemiş olabilir"
  tutmayan sap   (T-Base = banka ≠ SAP) → banka − SAP     · "SAP'a işlenmemiş olabilir"
  tutmayan tbase (SAP = banka ≠ T-Base) → banka − T-Base  · "T-Base'e işlenmemiş olabilir"
      T-Base − SAP ile aynı büyüklük, TERS işaret: T-Base − SAP = +0,01 ise bankada −0,01'lik bir ÇIKIŞ T-Base'e işlenmemiştir
      (bankanın +0,01'lik girişi değil — o giriş SAP'ta da var, T-Base'i bankanın üstüne çıkarmaz).
  tutmayan hepsi (üçü de farklı)        → banka − T-Base  · yalnız ipucu ("üç taraf da farklı")
Tolerans (çalıştırmanın ayarı; varsayılan 0,00): |hareket − aranan| ≤ tolerans eşit sayılır — karşılaştırmanın eşitliğiyle aynı.
Sıra: adaylar verilen sırayla (çağıran: tutarı tutan önce, sonra belge sırası; en çok HAREKET_SINIRI hareket); çiftler ilk hareketin
sırasıyla, en çok CIFT_SINIRI. Tek eşleşme birden çoksa hepsi aday olarak listelenir ("n aday").
Saf modüldür: veritabanına dokunmaz; aynı girdiyle hep aynı sonucu verir. Cümle burada değil aciklama.py'de (kod + değerler:
fark_izi_tek · fark_izi_cift · fark_izi_yok); sorgu ve JSON biçimi sorgular.farkin_izi'de.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..para import duz_yaz

HAREKET_SINIRI = 500  # çok hareketli günde taranan en çok hareket (çağıran tutarı tutanları öne alır: sınır eşleşmeyi düşürmez)
CIFT_SINIRI = 3  # gösterilen en çok ikili
DURUMLAR = ("tek", "cift", "yok")


@dataclass(frozen=True)
class IzHareketi:
    """Bankanın bir hareketi: tarih (belgede yoksa None), işaretli tutar (+ giriş, − çıkış), açıklama, referans."""

    tarih: date | None
    tutar: Decimal
    aciklama: str = ""
    referans: str = ""

    def kayit(self) -> dict[str, object]:
        """JSON'a yazılabilir biçim: tarih ISO ya da None, tutar düz metin ("-1540.00")."""
        return {"tarih": self.tarih.isoformat() if self.tarih else None, "tutar": duz_yaz(self.tutar),
                "aciklama": self.aciklama, "referans": self.referans}


@dataclass(frozen=True)
class FarkIzi:
    durum: str  # tek · cift · yok
    tutmayan: str  # banka · tbase · sap · hepsi
    aranan: Decimal  # bankanın hareketlerinde aranan işaretli tutar (banka − ayrılan sistem)
    gruplar: tuple[tuple[IzHareketi, ...], ...]  # tek: her grup tek hareket (aday) · cift: ikililer · yok: boş
    taranan: int  # bakılan hareket sayısı

    def ayrinti(self) -> dict[str, object]:
        """aciklama.metin'e giden kod ve değerler (JSON'a yazılabilir): cümle iki dilde oradan kurulur."""
        if self.durum == "yok":
            return {"kod": "fark_izi_yok", "degerler": {"sayi": self.taranan}}
        return {"kod": f"fark_izi_{self.durum}",
                "degerler": {"izler": [[h.kayit() for h in grup] for grup in self.gruplar], "islenmemis": self.tutmayan}}


def aranan_fark(tutmayan: str, banka_sap: Decimal | None, banka_tbase: Decimal | None) -> Decimal | None:
    """Tutmayan tarafa göre bankanın hareketlerinde aranan işaretli tutar (dosya başındaki tablo); FARK olmayan satırda None."""
    if tutmayan in ("banka", "sap"):
        return banka_sap
    if tutmayan in ("tbase", "hepsi"):
        return banka_tbase
    return None


def _ciftler(hareketler: Sequence[IzHareketi], aranan: Decimal, tolerans: Decimal) -> tuple[tuple[IzHareketi, IzHareketi], ...]:
    """Toplamı aranana eşit (toleransla) ikililer, ilk hareketin sırasıyla; her ikili bir kez; en çok CIFT_SINIRI.
    Tutarlar sıralı listede ikili aramayla bulunur: 500 hareket için 500 × 500 karşılaştırma yerine 500 × log(500)."""
    sirali = sorted(range(len(hareketler)), key=lambda i: hareketler[i].tutar)
    tutarlar = [hareketler[i].tutar for i in sirali]
    ciftler: list[tuple[IzHareketi, IzHareketi]] = []
    for i, h in enumerate(hareketler):
        hedef = aranan - h.tutar
        bas, son = bisect_left(tutarlar, hedef - tolerans), bisect_right(tutarlar, hedef + tolerans)
        esler = sorted(j for j in sirali[bas:son] if j > i)  # j > i: her ikili bir kez; ikinci hareket de belge sırasıyla
        ciftler += [(h, hareketler[j]) for j in esler]
        if len(ciftler) >= CIFT_SINIRI:
            break
    return tuple(ciftler[:CIFT_SINIRI])


def iz_bul(tutmayan: str, aranan: Decimal, hareketler: Sequence[IzHareketi], tolerans: Decimal = Decimal("0.00")) -> FarkIzi:
    """Farkın izi: tutarı aranana eşit hareket(ler) → "tek"; yoksa toplamı aranana eşit ikililer → "cift"; yoksa "yok".
    `aranan` işaretlidir (aranan_fark); eşitlik |a − b| ≤ tolerans."""
    if tolerans < 0:
        raise ValueError("tolerans eksi olamaz")
    tekler = tuple((h,) for h in hareketler if abs(h.tutar - aranan) <= tolerans)
    if tekler:
        return FarkIzi("tek", tutmayan, aranan, tekler, len(hareketler))
    ciftler = _ciftler(hareketler, aranan, tolerans)
    if ciftler:
        return FarkIzi("cift", tutmayan, aranan, ciftler, len(hareketler))
    return FarkIzi("yok", tutmayan, aranan, (), len(hareketler))
