"""
En son ekstre bayrağı (T-196) — EN_SON_EKSTRE ayarının (ayarlar.py) bir istek boyunca görünen değeri.

islem_ayari.py'nin (T-42a) deseni: uygulama her isteğin başında değeri ayardan istek bağlamına koyar (BayrakAktarimi, ana.py). Neden
istek boyunca: günün sonucunu yeniden kuran yol çok (çalıştırma, dosya ekleme / çıkarma, belge seçimi, bağımlı gün yenilemesi, ayar
değişince yeniden hesaplama…); bayrak unutulan tek bir yolda "en son gönderilen" kuralı sessizce uygulanmaz ve aynı gün iki yoldan
iki ayrı belgeyle hesaplanırdı.
- Varsayılan KAPALI (AGENTS kural 8): istek dışından (betik, doğrudan çağrılan test) okunursa kapalıdır — bugünkü davranış.
- Kapalıyken çalıştırma ve okuma önizlemesi mutabakat/en_son_ekstre.py'yi hiç çağırmaz; gövdeler bugünküyle birebir aynı.
- Değer ContextVar'dadır: aynı süreçte bayrağı farklı iki uygulama (testler) birbirine karışmaz.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_BAYRAK: ContextVar[bool] = ContextVar("en_son_ekstre", default=False)


def acik_mi() -> bool:
    """Bu istekte (ya da bağlamda) en son ekstre kuralı açık mı?"""
    return _BAYRAK.get()


@contextmanager
def ayarla(acik: bool) -> Iterator[None]:
    """Bağlam boyunca bayrağın değeri `acik`; çıkınca eski değer (iç içe kullanılabilir)."""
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
