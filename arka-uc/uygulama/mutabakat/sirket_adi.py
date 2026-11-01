"""
Şirketin Parity'deki adı (T-197 unvan kontrolü, T-201 klasörden alma) — talimat metninde geçmesi beklenen yazı (Tuğçe 01.11 §4/§6:
"PHILIP MORRIS PAZARLAMA VE SATIŞ A.Ş."; kurulumda şirketin adı buna göre girilir). Çalıştırma (calistirma.py) ve klasörden toplama
(talimat_toplama.py) aynı adı buradan alır: iki yerde iki ayrı sorgu olmasın.
Boş ad sessizce "kontrol yok" demektir (okuma.unvan_gecer_mi boş unvanda True): günlüğe uyarı yazılır (AGENTS §10).
"""

from __future__ import annotations

import logging

import psycopg

from .gun import Gun

_logger = logging.getLogger("parity.calistirma")


def sirket_adi(bag: psycopg.Connection, gun: Gun) -> str:
    satir = bag.execute("SELECT ad FROM sirket WHERE id = %s", (gun.sirket_id,)).fetchone()
    ad = str(satir[0]).strip() if satir and satir[0] else ""
    if not ad:  # kontrol sessizce kapanmasın (AGENTS §10)
        _logger.warning("%s: şirketin adı boş; talimatlarda unvan kontrolü yapılamadı", gun.sirket_kodu)
    return ad
