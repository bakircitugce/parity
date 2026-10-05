"""
Günün kapsamı (T-14) — hangi hesaplar karşılaştırılacak ve her birinin elinde ne var.

- Liste gelen dosyalardan değil BEKLENEN HESAP LİSTESİNDEN çıkar: dosyası gelmeyen hesap da satırda görünür
  (EKSTRE YOK / RAPORDA YOK). Unutulan hesap sessizce kaybolmaz.
- O gün için T-Base raporu yoksa gün BAŞLAMAZ (`rapor_yok`). O güne ait satırı olan iki ayrı rapor varsa hangisinin
  esas olduğu tahmin edilmez (`birden_cok_rapor`); insan birini bırakır.
- Ekstreler belgenin kendi tarihine göre ayrılır: o günün ekstreleri ve günün dosyaları arasında gelen başka tarihli
  ekstreler (YANLIŞ GÜN adayı).
- Hesap sonucu olmayan her şey uyarıdır: listede olmayan hesap (rapor ya da ekstrede), hiç okunamayan dosya (adı ve nedeni),
  raporun okunamayan satırı, başka güne ait rapor, çok hesaplı belgede okunamayan hesap (T-122: dosya, kısaltılmış IBAN ya da hesap no,
  satır, neden — o hesap karşılaştırmada "ekstre yok", nedeni bu uyarıda). Uyarılar ekranda sonuç tablosunun üstünde ve raporun
  Özet'inde gösterilir.
- Cümle parçası taşıyan uyarının ayrıntısı KALIP + DEĞER olarak kurulur (T-96, Uyari.kalipli): Türkçe cümle kayda, kalıbın adı ve
  değerleri yanına; Türkçe dışındaki ekran ve rapor cümleyi aynı değerlerden kendi dilinde kurar (aciklama_uyari.py). Okuma
  uyarılarında okuyucunun nedeni Türkçe cümledir: öteki dilde okuma hatası KODUNUN başlığı yazılır.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import NamedTuple

from ..aciklama_uyari import turkce_ayrinti
from ..dogrulama import Dogrulama
from ..okuyucular.ekstre import Ekstre, KismiHata
from ..okuyucular.tbase import RaporOkumasi, RaporSatiri


class KapsamHatasi(ValueError):
    """Gün başlatılamaz. `kod`: rapor_yok · birden_cok_rapor."""

    def __init__(self, kod: str, mesaj: str) -> None:
        super().__init__(mesaj)
        self.kod = kod


@dataclass(frozen=True)
class BeklenenHesap:
    kimlik: int | None  # veritabanındaki hesap numarası (saf sınamada None olabilir)
    ad: str  # ekranda görünen kısa ad
    iban: str
    para_birimi: str


@dataclass(frozen=True)
class GunBelgesi:
    """Günün dosyalarından okunmuş bir ekstre, geldiği dosya ve doğrulaması."""

    dosya: str
    ekstre: Ekstre
    dogrulama: Dogrulama
    kendi_tarihi: date | None = None  # T-158: ay sonu gününe ileri yazılan belgenin kendi günü — veritabanına bu tarih yazılır (saklama)


@dataclass(frozen=True)
class HesapKapsami:
    hesap: BeklenenHesap
    rapor_dosyasi: str
    rapor_satirlari: tuple[RaporSatiri, ...]  # o güne ait satır(lar); normalde bir tane
    o_gun: tuple[GunBelgesi, ...]  # belgenin kendi tarihi o gün
    baska_gun: tuple[GunBelgesi, ...]  # günün dosyalarında gelen ama başka tarihli


class OkunamayanDosya(NamedTuple):
    """Hiç okunamayan dosya (hazirlik.dosyayi_oku): görünen adı, okuma hatasının kodu ve nedeni. Kod: okuyucunun kodu (dosya · baslik
    · tutar · tarih · formul · deger · bakiye_yok · okuyucu_yok) ya da tur_taninmadi · okuyucu_hatasi; neden okuyucunun Türkçe cümlesi."""

    ad: str
    kod: str
    neden: str


@dataclass(frozen=True)
class Uyari:
    tur: str  # listede_olmayan_hesap · okunamayan_dosya · hesap_okunamadi · rapor_satiri_okunamadi · rapor_baska_gun (+ calistirma.py ve islem_adimi.py'nin türleri)
    ayrinti: str  # Türkçe cümle (kayıttaki kanıt); dilden bağımsız uyarıda IBAN ya da dosya adı
    # Ayrıntının kalıbı ve değerleri (aciklama_uyari.KALIP): Türkçe dışındaki ekran ve rapor cümleyi bunlardan kurar. Dilden bağımsız
    # uyarıda boş. 🔴 T-96 denetimi (30.09): İngilizce ekranda (Sonuç → Uyarılar) ve İngilizce Excel'de (Summary → Warnings) okuyucunun
    # Türkçe cümlesi ve motorun Türkçe parçaları ("… şirketinin N satırı", "… listede yok", "satır N: …") görünüyordu.
    kalip: str = ""
    degerler: Mapping[str, object] = field(default_factory=dict, hash=False)

    @classmethod
    def kalipli(cls, tur: str, degerler: Mapping[str, object], *, kalip: str = "", neden: str | None = None) -> Uyari:
        """Ayrıntısı kalıptan kurulan uyarı (kalıp verilmezse türün adı). `neden`: okuma uyarısında okuyucunun Türkçe cümlesi (yalnız
        Türkçe cümleye girer; öteki dil okuma hatasının kodunun başlığını yazar)."""
        kalip = kalip or tur
        return cls(tur, turkce_ayrinti(kalip, degerler, neden), kalip, dict(degerler))

    def kayit(self) -> dict[str, object]:
        """Veritabanına (mutabakat_calismasi.uyarilar) ve oradan ekrana giden biçim. Kalıpsız uyarı yalnız tür + ayrıntı: T-96'dan
        önceki kayıtlarla aynı biçim; ekran ve rapor kalıpsız kaydın ayrıntısını her dilde olduğu gibi gösterir."""
        kayit: dict[str, object] = {"tur": self.tur, "ayrinti": self.ayrinti}
        if self.kalip:
            kayit |= {"kalip": self.kalip, "degerler": {ad: list(d) if isinstance(d, tuple) else d for ad, d in self.degerler.items()}}
        return kayit


def eslesmeyen_uyarisi(dosya: str, ekstre: Ekstre, durum: str, adaylar: Sequence[str]) -> Uyari:
    """Hesaba bağlanamayan ekstre (T-48; calistirma.py): hesap no listede yok (`yok`) ya da birden çok hesaba düşüyor (`coklu`).
    Belgenin kimliği hesap no'su, yoksa IBAN'ı; boş banka ve para birimi "-". 🔴 T-96 denetimi (30.09): IBAN'lı ama hesap no'suz
    belgede (para birimi yazmayan İş Bankası metin özeti, T-52: IBAN'ı listede yoksa bağlanamaz) uyarı kimliksiz ve boş parantezle
    yazılıyordu ("…:  (Türkiye İş Bankası, ) listede yok"); Oku adımı aynı belgeyi IBAN'ıyla gösteriyordu (okuma_api, aynı kural)."""
    degerler: dict[str, object] = {"dosya": dosya, "hesapNo": ekstre.hesap_no or ekstre.iban, "banka": ekstre.banka or "-",
                                   "paraBirimi": ekstre.para_birimi or "-"}
    if durum == "yok":
        return Uyari.kalipli("hesap_eslesmedi", degerler, kalip="hesap_listede_yok")
    return Uyari.kalipli("hesap_eslesmedi", degerler | {"adaylar": list(adaylar)}, kalip="hesap_birden_cok")


def hesap_kisalt(hesap: str) -> str:
    """Uyarıdaki hesap kimliği (T-122): IBAN kısaltılır ("TR46…1001" — uyarı kaydı ve rapor bütün numarayı taşımaz, Oku adımı tamamını
    gösterir); kısa hesap no ve "#sıra" olduğu gibi."""
    return f"{hesap[:4]}…{hesap[-4:]}" if len(hesap) > 12 else hesap


def hesap_okunamadi_uyarisi(dosya: str, hata: KismiHata) -> Uyari:
    """Çok hesaplı belgede okunamayan hesap (T-122; okuyucular/ekstre.KismiHata): ötekiler okundu, bu hesap karşılaştırmada "ekstre yok"
    olur ve nedeni bu uyarıda durur. Satırı biliniyorsa kalıp satırlı; bilinmiyorsa satırsız (kalıp yer tutucusu boş kalmaz).
    Okuyucunun nedeni Türkçe cümledir; öteki dil okuma hatası kodunun başlığını yazar (T-96 deseni)."""
    degerler: dict[str, object] = {"dosya": dosya, "hesap": hesap_kisalt(hata.hesap), "kod": hata.kod}
    if hata.satir is None:
        return Uyari.kalipli("hesap_okunamadi", degerler, kalip="hesap_okunamadi_satirsiz", neden=hata.neden)
    return Uyari.kalipli("hesap_okunamadi", degerler | {"satir": hata.satir}, neden=hata.neden)


def baska_sirketin_satirlari_uyarisi(dosya: str, sirket: str, sayi: int) -> Uyari:
    """Raporda öteki şirketin hesaplarına ait satırlar (T-36; calistirma.py): karşılaştırmaya girmez, şirket başına bir uyarı."""
    return Uyari.kalipli("baska_sirketin_hesabi", {"dosya": dosya, "sirket": sirket, "sayi": sayi}, kalip="baska_sirketin_satirlari")


@dataclass(frozen=True)
class GunKapsami:
    tarih: date
    rapor_dosyasi: str
    hesaplar: tuple[HesapKapsami, ...]
    uyarilar: tuple[Uyari, ...]


def _gunun_raporu(tarih: date, raporlar: list[tuple[str, RaporOkumasi]]) -> tuple[str, RaporOkumasi, list[Uyari]]:
    gunun = [(ad, okuma) for ad, okuma in raporlar if any(s.tarih == tarih for s in okuma.satirlar)]
    uyarilar = [Uyari("rapor_baska_gun", ad) for ad, okuma in raporlar if (ad, okuma) not in gunun]
    if not gunun:
        raise KapsamHatasi("rapor_yok", f"{tarih:%d.%m.%Y} için T-Base raporu yok; gün başlatılamaz")
    if len(gunun) > 1:
        raise KapsamHatasi("birden_cok_rapor", "bu gün için birden çok T-Base raporu var: " + ", ".join(ad for ad, _ in gunun))
    return gunun[0][0], gunun[0][1], uyarilar


def kapsam_kur(
    tarih: date,
    hesaplar: list[BeklenenHesap],
    raporlar: list[tuple[str, RaporOkumasi]],
    ekstreler: list[GunBelgesi],
    okunamayanlar: list[OkunamayanDosya],
    kismi: Sequence[tuple[str, KismiHata]] = (),
) -> GunKapsami:
    """Günün kapsamı. `raporlar`: (dosya adı, okuma); `okunamayanlar`: (dosya adı, hata kodu, neden); `kismi`: (dosya adı, çok hesaplı
    belgede okunamayan hesap — T-122). Rapor yoksa KapsamHatasi."""
    rapor_adi, rapor, uyarilar = _gunun_raporu(tarih, raporlar)
    # Satırın okuma hatası kodu da taşınır (okuyucunun nedeni Türkçe; öteki dil kodun başlığını yazar — T-96)
    uyarilar += [Uyari.kalipli("rapor_satiri_okunamadi", {"dosya": rapor_adi, "satir": h.satir_no, "kod": h.kod}, neden=h.neden)
                 for h in rapor.hatalar]
    # Ayrıntı "dosya — neden"; neden okumanın açıklaması (hazirlik.dosyayi_oku: OkumaHatasi'nın kendi metni ya da "belge türü
    # tanınmadı (…)"). 🔴 T-57 düzeltmesi (30.09, ürün sahibi gerçek 3 Ağustos raporunda): ayrıntı yalnız dosya adıydı ('1.pdf'); dosyanın
    # neden okunamadığını (Garanti döviz belgesi hareketsiz dönemde bakiye yazmıyor) görmek için dosyayı açmak gerekiyordu.
    # Dosyanın adı ve hatanın kodu değer olarak taşınır: Türkçe dışındaki dil ayrıntıyı bunlardan kurar (T-96, Uyari.kalipli).
    uyarilar += [Uyari.kalipli("okunamayan_dosya", {"dosya": ad, "kod": kod}, neden=neden) for ad, kod, neden in okunamayanlar]
    uyarilar += [hesap_okunamadi_uyarisi(ad, hata) for ad, hata in kismi]  # T-122: dosya okundu, bir hesabı okunamadı
    liste = {h.iban for h in hesaplar}
    gunun_satirlari = [s for s in rapor.satirlar if s.tarih == tarih]
    disarida = sorted({s.iban for s in gunun_satirlari} | {b.ekstre.iban for b in ekstreler})
    uyarilar += [Uyari("listede_olmayan_hesap", iban) for iban in disarida if iban not in liste]
    kapsamlar = tuple(
        HesapKapsami(
            hesap=h, rapor_dosyasi=rapor_adi,
            rapor_satirlari=tuple(s for s in gunun_satirlari if s.iban == h.iban),
            o_gun=tuple(b for b in ekstreler if b.ekstre.iban == h.iban and b.ekstre.tarih == tarih),
            baska_gun=tuple(b for b in ekstreler if b.ekstre.iban == h.iban and b.ekstre.tarih != tarih),
        )
        for h in hesaplar
    )
    return GunKapsami(tarih, rapor_adi, kapsamlar, tuple(uyarilar))
