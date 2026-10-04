"""
Eksik ekstre taslaklarının hesapları (T-134) — sabah toplamanın (toplama_api.py) "eksik" dediği hesaplar, banka banka; saf.

- Kaynak toplamanın gövdesidir: ekranda kırmızı "Ekstre yok" görünen hesap ile taslağa giren hesap AYNI karardan çıkar (ikinci bir
  hesap yolu yok). Okunan, çelişen (belgesi var, seçim bekliyor) ve ekstresi beklenmeyen hesap (hesap listesinde ay sonu istisnası
  işaretli, payroll gibi — T-114) girmez; eksik hesabı olmayan banka listede yoktur. Sıra toplamanınki: banka kodu, hesap listesi sırası.
- Tablonun banka, şube ve SAP hesap no hücreleri günün T-Base raporundan gelir (Tuğçe tabloyu T-Base'den kopyalıyor): hesabın o güne
  ait ilk rapor satırı (yükleme sırası, satır sırası). Rapor yoksa, hesap raporda yoksa ya da hücre boşsa banka adı hesap listesinden;
  şube ve SAP no boş kalır — uydurulmaz.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from ..okuyucular.tbase import RaporSatiri


@dataclass(frozen=True)
class EksikHesap:
    kod: str  # hesap listesindeki kısa ad (yoksa IBAN)
    banka: str  # T-Base'in yazdığı banka adı; rapor satırı yoksa hesap listesindeki banka adı
    sube: str  # T-Base'in şubesi; yoksa ""
    para_birimi: str  # üç harfli kod (TRY, USD…)
    iban: str
    sap_hesap_no: str  # T-Base'in SAP hesap no'su; yoksa ""


@dataclass(frozen=True)
class EksikBanka:
    kod: str  # hesap listesindeki banka kodu
    ad: str  # hesap listesindeki banka adı (taslağın konusu ve dosya adı bununla)
    hesaplar: tuple[EksikHesap, ...]


def _rapor_satirlari(satirlar: Iterable[RaporSatiri], tarih: date) -> dict[str, RaporSatiri]:
    """IBAN → günün ilk T-Base satırı (başka güne ait satır sayılmaz)."""
    ilk: dict[str, RaporSatiri] = {}
    for satir in satirlar:
        if satir.tarih == tarih:
            ilk.setdefault(satir.iban, satir)
    return ilk


def eksik_bankalar(bankalar: Sequence[Mapping[str, object]], rapor_satirlari: Iterable[RaporSatiri], tarih: date) -> list[EksikBanka]:
    """Toplama gövdesinin `bankalar`ından ekstresi gelmeyen (durum "eksik") hesaplar, banka banka; T-Base hücreleriyle."""
    rapor = _rapor_satirlari(rapor_satirlari, tarih)
    sonuc: list[EksikBanka] = []
    for banka in bankalar:
        hesaplar = []
        for hesap in banka["hesaplar"]:  # type: ignore[attr-defined]
            if hesap["durum"] != "eksik":
                continue
            satir = rapor.get(hesap["iban"])
            hesaplar.append(EksikHesap(
                kod=str(hesap["kod"]), banka=(satir.banka.strip() if satir else "") or str(banka["ad"]),
                sube=satir.sube.strip() if satir else "", para_birimi=str(hesap["paraBirimi"]), iban=str(hesap["iban"]),
                sap_hesap_no=satir.sap_hesap_no.strip() if satir else ""))
        if hesaplar:
            sonuc.append(EksikBanka(str(banka["kod"]), str(banka["ad"]), tuple(hesaplar)))
    return sonuc


def eksik_hesap_sayisi(bankalar: Iterable[EksikBanka]) -> int:
    return sum(len(b.hesaplar) for b in bankalar)
