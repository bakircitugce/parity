"""
Günün hazırlığı — günün dosyalarını okur (T-Base raporu, ekstreler, T-Base vadeli listesi), ekstreleri doğrular; kapsam için girdileri üretir.

- Her dosyanın türü içerikten bulunur (dosya_turu.py); rapor okuyucusu ya da ekstre okuyucusu seçilir.
- T-Base vadeli listesi (tür "investment", T-42a) yalnız işlem mutabakatı açıkken okunur (`islem_listesi`; çağıran ayarı verir, bu
  dosya saf kalır). Kapalıyken bugünkü gibi: tanınır, okunmaz, uyarı üretmez (T-98). Açıkken okunamayan liste de öteki dosyalar
  gibi hata koduyla `okunamayanlar`a girer (sessizce düşmez).
- Tuğçe'nin çalışma kitabı (tür "calisma_dosyasi") GİRDİ DEĞİLDİR: okunmaz, uyarı da üretmez. Bugün doğrudan yüklenemez (422,
  dosyalar.py); ama T-98'den ÖNCE yüklenip bir güne bağlanmış kitap veritabanında durur ve artık bu türle tanınır — "belge türü
  tanınmadı" diye her çalıştırmada uyarı vermesi, girdi olmayan bir dosyayı insana "okunamadı" diye göstermek olurdu.
- Hiç okunamayan dosya (bozuk, tanınmayan) `okunamayanlar`a hata koduyla ve nedeniyle girer: kapsamda uyarı olur, sessizce düşmez.
  Okuyucu beklenmedik hatayla çökerse neden sade cümledir; istisnanın kendisi yalnız günlüğe yazılır.
- Doğrulamadaki "önceki ekstre", ÇALIŞTIRMA ANINDA ELDE OLAN ekstreler arasından seçilir (`gecmis`): aynı IBAN'ın bu
  ekstreden önceki en yeni günü. O günün iki farklı kapanışı varsa hangisi olduğu tahmin edilmez (süreklilik denenmez).
  Sınır: önceki ekstrenin kendi doğrulaması dikkate alınmaz (v1); tutarsız bir önceki belge, ertesi günü de düşürebilir.
  Önceki ekstrenin para birimi de taşınır: bugünkünden farklıysa süreklilik denenmez (GPT S4). Günden çıkarılan dosyanın
  ekstresi geçmişe girmez (GPT S5, saklama.gecmis).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from ..dogrulama import OncekiBelirsiz, dogrula
from ..dosya_turu import Tespit, tespit_et
from ..okuyucular import ekstre as ekstre_okuyucu
from ..okuyucular import tbase, tbase_yatirim
from ..okuyucular.ekstre import Ekstre
from ..okuyucular.tablo import OkumaHatasi
from ..okuyucular.tbase import RaporOkumasi
from ..okuyucular.tbase_yatirim import YatirimOkumasi
from .kapsam import GunBelgesi, OkunamayanDosya

_logger = logging.getLogger("parity.okuma")


class KapanisBilgisi(Protocol):
    """Geçmişteki bir ekstrenin süreklilik için gereken kısmı (okunmuş Ekstre ya da veritabanındaki kayıt)."""

    iban: str
    tarih: date
    kapanis: Decimal
    para_birimi: str


@dataclass(frozen=True)
class DosyaOkumasi:
    """Bir dosyanın okunması: türü, raporu, ekstreleri ya da vadeli listesi; hiç okunamadıysa nedeni (kod, açıklama)."""

    tespit: Tespit
    rapor: RaporOkumasi | None = None
    ekstreler: tuple[Ekstre, ...] = ()
    hata: tuple[str, str] | None = None  # kod: okuyucunun hata kodu (dosya, baslik, tutar…) ya da tur_taninmadi, okuyucu_hatasi
    islem: YatirimOkumasi | None = None  # T-Base vadeli listesi (yalnız işlem mutabakatı açıkken okunur, T-42a)


def dosyayi_oku(ad: str, icerik: bytes, gun: date | None = None, *, islem_listesi: bool = False) -> DosyaOkumasi:
    """Dosyayı türüne göre rapor, ekstre ya da vadeli listesi okuyucusuyla okur; okunamazsa nedeni döner (sessizce düşmez).
    `gun`: dosyanın yüklendiği gün — tarih kolonu olmayan T-Base dışa aktarımı ve vadeli listesinin günü için (T-30, T-42a).
    `islem_listesi`: işlem mutabakatı açık mı (ayar ISLEM_MUTABAKATI); kapalıyken vadeli listesi okunmaz (bkz. dosya başı)."""
    tespit = tespit_et(icerik, ad)
    try:
        if tespit.tur == "tbase_raporu":
            return DosyaOkumasi(tespit, rapor=tbase.oku(icerik, tespit.bicim, ad=ad, gun=gun))
        if tespit.tur == "ekstre":
            return DosyaOkumasi(tespit, ekstreler=tuple(ekstre_okuyucu.oku(icerik, tespit.bicim)))
        if tespit.tur == "investment":
            if not islem_listesi:  # bayrak kapalı: T-98'deki gibi tanınır, okunmaz, uyarı da üretmez
                return DosyaOkumasi(tespit)
            return DosyaOkumasi(tespit, islem=tbase_yatirim.oku(icerik, tespit.bicim, ad=ad, gun=gun))
        if tespit.tur == "calisma_dosyasi":  # girdi değil: okunmaz, uyarı üretmez (bkz. dosya başı)
            return DosyaOkumasi(tespit)
        return DosyaOkumasi(tespit, hata=("tur_taninmadi", f"belge türü tanınmadı ({tespit.bicim})"))
    except OkumaHatasi as hata:
        return DosyaOkumasi(tespit, hata=(hata.kod, str(hata)))
    except Exception:  # noqa: BLE001 — okuyucu beklenmedik hatayla çöktü (gerçek Akbank belgesi, T-52): belge insana düşer, sunucu 500 vermez
        _logger.exception("okuyucu çöktü: %s (%s)", ad, tespit.tur)  # teknik ayrıntı (istisna ve yığın izi) yalnız günlükte
        # 🔴 T-96 denetimi (30.09): uyarıya Python'un istisna metni giriyordu ("KeyError: …"); ekranda ve raporda insana sade cümle.
        return DosyaOkumasi(tespit, hata=("okuyucu_hatasi", "okuyucu bu belgeyi okuyamadı; belge insana düşer"))


def dosyalari_oku(dosyalar: Iterable[tuple[str, bytes]], gun: date | None = None) -> tuple[list[tuple[str, RaporOkumasi]], list[tuple[str, Ekstre]], list[OkunamayanDosya]]:
    """(raporlar, ekstreler, okunamayanlar) — her biri dosya adıyla; okunamayan hata koduyla ve nedeniyle."""
    raporlar: list[tuple[str, RaporOkumasi]] = []
    ekstreler: list[tuple[str, Ekstre]] = []
    okunamayanlar: list[OkunamayanDosya] = []
    for ad, icerik in dosyalar:
        okuma = dosyayi_oku(ad, icerik, gun)
        if okuma.rapor is not None:
            raporlar.append((ad, okuma.rapor))
        ekstreler += [(ad, e) for e in okuma.ekstreler]
        if okuma.hata is not None:
            okunamayanlar.append(OkunamayanDosya(ad, *okuma.hata))
    return raporlar, ekstreler, okunamayanlar


def onceki_kapanis(e: Ekstre, gecmis: Iterable[KapanisBilgisi]) -> tuple[date, Decimal, str] | OncekiBelirsiz | None:
    """Aynı IBAN'ın bu ekstreden önceki en yeni günü, o günün kapanışı ve para birimi. Önceki ekstre hiç yoksa None (ilk gün);
    o günün kapanışları farklıysa (mükerrer belge) OncekiBelirsiz — ilk günden ayrı tutulur, tahmin edilmez (T-65)."""
    onceler = [o for o in gecmis if o.iban == e.iban and o.tarih < e.tarih]
    if not onceler:
        return None
    en_yeni = max(o.tarih for o in onceler)
    kapanislar = {(o.kapanis, o.para_birimi) for o in onceler if o.tarih == en_yeni}
    if len(kapanislar) != 1:
        return OncekiBelirsiz(en_yeni)
    [(kapanis, para_birimi)] = kapanislar
    return en_yeni, kapanis, para_birimi


def dogrulanmis(ekstreler: list[tuple[str, Ekstre]], gecmis: Iterable[KapanisBilgisi], tatiller: Iterable[date] = ()) -> list[GunBelgesi]:
    """Günün ekstrelerini, çalıştırma anında elde olan geçmişe göre doğrular (`tatiller`: süreklilikte boşluk sayılmayan günler, T-38)."""
    gecmis = list(gecmis)
    return [GunBelgesi(ad, e, dogrula(e, onceki_kapanis(e, gecmis), tatiller)) for ad, e in ekstreler]
