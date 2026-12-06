"""
İade belgelerinin saklanması (T-219) — iade_belge ve iade_belge_kaldirma (göç 0035); ikisi de YALNIZ EKLENİR.

- Geçerli liste = şirketin çıkarılmamış belgeleri. Listeyi değiştiren her iş önce şirketin kilidini alır (kilitle): eşzamanlı iki
  yükleme aynı içeriği iki kez eklemesin, yeni SAP dökümü eskisiyle birlikte geçerli kalmasın.
- Aynı içerik (SHA-256) geçerli listede varsa yeni kayıt açılmaz (tekrar).
- SAP dökümü TEKTİR: yenisi yüklenince geçerli eski döküm "yeni_dokum" nedeniyle çıkarılır — iki dökümün satırları birlikte
  toplanırsa aynı kalem iki kez sayılır, tutar tutmaz.
- Çıkarma silmez: iade_belge_kaldirma'ya satır ekler (kim, ne zaman, neden). İçerik durur (kanıt).
Kaydetme (commit) ve denetim kaydı çağıranın işidir (api.py) — aynı veritabanı işleminde.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime

import psycopg

KILIT_SINIFI = 7419  # pg_advisory_xact_lock(sınıf, şirket) — iade listesinin kilidi
TURLER = ("sap_dokumu", "fatura")
_GECERLI = "NOT EXISTS (SELECT 1 FROM iade_belge_kaldirma k WHERE k.belge_id = b.id)"
_ALANLAR = "b.id, b.tur, b.ad, b.ozet, b.boyut, b.yuklendi, COALESCE(NULLIF(u.ad_soyad, ''), u.kullanici_adi)"


@dataclass(frozen=True)
class Belge:
    id: int
    tur: str  # sap_dokumu | fatura
    ad: str
    ozet: str
    boyut: int
    yuklendi: datetime
    yukleyen: str


def kilitle(bag: psycopg.Connection, sirket_id: int) -> None:
    """Şirketin iade listesini işlem bitene kadar kilitler (listeyi değiştiren her iş bununla başlar)."""
    bag.execute("SELECT pg_advisory_xact_lock(%s, %s)", (KILIT_SINIFI, sirket_id))


def gecerli(bag: psycopg.Connection, sirket_id: int) -> list[tuple[Belge, bytes]]:
    """Şirketin geçerli belgeleri, yükleniş sırasıyla, içerikleriyle."""
    satirlar = bag.execute(
        f"SELECT {_ALANLAR}, b.icerik FROM iade_belge b JOIN kullanici u ON u.id = b.yukleyen_id "
        f"WHERE b.sirket_id = %s AND {_GECERLI} ORDER BY b.id", (sirket_id,)).fetchall()
    return [(Belge(*satir[:7]), bytes(satir[7])) for satir in satirlar]


def _gecerli_idler(bag: psycopg.Connection, sirket_id: int, kosul: str = "", parametre: tuple = ()) -> list[int]:
    return [kimlik for (kimlik,) in bag.execute(
        f"SELECT b.id FROM iade_belge b WHERE b.sirket_id = %s AND {_GECERLI}{kosul} ORDER BY b.id", (sirket_id, *parametre)).fetchall()]


def _cikar(bag: psycopg.Connection, belge_idleri: list[int], neden: str, kullanici_id: int) -> None:
    for kimlik in belge_idleri:
        bag.execute("INSERT INTO iade_belge_kaldirma (belge_id, neden, kaldiran_id) VALUES (%s, %s, %s)", (kimlik, neden, kullanici_id))


def ekle(bag: psycopg.Connection, sirket_id: int, tur: str, ad: str, icerik: bytes, kullanici_id: int) -> tuple[int, bool, list[int]]:
    """Belgeyi geçerli listeye ekler: (belge numarası, yeni mi, yerine geçilen belgelerin numaraları). Çağıran önce kilitle() demiş
    olmalı. Aynı içerik geçerli listedeyse yeni kayıt açılmaz. Yeni SAP dökümü geçerli eski dökümü listeden çıkarır."""
    if tur not in TURLER:
        raise ValueError(f"bilinmeyen belge türü: {tur}")
    ozet = hashlib.sha256(icerik).hexdigest()
    ayni = _gecerli_idler(bag, sirket_id, " AND b.ozet = %s", (ozet,))
    if ayni:
        return ayni[0], False, []
    eskiler = _gecerli_idler(bag, sirket_id, " AND b.tur = 'sap_dokumu'") if tur == "sap_dokumu" else []
    _cikar(bag, eskiler, "yeni_dokum", kullanici_id)
    yeni = bag.execute(
        "INSERT INTO iade_belge (sirket_id, tur, ad, ozet, boyut, icerik, yukleyen_id) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (sirket_id, tur, ad, ozet, len(icerik), icerik, kullanici_id)).fetchone()
    return int(yeni[0]), True, eskiler  # type: ignore[index]


def kaldir(bag: psycopg.Connection, sirket_id: int, belge_id: int, kullanici_id: int) -> bool:
    """Belgeyi geçerli listeden çıkarır; belge bu şirketin geçerli listesinde değilse False (başka şirketin belgesine dokunulmaz)."""
    if not _gecerli_idler(bag, sirket_id, " AND b.id = %s", (belge_id,)):
        return False
    _cikar(bag, [belge_id], "kullanici", kullanici_id)
    return True


def temizle(bag: psycopg.Connection, sirket_id: int, kullanici_id: int) -> list[int]:
    """Şirketin geçerli bütün belgelerini listeden çıkarır; çıkarılanların numaraları."""
    hepsi = _gecerli_idler(bag, sirket_id)
    _cikar(bag, hepsi, "temizlik", kullanici_id)
    return hepsi
