"""
Döviz listesi bayrağı (T-42c; T-197 döviz adımı) — DOVIZ_LISTESI ayarının (ayarlar.py) bir istek boyunca görünen değeri.

islem_ayari.py'nin (T-42a) deseni: uygulama her isteğin başında değeri ayardan istek bağlamına koyar (BayrakAktarimi, ana.py); günü
yeniden kuran her yol (çalıştırma, yenileme, önizleme) aynı değeri görür, unutulan bir yolda döviz listesi sessizce okunmadan kalmaz.
- Varsayılan KAPALI (AGENTS kural 8); işlem mutabakatı (ISLEM_MUTABAKATI) kapalıysa açık olsa da bir şey yapmaz (işlem kartı yok).
- Kapalıyken T-Base döviz listesi tanınır (tür "doviz_listesi"), okunmaz, uyarı üretmez; döviz bölümü bugünkü gibi yalnız beyandır.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_BAYRAK: ContextVar[bool] = ContextVar("doviz_listesi", default=False)


def acik_mi() -> bool:
    """Bu istekte (ya da bağlamda) döviz listesi okuması açık mı?"""
    return _BAYRAK.get()


@contextmanager
def ayarla(acik: bool) -> Iterator[None]:
    """Bağlam boyunca bayrağın değeri `acik`; çıkınca eski değer."""
    belirtec = _BAYRAK.set(acik)
    try:
        yield
    finally:
        _BAYRAK.reset(belirtec)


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
