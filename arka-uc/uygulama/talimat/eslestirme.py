"""
Talimat ↔ T-Base satırı eşleştirmesi (T-197) — saf; girdi günün listesinin satırları (motorun okuduğu alanlar) ve okunmuş talimatlar.

Vadeli (Tuğçe 01.11): aynı hesap (IBAN), talimatın Valör'ü = T-Base Value Date VE Vade'si = Mature Date olan talimat o satırın adayıdır;
  alanlar kuruşu kuruşuna: Miktar = Amount (anapara), Brüt Faiz = Interest (faiz), Yasal Kesintiler = Withholding Tax (stopaj),
  Net Faiz = Net Gain (net_kazanc).
Döviz (Tuğçe 01.11 txt §6: "TBASE Amount = talimattaki Amount"): Döviz Cinsi = Currency VE Tutar = Amount VE tarih (Valör = Value Date
  ya da belgenin tarihi = Transaction Date) olan talimat o satırın adayıdır; başka alan karşılaştırılmaz. Kur ve TL karşılığı
  KARŞILAŞTIRILMAZ, yalnız gösterilir: gerçek veride (16.09, 01.11 denetimi) listenin kuru 4 hane, talimatınki 6; talimatın
  "TL Karşılığı" KGV dahil, listenin Corr. Amount'u hariç (Tax Amount ayrı) — kuruşu kuruşuna kural her gerçek talimatı
  "tutmuyor" sayardı. Tutarı tutmayan talimat aday olmaz: satır "talimat_yok", talimat "satirsiz" (ikisi de uyarı).
İkisinde de:
  tek aday → alanlar tutuyorsa `eslesti`, biri tutmazsa `tutmuyor` (tutmayan alanlar listelenir; tolerans YOK)
  aday yok  → `talimat_yok` (sessiz "tamam" değil: satır incelenmeli)
  >1 aday   → `birden_cok` (hangisi olduğu tahmin edilmez, insana düşer)
  aynı talimat birden çok satırın TEK adayı → o satırların hepsi `paylasilan` (dosya yazılır; 🔴 01.11 inceleme: aynı gün aynı döviz aynı
             tutarda iki işlem + tek talimat iki satırda da "eşleşti" diyordu — ikinci satırın talimatı sessizce yok sayılıyordu)
Hiçbir satıra bağlanmayan talimat `satirsiz` (uyarı: T-Base'de karşılığı yok). "Yasal Kesintiler = Withholding Tax" Tuğçe'nin eşitliği; T-Base'in Other Tax / Fund'u sıfırdan
farklıysa bu eşitlik tutmayabilir — motor bunu `tutmuyor` olarak GÖSTERİR, gizlemez (12.10 incelemesindeki açık soru).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from .okuma import Talimat
from .okuma_doviz import DovizTalimati

ALANLAR = (("anapara", "miktar"), ("faiz", "brut_faiz"), ("stopaj", "yasal_kesintiler"), ("net_kazanc", "net_faiz"))
DOVIZ_ALANLARI = (("valor_tarihi", "valor"),)  # Tuğçe'nin kuralı: tutar anahtardır; valör farkı yalnız gösterilir (tutmuyor: valör)
DURUMLAR = ("eslesti", "tutmuyor", "talimat_yok", "birden_cok", "paylasilan", "satirsiz", "okunamadi")  # talimat_eslesme.durum (göç 0032, 0034)


class VadeliAlanlari(Protocol):
    @property
    def satir_no(self) -> int: ...
    @property
    def iban(self) -> str: ...
    @property
    def valor_tarihi(self) -> date: ...
    @property
    def vade_tarihi(self) -> date: ...
    @property
    def anapara(self) -> Decimal: ...
    @property
    def faiz(self) -> Decimal: ...
    @property
    def stopaj(self) -> Decimal: ...
    @property
    def net_kazanc(self) -> Decimal: ...


class DovizAlanlari(Protocol):
    @property
    def satir_no(self) -> int: ...
    @property
    def islem_tarihi(self) -> date: ...
    @property
    def valor_tarihi(self) -> date: ...
    @property
    def para_birimi(self) -> str: ...
    @property
    def tutar(self) -> Decimal: ...
    @property
    def kur(self) -> Decimal: ...
    @property
    def karsi_tutar(self) -> Decimal: ...


@dataclass(frozen=True)
class Eslesme:
    satir_no: int
    durum: str
    dosya_id: int | None  # eşleşen / tutmayan talimatın dosyası; talimat_yok ve birden_cok'ta None
    talimat: Talimat | DovizTalimati | None
    tutmayan: tuple[str, ...] = ()  # tutmuyor: T-Base alan adları (vadeli: anapara, faiz, stopaj, net_kazanc; döviz: valor_tarihi)


@dataclass(frozen=True)
class Satirsiz:
    dosya_id: int
    talimat: Talimat | DovizTalimati


def _vadeli_aday_mi(satir: VadeliAlanlari, t: Talimat | DovizTalimati) -> bool:
    return isinstance(t, Talimat) and t.iban == satir.iban and t.valor == satir.valor_tarihi and t.vade == satir.vade_tarihi


def _doviz_aday_mi(satir: DovizAlanlari, t: Talimat | DovizTalimati) -> bool:
    if not isinstance(t, DovizTalimati) or t.para_birimi != satir.para_birimi or t.tutar != satir.tutar:
        return False
    return t.valor == satir.valor_tarihi or (t.islem_tarihi is not None and t.islem_tarihi == satir.islem_tarihi)


def _eslestir(satirlar: Sequence[object], talimatlar: Sequence[tuple[int, Talimat | DovizTalimati]],
              aday_mi: Callable[[object, Talimat | DovizTalimati], bool],
              alanlar: tuple[tuple[str, str], ...]) -> tuple[list[Eslesme], list[Satirsiz]]:
    kullanilan: set[int] = set()
    kararlar: list[tuple[int, object, list[tuple[int, Talimat | DovizTalimati]]]] = []
    tek_adayi_olanlar: dict[int, int] = {}  # talimat dosya no → kaç satırın tek adayı
    for satir in satirlar:
        adaylar = [(d, t) for d, t in talimatlar if aday_mi(satir, t)]
        kararlar.append((int(getattr(satir, "satir_no")), satir, adaylar))
        kullanilan.update(d for d, _ in adaylar)
        if len(adaylar) == 1:
            tek_adayi_olanlar[adaylar[0][0]] = tek_adayi_olanlar.get(adaylar[0][0], 0) + 1
    eslesmeler: list[Eslesme] = []
    for satir_no, satir, adaylar in kararlar:
        if not adaylar:
            eslesmeler.append(Eslesme(satir_no, "talimat_yok", None, None))
            continue
        if len(adaylar) > 1:
            eslesmeler.append(Eslesme(satir_no, "birden_cok", None, None))
            continue
        dosya_id, t = adaylar[0]
        if tek_adayi_olanlar[dosya_id] > 1:  # aynı talimat birden çok satırın tek adayı: hiçbiri 'eşleşti' sayılmaz
            eslesmeler.append(Eslesme(satir_no, "paylasilan", dosya_id, t))
            continue
        tutmayan = tuple(alan for alan, t_alan in alanlar if getattr(satir, alan) != getattr(t, t_alan))
        eslesmeler.append(Eslesme(satir_no, "tutmuyor" if tutmayan else "eslesti", dosya_id, t, tutmayan))
    satirsizlar = [Satirsiz(d, t) for d, t in talimatlar if d not in kullanilan]
    return eslesmeler, satirsizlar


def eslestir(satirlar: Sequence[VadeliAlanlari], talimatlar: Sequence[tuple[int, Talimat | DovizTalimati]]) -> tuple[list[Eslesme], list[Satirsiz]]:
    """Vadeli: (satır başına eşleşme — satır sırasıyla, satırsız VADELİ talimatlar — dosya sırasıyla). Döviz talimatı burada aday
    olmaz ve satırsız sayılmaz (eslestir_doviz'e gider)."""
    vadeli = [(d, t) for d, t in talimatlar if isinstance(t, Talimat)]
    return _eslestir(satirlar, vadeli, _vadeli_aday_mi, ALANLAR)  # type: ignore[arg-type]


def eslestir_doviz(satirlar: Sequence[DovizAlanlari], talimatlar: Sequence[tuple[int, Talimat | DovizTalimati]]) -> tuple[list[Eslesme], list[Satirsiz]]:
    """Döviz: (satır başına eşleşme, satırsız DÖVİZ talimatlar). Döviz listesi yoksa (satır yok) her döviz talimatı satırsızdır."""
    doviz = [(d, t) for d, t in talimatlar if isinstance(t, DovizTalimati)]
    return _eslestir(satirlar, doviz, _doviz_aday_mi, DOVIZ_ALANLARI)  # type: ignore[arg-type]
