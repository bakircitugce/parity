"""
Eksik ekstre taslağı bayrağı (T-134) — EKSIK_EKSTRE_TASLAGI ayarının (ayarlar.py) bir istek boyunca görünen değeri ve ekrana taşınması.

islem_ayari.py'nin (T-42a) deseni: uygulama her isteğin başında değeri ayardan istek bağlamına koyar (BayrakAktarimi, ana.py). Neden
istek boyunca: bayrağı ekrana taşıyan gün gövdesi (mutabakat/api.py _gun_govdesi) isteği görmez ve iki uçtan kurulur (gün, günü
sıfırlama); ikisi aynı gövdeyi döner, bayrak birinde unutulmasın.
- Varsayılan KAPALI (AGENTS kural 8): istek dışından (betik, doğrudan çağrılan test) okunursa kapalıdır.
- Kapalıyken taslak uçları yok gibidir (404 bulunamadi; mutabakat/eksik_ekstre_api.py) ve gün gövdesinde alan HİÇ yoktur — gövde
  bugünküyle birebir aynı; ekran yokluğu "kapalı" sayar, düğme çizmez.
- Açıkken gün gövdesinde "eksikEkstreTaslagi": true: ekran sabah toplamadaki ve Sonuç adımındaki taslak düğmelerini bununla çizer.
- Değer ContextVar'dadır: Starlette eşzamanlı (def) uçları ve bağımlılıkları iş parçacığında koşarken bağlamı kopyalar; aynı süreçte
  bayrağı farklı iki uygulama (testler) birbirine karışmaz.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_BAYRAK: ContextVar[bool] = ContextVar("eksik_ekstre_taslagi", default=False)
ALAN = "eksikEkstreTaslagi"  # gün gövdesindeki alanın adı (ekran: arayuz/src/api/gunTurleri.ts GunDurumu)


def acik_mi() -> bool:
    """Bu istekte (ya da bağlamda) eksik ekstre taslakları açık mı?"""
    return _BAYRAK.get()


@contextmanager
def ayarla(acik: bool) -> Iterator[None]:
    """Bağlam boyunca bayrağın değeri `acik`; çıkınca eski değer (iç içe kullanılabilir)."""
    belirtec = _BAYRAK.set(acik)
    try:
        yield
    finally:
        _BAYRAK.reset(belirtec)


def gun_govdesine_ekle(govde: dict[str, object]) -> dict[str, object]:
    """GET /api/gunler/{tarih} (ve günü sıfırlama) gövdesi: açıkken "eksikEkstreTaslagi": true; kapalıyken alan HİÇ yok."""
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
