"""
Tekrar eden fark (T-133; ürün sahibi 03.10.2026 gece: "süper") — bir hesabın farkı günlerdir sürüyorsa Parity bunu tanır: "bu fark N
karşılaştırma günüdür var ve büyüyor / aynı kalıyor / küçülüyor / değişiyor".
🔴 Gerçek örnek: İş Bankası HGS hesabında banka kapanışı T-Base / SAP'tan düşük ve fark her gün büyüyor (Tuğçe'nin Excel'inde bu hesaba
KONTROL = HGS yazılı); kişi bunu her gün yeniden fark ediyordu.

Saf modüldür: veritabanına dokunmaz, aynı girdiyle hep aynı sonucu verir (sorgu ve gövde: tekrar_fark_govde.py; cümleler:
aciklama_tekrar_fark.py). Kurallar:
- Zincir (`zincir`): bugünden geriye aralıksız karşılaştırma günleri — pano yaşının ve ay sonu kartının zinciri, yeniden yazılmadı
  (takvim.ardisik_is_gunleri, T-105): hafta sonu ve resmî tatil boşluk sayılmaz; hafta sonuna düşen ay sonu günü karşılaştırılmışsa
  halkadır, karşılaştırılmamışsa hafta sonu gibi boşluktur; karşılaştırması olmayan bir iş günü zinciri bitirir. Güncel listeye göre
  mutabakat günü olmayan günün (sonradan tatil ilan edilen) çalıştırması önce süzülür (ay_karti.acik_yaslari gibi; yoksa zinciri
  koparırdı); bugün süzülmez, sayımın başıdır.
- Sayım (N, bugün dahil): zincirde üst üste FARK günleri. Sayımın durduğu yer söylenir (`durma`):
    ok                  önceki karşılaştırma gününde hesap OK → başlangıç belli: "N gündür"
    karsilastirilmamis  önceki iş günü karşılaştırılmamış (zincir bitti) → "öncesi bilinmiyor"
    hesap               önceki gün karşılaştırılmış ama bu hesap için sonuç FARK da OK da değil (ekstre yok, okunamadı, raporda yok …)
                        ya da hesabın o gün satırı yok → farkın o gün olup olmadığı bilinemez: "öncesi bilinmiyor"
    sinir               BAKIS_SINIRI günün hepsi FARK ve bir öncesi de FARK → "60+ gün" (sınır aşıldı; daha geriye bakılmaz)
- Her günün farkı EKRANIN GÖSTERDİĞİ farktır — çağıran verir (gun_ozeti.gosterilen_fark = arayuz gun/sonuclar.ts gosterilenFark: ayrılan
  T-Base ise T-Base − SAP, değilse banka − SAP). Farkı yazılmamış FARK günü (eski kayıt) sayıma girmez: "hesap" gibi durur.
- Yön (`yon_bul`; N ≥ 2 — tek günde yön yok, None): günler arasında işaret değişirse "degisiyor"; bütün günler mutlak değerce tolerans
  içinde aynıysa "ayni"; her gün bir öncekinden mutlak değerce toleranstan fazla büyükse "buyuyor", toleranstan fazla küçükse
  "kuculuyor"; karışıksa "degisiyor". "Her gün" kelimesi kelimesine: büyüyen dizide tek bir yatay gün diziyi "degisiyor" yapar.
  Tolerans çalıştırmanın toleransıdır (sorgular.calismanin_toleransi): sonuç hangi toleransla çıktıysa yön de onunla.
- Para yalnız Decimal (AGENTS kural 5); float yok.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .. import takvim

BAKIS_SINIRI = 60  # en çok bu kadar karşılaştırma günü sayılır; hepsi FARK ve bir öncesi de FARK ise "60+" (sinir_asildi)
YONLER = ("buyuyor", "ayni", "kuculuyor", "degisiyor")
DURMALAR = ("ok", "karsilastirilmamis", "hesap", "sinir")


@dataclass(frozen=True)
class GunFarki:
    """Zincirdeki bir günde bu hesabın sonucu: sonuç kodu ve ekranın gösterdiği fark (FARK değilse ya da yazılmamışsa None)."""

    sonuc: str
    fark: Decimal | None


@dataclass(frozen=True)
class TekrarEdenFark:
    """`gun`: üst üste FARK günü (bugün dahil; sınır aşıldıysa BAKIS_SINIRI) · `yon`: YONLER'den biri, tek günde None · `ilk_*`: sayılan en
    eski gün ve farkı · `bugun_*`: bugünün farkı · `durma`: DURMALAR'dan biri · `onceki_tarih`: sayımı durduran gün (OK günü,
    karşılaştırılmamış iş günü ya da hesabın karşılaştırılamadığı gün); sınırda None."""

    gun: int
    yon: str | None
    ilk_tarih: date
    ilk_fark: Decimal
    bugun_tarih: date
    bugun_fark: Decimal
    durma: str
    onceki_tarih: date | None

    @property
    def oncesi_bilinmiyor(self) -> bool:
        """Sayım karşılaştırılmamış bir gün ya da hesabın karşılaştırılamadığı bir gün yüzünden durdu: başlangıç bilinmiyor."""
        return self.durma in ("karsilastirilmamis", "hesap")

    @property
    def sinir_asildi(self) -> bool:
        return self.durma == "sinir"


def zincir(bugun: date, gunler: Iterable[date], tatiller: Iterable[date] = ()) -> list[date]:
    """Bugünden geriye aralıksız karşılaştırma günleri, yeniden eskiye (ilki bugün), en çok BAKIS_SINIRI + 1 gün (sonuncusu yalnız sınırın
    aşılıp aşılmadığını söyler). `gunler`: şirketin geçerli çalıştırması olan günler (sırası önemsiz; bugün ve sonrası yok sayılır)."""
    kume = frozenset(tatiller)
    onceki = sorted({g for g in gunler if g < bugun and takvim.mutabakat_gunu_mu(g, kume)}, reverse=True)
    return takvim.ardisik_is_gunleri([bugun, *onceki], kume)[: BAKIS_SINIRI + 1]


def yon_bul(farklar: Sequence[Decimal], tolerans: Decimal) -> str | None:
    """Eskiden yeniye günlerin gösterilen farkları → yön (dosya başındaki kural); tek günde None."""
    if len(farklar) < 2:
        return None
    if any(f > 0 for f in farklar) and any(f < 0 for f in farklar):
        return "degisiyor"
    mutlak = [abs(f) for f in farklar]
    if max(mutlak) - min(mutlak) <= tolerans:
        return "ayni"
    adimlar = [yeni - eski for eski, yeni in zip(mutlak, mutlak[1:])]
    if all(a > tolerans for a in adimlar):
        return "buyuyor"
    if all(a < -tolerans for a in adimlar):
        return "kuculuyor"
    return "degisiyor"


def tekrar_eden_fark(gunler: Sequence[date], sonuclar: Mapping[date, GunFarki], tolerans: Decimal,
                     tatiller: Iterable[date] = ()) -> TekrarEdenFark | None:
    """Bir hesabın tekrar eden farkı. `gunler`: zincir() çıktısı (ilki bugün); `sonuclar`: gün → bu hesabın o günkü sonucu (zincirde olup
    burada olmayan gün: hesabın o gün satırı yok). Bugün FARK değilse ya da bugünün farkı yazılmamışsa None. `tatiller` yalnız
    karşılaştırılmamış günün tarihini bulmak için (zincirle aynı liste verilir)."""
    if not gunler:
        return None
    bugun = sonuclar.get(gunler[0])
    if bugun is None or bugun.sonuc != "fark" or bugun.fark is None:
        return None
    sayilan: list[tuple[date, Decimal]] = [(gunler[0], bugun.fark)]
    durma, onceki_tarih = "karsilastirilmamis", None
    for tarih in gunler[1:]:
        sonuc = sonuclar.get(tarih)
        if sonuc is not None and sonuc.sonuc == "fark" and sonuc.fark is not None:
            if len(sayilan) == BAKIS_SINIRI:
                durma = "sinir"
                break
            sayilan.append((tarih, sonuc.fark))
            continue
        durma, onceki_tarih = ("ok" if sonuc is not None and sonuc.sonuc == "ok" else "hesap"), tarih
        break
    if durma == "karsilastirilmamis":  # zincir bitti: en eski sayılan günden önceki iş günü karşılaştırılmamış (ya da hiç veri yok)
        onceki_tarih = takvim.onceki_is_gunu(sayilan[-1][0], tatiller)
    ilk_tarih, ilk_fark = sayilan[-1]
    return TekrarEdenFark(gun=len(sayilan), yon=yon_bul([f for _, f in reversed(sayilan)], tolerans), ilk_tarih=ilk_tarih,
                          ilk_fark=ilk_fark, bugun_tarih=gunler[0], bugun_fark=bugun.fark, durma=durma, onceki_tarih=onceki_tarih)
