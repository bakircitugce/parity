"""
İstek koruması (CSRF) — durum değiştiren her /api isteği arayüzün özel başlığını taşımak zorundadır.

Başka bir siteden gelen form ya da betik bu başlığı ekleyemez (tarayıcı ön kontrol ister, sunucu izin vermez).
SameSite=Strict oturum çereziyle birlikte siteler arası istek sahteciliğine karşı iki kat koruma.
Arayüz başlığı tek kapıdan (arayuz/src/api/istemci.ts) her isteğe ekler.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from .hatalar import hata_cevabi

BASLIK = "x-istek-kaynagi"
DEGER = "parity-arayuz"
_YAZAN = {"POST", "PUT", "PATCH", "DELETE"}


class IstekKorumasi(BaseHTTPMiddleware):
    """Başlığı olmayan yazma isteğini 403 istek_reddedildi ile geri çevirir."""

    async def dispatch(self, istek: Request, sonraki: RequestResponseEndpoint) -> Response:
        if istek.method in _YAZAN and istek.url.path.startswith("/api/") and istek.headers.get(BASLIK) != DEGER:
            return hata_cevabi(403, "istek_reddedildi", "İstek kaynağı doğrulanamadı")
        return await sonraki(istek)
