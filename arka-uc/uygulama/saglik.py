"""
Sağlık adresi — GET /api/saglik. Kutu (compose) ve kurulum betiği bunu yoklar.

200 → uygulama ve veritabanı ayakta; cevapta şema sürümü (uygulanan son göç) ve uygulama sürümü var.
503 + kod "veritabani_yok" → veritabanına ulaşılamıyor.
Kurulum betiği yalnız 200 gördüğünde "hazır" der; veritabanı çökmüşken kutu sağlıklı görünmez.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from . import __version__
from .hatalar import UygulamaHatasi

yonlendirici = APIRouter()


@yonlendirici.get("/api/saglik")
def saglik(istek: Request) -> dict[str, object]:
    """Veritabanına ulaşılıyorsa şema ve uygulama sürümüyle "ok"; ulaşılamıyorsa 503 veritabani_yok."""
    durum = istek.app.state
    if not durum.baglanti_dene(durum.ayarlar.veritabani_url):
        raise UygulamaHatasi(503, "veritabani_yok", "Veritabanına ulaşılamıyor")
    return {"durum": "ok", "veritabani": "ok", "sema": durum.sema_surumu, "surum": __version__}
