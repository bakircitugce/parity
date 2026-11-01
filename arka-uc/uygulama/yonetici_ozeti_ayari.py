"""
Yönetici özeti taslağı bayrağı (T-194) — YONETICI_OZETI ayarının (ayarlar.py) bir istek boyunca görünen değeri.

eksik_ekstre_ayari.py'nin (T-134) deseni: uygulama her isteğin başında değeri ayardan istek bağlamına koyar (BayrakAktarimi, ana.py);
gün gövdesine açıkken "yoneticiOzeti": true girer (ekran Sonuç adımında taslak düğmesini çizer), kapalıyken alan HİÇ yok ve adres 404.
Varsayılan KAPALI (AGENTS kural 8). Parity e-posta GÖNDERMEZ: taslak (.eml, X-Unsent) indirilir, kişi Outlook'ta açıp kendisi gönderir.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_BAYRAK: ContextVar[bool] = ContextVar("yonetici_ozeti", default=False)
ALAN = "yoneticiOzeti"  # gün gövdesindeki alanın adı (ekran: arayuz/src/api/yoneticiOzeti.ts)


def acik_mi() -> bool:
    """Bu istekte (ya da bağlamda) yönetici özeti taslağı açık mı?"""
    return _BAYRAK.get()


@contextmanager
def ayarla(acik: bool) -> Iterator[None]:
    """Bağlam boyunca bayrağın değeri `acik`; çıkınca eski değer."""
    belirtec = _BAYRAK.set(acik)
    try:
        yield
    finally:
        _BAYRAK.reset(belirtec)


def gun_govdesine_ekle(govde: dict[str, object]) -> dict[str, object]:
    """GET /api/gunler/{tarih} gövdesi: açıkken "yoneticiOzeti": true; kapalıyken alan HİÇ yok."""
    if acik_mi():
        govde[ALAN] = True
    return govde


class BayrakAktarimi:
    """ASGI ara katmanı: her isteğin başında bayrağı uygulamanın ayarından koyar (istek bitince geri alır)."""

    def __init__(self, uygulama, acik: bool) -> None:  # type: ignore[no-untyped-def]
        self.uygulama = uygulama
        self.acik = acik

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        belirtec = _BAYRAK.set(self.acik)
        try:
            await self.uygulama(scope, receive, send)
        finally:
            _BAYRAK.reset(belirtec)
