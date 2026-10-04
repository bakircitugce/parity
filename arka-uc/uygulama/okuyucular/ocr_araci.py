"""
Görüntüden okuma aracının hata sayacı (T-58) — Tesseract ya da sayfa çizimi her hata verdiğinde bir artar.

Neden: okuma önbelleği (uygulama/okuma_onbellegi/) belgenin okunuşunu kalıcı saklar. Araç geçici bir hata verirse (zaman aşımı,
çalışmayan süreç, bellek) okuyucular bunu çoğu zaman YUTAR ve okumaya devam eder: hücre yeniden okuması düşer ve hesap "okunamadı"
olur (T-122), yön tespiti çalışmaz ve ters taranmış sayfa düz okunur (T-117), tespit belgeyi "bilinmiyor" sayar. Böyle bir sonuç o
anın sonucudur; saklanırsa araç düzeldikten sonra da yanlış kalırdı. Önbellek okumadan önce ve sonra sayaca bakar: arada hata olduysa
sonucu SAKLAMAZ (yalnız o istekte kullanır); süreç içi sayfa önbelleği de (ocr_sayfa.py) o sayfayı tutmaz.
`izlenir`, aracı çağıran işlevleri (ocr._tesseract, ocr.sayfa_goruntuleri) sarar: hata sonradan yutulsa bile sayılmış olur.
Sayaç bütün sürecindir (istek başına değil): başka bir isteğin hatası da saklamayı atlatır — bu yalnız yavaşlatır, yanlış sonuç saklatmaz.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

from .tablo import OkumaHatasi

_P = ParamSpec("_P")
_R = TypeVar("_R")
_kilit = threading.Lock()
_sayi = 0


def sayac() -> int:
    """Süreç açıldığından beri aracın kaç kez hata verdiği (yalnız artar)."""
    return _sayi


def _artir() -> None:
    global _sayi
    with _kilit:
        _sayi += 1


def izlenir(islev: Callable[_P, _R]) -> Callable[_P, _R]:
    """Aracı çağıran işlev OkumaHatasi verirse sayaç artar; hata olduğu gibi yukarı gider (davranış değişmez)."""

    @wraps(islev)
    def sarili(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        try:
            return islev(*args, **kwargs)
        except OkumaHatasi:
            _artir()
            raise

    return sarili
