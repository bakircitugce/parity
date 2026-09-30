"""
Düz metin çözme — dosya içeriğini metne çevirir; tür tespiti (dosya_turu.py) ve okuyucular (tablo.py, mt940.py) aynı kuralı kullanır.

Ayrı dosyada durur ki okuyucular tür tespitine, tür tespiti okuyuculara bağlanabilsin (döngüsel içe aktarma olmasın).
"""

from __future__ import annotations


def metin_coz(icerik: bytes) -> str | None:
    """Düz metinse çözülmüş hâli: önce UTF-8 (BOM'lu ya da değil), olmazsa Windows-1254 (Türkçe Excel'in CSV'si).
    İkili dosya (içinde NUL baytı olan) ya da çözülemeyen içerik → None."""
    if b"\x00" in icerik[:8192]:
        return None
    for kodlama in ("utf-8-sig", "cp1254"):
        try:
            return icerik.decode(kodlama)
        except UnicodeDecodeError:
            continue
    return None
