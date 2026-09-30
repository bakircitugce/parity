"""
Denetim kaydı — kim, ne zaman, ne yaptı.

Her yazma işlemi, aynı veritabanı işlemi (transaction) içinde buraya da yazar: işlem geri alınırsa kayıt da
geri alınır, işlem kaydedilirse kayıt da kalır. Kayıtlar yalnız eklenir; güncelleme, silme ve boşaltma
veritabanında tetikleyiciyle engellenir (göç 0002). Şifre ve oturum belirteci buraya asla yazılmaz.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.types.json import Jsonb


def yaz(
    bag: psycopg.Connection,
    eylem: str,
    *,
    kullanici_id: int | None = None,
    kullanici_adi: str = "",
    nesne: str = "",
    ayrinti: dict[str, Any] | None = None,
    adres: str = "",
) -> None:
    """Denetim kaydına bir satır ekler (kaydetme işini çağıranın işlemi yapar)."""
    bag.execute(
        "INSERT INTO denetim_kaydi (kullanici_id, kullanici_adi, eylem, nesne, ayrinti, adres) VALUES (%s, %s, %s, %s, %s, %s)",
        (kullanici_id, kullanici_adi[:120], eylem, nesne[:200], Jsonb(ayrinti or {}), adres[:64]),
    )
