"""
Göç düzeni — veritabanı şemasını numaralı SQL dosyalarından sırayla, bir kez ve değiştirilemez biçimde kurar.

- Göçler `arka-uc/gocler/NNNN_kisa_ad.sql` dosyalarıdır; 0001'den başlar, boşluk ve çift numara açık hatadır.
- Uygulanan her göç `sema_gocleri` tablosuna numarası, adı ve içerik özeti (SHA-256) ile yazılır.
- 🔴 Uygulanmış göç dosyası değiştirilemez ve silinemez (Sofkar dersi: silinen göç kurulumu açılış döngüsüne soktu).
  Özet tutmazsa ya da dosya kaybolmuşsa uygulama AÇILMAZ (fail-closed); değişiklik yeni numaralı göçle yapılır.
- Özet satır sonundan ve BOM'dan bağımsızdır (Windows CRLF / Linux LF aynı özeti verir).
- Her göç kendi işlemi (transaction) içinde uygulanır: hata olursa o göçten hiçbir iz kalmaz, kayıt düşülmez.
- Aynı anda iki süreç göç uygulamasın diye veritabanı kilidi (advisory lock) alınır.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

from .gizlilik import gizli_ayikla

gunluk = logging.getLogger("parity.goc")

GOC_DIZINI = Path(__file__).resolve().parent.parent / "gocler"
KILIT = 7_310_2026  # bu uygulamanın göç kilidi (sabit, keyfi bir sayı)
_DOSYA_ADI = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

_TABLO = """
CREATE TABLE IF NOT EXISTS sema_gocleri (
    surum     integer     PRIMARY KEY,
    ad        text        NOT NULL,
    ozet      text        NOT NULL,
    uygulandi timestamptz NOT NULL DEFAULT now()
)
"""


class GocHatasi(RuntimeError):
    """Göç düzeni bozuk ya da bir göç uygulanamadı; uygulama açılmamalı."""


@dataclass(frozen=True)
class Goc:
    surum: int
    ad: str
    sql: str
    ozet: str

    @property
    def dosya(self) -> str:
        return f"{self.surum:04d}_{self.ad}.sql"


def goclari_oku(dizin: Path = GOC_DIZINI) -> list[Goc]:
    """Dizindeki göçleri okur ve numara düzenini denetler (0001'den başlar, boşluk yok)."""
    goclar: list[Goc] = []
    for yol in dizin.glob("*.sql"):
        eslesme = _DOSYA_ADI.match(yol.name)
        if not eslesme:
            raise GocHatasi(f"geçersiz göç dosyası adı: {yol.name} (beklenen biçim: 0001_kisa_ad.sql)")
        # Bayt olarak okunur ve açıkça eşitlenir: BOM (Windows editörleri) atılır, CRLF → LF. Böylece özet dosyanın
        # hangi makinede kaydedildiğinden bağımsızdır (read_text de satır sonunu eşitler ama bu davranış örtük kalırdı).
        sql = yol.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
        goclar.append(Goc(int(eslesme.group(1)), eslesme.group(2), sql, hashlib.sha256(sql.encode("utf-8")).hexdigest()))
    goclar.sort(key=lambda g: g.surum)
    for beklenen, goc in enumerate(goclar, start=1):
        if goc.surum != beklenen:
            raise GocHatasi(f"göç numaraları sıralı değil: {beklenen:04d} bekleniyordu, {goc.dosya} bulundu")
    return goclar


def _baglan(url: str) -> psycopg.Connection:
    """Bağlanır; hata olursa şifresi ayıklanmış GocHatasi. 🔴 GPT incelemesi (R1): özgün hata adresi olduğu gibi
    taşıyabildiği için zincire eklenmez (`from None`); açılış günlüğüne şifre düşmez."""
    try:
        return psycopg.connect(url, autocommit=True, connect_timeout=10)
    except psycopg.Error as hata:
        raise GocHatasi(f"veritabanına bağlanılamadı: {type(hata).__name__}: {gizli_ayikla(str(hata).strip(), url)[:300]}") from None


def uygula(url: str, dizin: Path = GOC_DIZINI) -> int:
    """Bekleyen göçleri uygular ve son şema sürümünü döner (yalnız kurulum adımı çağırır; şema sahibi yetkisi ister).
    Düzen bozuksa GocHatasi."""
    goclar = goclari_oku(dizin)
    with _baglan(url) as baglanti:
        baglanti.execute("SELECT pg_advisory_lock(%s)", (KILIT,))
        try:
            baglanti.execute(_TABLO)
            uygulanmis = {surum: ozet for surum, ozet in baglanti.execute("SELECT surum, ozet FROM sema_gocleri").fetchall()}
            _uygulanmislari_denetle(uygulanmis, goclar)
            for goc in goclar:
                if goc.surum not in uygulanmis:
                    _tek_goc_uygula(baglanti, goc)
        finally:
            baglanti.execute("SELECT pg_advisory_unlock(%s)", (KILIT,))
    return goclar[-1].surum if goclar else 0


def denetle(url: str, dizin: Path = GOC_DIZINI) -> int:
    """Salt okuma: bütün göçler uygulanmış ve dosyalarla aynı mı? Uygulama açılırken bunu çağırır (şemayı değiştirmez).
    Eksik ya da değişmiş göç varsa GocHatasi — uygulama açılmaz, önce kurulum adımı çalışmalı."""
    goclar = goclari_oku(dizin)
    with _baglan(url) as baglanti:
        if baglanti.execute("SELECT to_regclass('sema_gocleri') IS NULL").fetchone()[0]:
            raise GocHatasi("şema kurulmamış: önce kurulum adımı (python -m uygulama.kurulum) çalışmalı")
        uygulanmis = {surum: ozet for surum, ozet in baglanti.execute("SELECT surum, ozet FROM sema_gocleri").fetchall()}
    _uygulanmislari_denetle(uygulanmis, goclar)
    bekleyen = [g.dosya for g in goclar if g.surum not in uygulanmis]
    if bekleyen:
        raise GocHatasi(f"uygulanmamış göç var: {', '.join(bekleyen)} — önce kurulum adımı çalışmalı")
    return goclar[-1].surum if goclar else 0


def _uygulanmislari_denetle(uygulanmis: dict[int, str], goclar: list[Goc]) -> None:
    dosyadakiler = {g.surum: g for g in goclar}
    kayip = sorted(set(uygulanmis) - set(dosyadakiler))
    if kayip:
        raise GocHatasi(f"veritabanında uygulanmış ama dosyası olmayan göç: {', '.join(f'{s:04d}' for s in kayip)} — uygulanmış göç silinmez")
    for surum, ozet in uygulanmis.items():
        if dosyadakiler[surum].ozet != ozet:
            raise GocHatasi(f"{dosyadakiler[surum].dosya} uygulandıktan sonra değiştirilmiş (özet tutmuyor) — "
                            "uygulanmış göç düzenlenmez; değişiklik için yeni numaralı göç yazın")


def _tek_goc_uygula(baglanti: psycopg.Connection, goc: Goc) -> None:
    try:
        with baglanti.transaction():
            baglanti.execute(goc.sql)
            baglanti.execute("INSERT INTO sema_gocleri (surum, ad, ozet) VALUES (%s, %s, %s)", (goc.surum, goc.ad, goc.ozet))
    except psycopg.Error as hata:
        # Özgün hata zincire eklenmez (R1): metni ayıklanmış olarak taşınır, günlüğe ham hâli düşmez
        raise GocHatasi(f"{goc.dosya} uygulanamadı: {type(hata).__name__}: {gizli_ayikla(str(hata).strip())[:300]}") from None
    gunluk.info("göç uygulandı: %s", goc.dosya)
