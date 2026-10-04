"""
Rakamın yeri — veritabanı tarafı (T-132): ekranın tıkladığı rakamın belgesi, ekstresi ve değeri; sonuç gövdesine eklenecek bilgiler.

- Rakam her zaman bir ÇALIŞTIRMANIN sonucundan aranır (ekranda görülen; ekran numarasını gönderir). Çalıştırma o günün (şirket + tarih)
  değilse ya da rakamın o çalıştırmada kaynağı yoksa 404 rakam_kaynagi_yok: başka şirketin günü zaten okunamaz (gunu_coz → 403);
  burada da başka bir çalıştırmanın ya da günün belgesine adres değiştirerek ulaşılamaz.
- Kapanış: sonuç satırının banka kapanışı (mutabakat.banka_kapanis) ve karşılaştırmada kullanılan ekstre (mutabakat.ekstre_id). Bakiye
  belgeden değilse (T-118 hareketsiz gün kuralı: önceki gün / 0) belgede yeri yoktur. Açılış: o ekstrenin açılışı (belgede kaynağı
  varsa). Hareket: ekstre_hareket satırı — yalnız bu çalıştırmanın kullandığı bir ekstreninse.
- Yalnız okur; denetim kaydı yazmaz (ekranın sonuç ve okuma adresleri gibi; belge indirilmez, gösterilir).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import psycopg

from ..hatalar import UygulamaHatasi
from ..mutabakat.gun import Gun
from ..para import duz_yaz
from .okuma import Istenen


@dataclass(frozen=True)
class Hedef:
    """Aranan rakam ve belgesi."""

    istenen: Istenen
    dosya_adi: str
    icerik: bytes


def _yok() -> UygulamaHatasi:
    return UygulamaHatasi(404, "rakam_kaynagi_yok", "Bu rakamın bu karşılaştırmada belgede kaynağı yok")


def calismayi_dogrula(bag: psycopg.Connection, gun: Gun, calisma: int) -> None:
    """Çalıştırma bu günün mü (şirket + tarih)? Değilse 404."""
    if bag.execute("SELECT 1 FROM mutabakat_calismasi WHERE id = %s AND sirket_id = %s AND tarih = %s",
                   (calisma, gun.sirket_id, gun.tarih)).fetchone() is None:
        raise _yok()


def _kayitli(kaynak: object) -> tuple[int, int] | None:
    return (int(kaynak[0]), int(kaynak[1])) if isinstance(kaynak, list) and len(kaynak) >= 2 else None


def hesabin_rakami(bag: psycopg.Connection, calisma: int, iban: str, alan: str) -> Hedef:
    """Sonuç satırının banka kapanışı ya da ekstresinin açılışı."""
    satir = bag.execute(
        "SELECT m.banka_kapanis, e.acilis, e.bakiye_kaynagi, e.sira, e.iban, e.kaynak, d.ad, d.bicim, d.ozet, d.icerik "
        "FROM mutabakat m JOIN hesap h ON h.id = m.hesap_id JOIN ekstre e ON e.id = m.ekstre_id JOIN dosya d ON d.id = e.dosya_id "
        "WHERE m.calisma_id = %s AND h.iban = %s", (calisma, iban.strip().upper())).fetchone()
    if satir is None:
        raise _yok()
    kapanis, acilis, bakiye_kaynagi, sira, ekstre_iban, kaynak, ad, bicim, ozet, icerik = satir
    deger = kapanis if alan == "kapanis" else acilis
    if deger is None or bakiye_kaynagi != "belge" or not isinstance(kaynak, dict) or alan not in kaynak:
        raise _yok()
    return Hedef(Istenen(ozet, bicim, sira, ekstre_iban, alan, Decimal(deger), kayitli=_kayitli(kaynak[alan])), ad, bytes(icerik))


def hareketin_rakami(bag: psycopg.Connection, calisma: int, hareket: int) -> Hedef:
    """Bu çalıştırmanın kullandığı bir ekstrenin hareketinin tutarı."""
    satir = bag.execute(
        "SELECT h.tutar, h.sira, h.kaynak, e.sira, e.iban, d.ad, d.bicim, d.ozet, d.icerik FROM ekstre_hareket h "
        "JOIN ekstre e ON e.id = h.ekstre_id JOIN dosya d ON d.id = e.dosya_id "
        "WHERE h.id = %s AND EXISTS (SELECT 1 FROM mutabakat m WHERE m.calisma_id = %s AND m.ekstre_id = h.ekstre_id)",
        (hareket, calisma)).fetchone()
    if satir is None:
        raise _yok()
    tutar, sira, kaynak, ekstre_sira, ekstre_iban, ad, bicim, ozet, icerik = satir
    return Hedef(Istenen(ozet, bicim, ekstre_sira, ekstre_iban, "hareket", Decimal(tutar), hareket_sira=sira, kayitli=_kayitli(kaynak)),
                 ad, bytes(icerik))


@dataclass(frozen=True)
class SatirYeri:
    """Sonuç satırında tıklanabilir rakamlar: kapanış belgeden mi, açılış (düz metin) ve hareketlerin kimlikleri."""

    kapanis: bool
    acilis: str | None
    ekstre_id: int | None


def satir_yerleri(bag: psycopg.Connection, calisma: int) -> dict[str, SatirYeri]:
    """IBAN → sonuç satırının tıklanabilir rakamları (sonuç gövdesi için; govde.py)."""
    cikti: dict[str, SatirYeri] = {}
    for iban, kapanis, ekstre_id, acilis, bakiye_kaynagi, kaynak in bag.execute(
            "SELECT h.iban, m.banka_kapanis, e.id, e.acilis, e.bakiye_kaynagi, e.kaynak FROM mutabakat m JOIN hesap h ON h.id = m.hesap_id "
            "LEFT JOIN ekstre e ON e.id = m.ekstre_id WHERE m.calisma_id = %s", (calisma,)).fetchall():
        belgeden = ekstre_id is not None and bakiye_kaynagi == "belge" and isinstance(kaynak, dict)
        cikti[iban] = SatirYeri(belgeden and kapanis is not None and "kapanis" in kaynak,
                                duz_yaz(acilis) if belgeden and acilis is not None and "acilis" in kaynak else None, ekstre_id)
    return cikti


def hareket_kimlikleri(bag: psycopg.Connection, ekstre_id: int) -> dict[tuple[str | None, str, str, str], list[int]]:
    """Ekstrenin hareketleri, farkın izinin gösterdiği alanlarla (tarih, tutar, açıklama, referans) → kayıt numaraları (sıra düzeninde)."""
    cikti: dict[tuple[str | None, str, str, str], list[int]] = {}
    for kimlik, tarih, tutar, aciklama, referans in bag.execute(
            "SELECT id, islem_tarihi, tutar, aciklama, referans FROM ekstre_hareket WHERE ekstre_id = %s ORDER BY sira", (ekstre_id,)).fetchall():
        cikti.setdefault((tarih.isoformat() if tarih else None, duz_yaz(tutar), aciklama, referans), []).append(kimlik)
    return cikti
