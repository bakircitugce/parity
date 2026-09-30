"""
Veritabanı erişimi — bağlantı denemesi (sağlık adresi), bağlantı havuzu ve yönlendiricilerin kullandığı bağımlılık.

Havuz uygulama açılırken bir kez kurulur (ana.py), kapanırken kapatılır. Yönlendiriciler bağlantıyı
`Depends(baglanti)` ile alır; iş başarıyla biterse işlem kaydedilir, hata olursa geri alınır.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import psycopg
from fastapi import Request
from psycopg_pool import ConnectionPool

from .gizlilik import gizli_ayikla
from .hatalar import UygulamaHatasi

gunluk = logging.getLogger("parity.veritabani")


def baglanti_dene(url: str, zaman_asimi_sn: int = 3) -> bool:
    """Bağlanıp `SELECT 1` çalıştırır. Başarısızsa False döner ve nedenini günlüğe yazar (sessiz değil).

    Günlüğe yazılan hata metni önce şifrelerden ayıklanır (bozuk adreste sürücü adresi olduğu gibi yazıyor).
    """
    try:
        with psycopg.connect(url, connect_timeout=zaman_asimi_sn) as bag:
            bag.execute("SELECT 1")
        return True
    except psycopg.Error as hata:
        gunluk.warning("veritabanına bağlanılamadı: %s: %s", type(hata).__name__, gizli_ayikla(str(hata).strip(), url)[:300])
        return False


def havuz_ac(url: str, en_cok: int = 10, bekleme_sn: float = 15) -> ConnectionPool:
    """Bağlantı havuzunu açar ve ilk bağlantıyı bekler; veritabanına ulaşılamazsa açık hata (uygulama açılmaz)."""
    havuz = ConnectionPool(url, min_size=1, max_size=en_cok, open=False, name="parity")
    havuz.open(wait=True, timeout=bekleme_sn)
    return havuz


def baglanti(istek: Request) -> Iterator[psycopg.Connection]:
    """Yönlendirici bağımlılığı: havuzdan bir bağlantı verir; iş bitince geri koyar (hata varsa işlem geri alınır)."""
    havuz: ConnectionPool | None = istek.app.state.havuz
    if havuz is None:
        raise UygulamaHatasi(503, "veritabani_yok", "Veritabanı hazır değil")
    with havuz.connection() as bag:
        yield bag
