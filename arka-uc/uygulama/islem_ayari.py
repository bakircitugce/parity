"""
İşlem mutabakatı bayrağı (T-42a) — ISLEM_MUTABAKATI ayarının (ayarlar.py) bir istek boyunca görünen değeri.

Neden istek boyunca, parametreyle değil: günün sonucunu yeniden kuran yol çok (çalıştırma, dosya ekleme / çıkarma, belge seçimi,
bağımlı gün yenilemesi, ayar ya da hesap listesi değişince yeniden hesaplama, e-posta parçaları…). Bayrağı bu yolların hepsine tek
tek taşımak, unutulan TEK bir yolda vadeli sonucun sessizce hesaplanmaması demekti: o yenilemeden sonra ekranda vadeli kartı kaybolur,
kimse fark etmez. Uygulama her isteğin başında değeri ayarlardan buraya koyar (BayrakAktarimi, ana.py); karşılaştırma ve okuma
katmanındaki saf işlevler değeri PARAMETRE olarak alır, yalnız veritabanı ve adres katmanı buradan okur.
- Varsayılan KAPALI: istek dışından (betik, doğrudan çağrılan test) okunursa kapalıdır — bugünkü davranış (AGENTS kural 8).
- Doğrudan çağrılan testler ve betikler için `ayarla(True)` bağlamı; bağlam bitince eski değere döner (sızmaz).
- Değer ContextVar'dadır: Starlette eşzamanlı (def) uçları ve bağımlılıkları iş parçacığında koşarken bağlamı kopyalar; aynı
  süreçte bayrağı farklı iki uygulama (testler) birbirine karışmaz.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_BAYRAK: ContextVar[bool] = ContextVar("islem_mutabakati", default=False)


def acik_mi() -> bool:
    """Bu istekte (ya da bağlamda) işlem mutabakatı açık mı?"""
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
