"""
Talimat kontrolü bayrağı (T-197) — TALIMAT_KONTROLU ayarının (ayarlar.py) bir istek boyunca görünen değeri.

islem_ayari.py'nin (T-42a) deseni: uygulama her isteğin başında değeri ayardan istek bağlamına koyar (BayrakAktarimi, ana.py); günü
yeniden kuran her yol (çalıştırma, yenileme, bağımlı gün) aynı değeri görür, unutulan bir yolda talimat sessizce kontrol dışı kalmaz.
- Varsayılan KAPALI (AGENTS kural 8); işlem mutabakatı (ISLEM_MUTABAKATI) kapalıysa açık olsa da bir şey yapmaz (vadeli satırı yok).
- Kapalıyken çalıştırma talimat adımını çağırmaz, sonuç gövdelerinde talimat alanı yok: bugünküyle birebir.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_BAYRAK: ContextVar[bool] = ContextVar("talimat_kontrolu", default=False)


def acik_mi() -> bool:
    """Bu istekte (ya da bağlamda) talimat kontrolü açık mı?"""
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
