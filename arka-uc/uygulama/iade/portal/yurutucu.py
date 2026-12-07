"""
Formun çerçevesinde komut çalıştırma (T-220) — doldurucunun kullandığı yürütücü (doldurucu.Yurutucu): yardımcı betiğin komutlarını
portaldaki fatura formunun açık olduğu çerçeveye gönderir.

Neden ayrı: çerçeve iş sürerken yeniden yüklenebilir (portal bir seçimden — ör. tasarım kodu — sonra formu yenileyebilir). O zaman
çerçevenin "çalışma ortamı" numarası değişir; eski numaraya giden komut "ortam yok" hatası alır. Burada her komut çerçevenin O ANKİ
ortamına gider; ortam değiştiyse önce formun yeniden hazır olması beklenir; komut tam o sırada kesildiyse BİR kez yeniden denenir.
Komutlar durum tutmaz (alan her seferinde yeniden bulunur), bu yüzden yeniden denemek güvenlidir.
"""

from __future__ import annotations

import re
import time
from typing import Any

from . import tarif
from .cdp import CdpHatasi
from .sayfa import Cerceve, Sayfa

_ORTAM_GITTI = re.compile(r"context", re.IGNORECASE)  # "Execution context was destroyed" · "Cannot find context with specified id"


class FormYurutucu:
    """Yardımcı komutlarını formun çerçevesinde çalıştırır (doldurucu.Yurutucu). Çerçeve iş sürerken yeniden yüklenebilir (portal bir
    seçimden sonra formu yenileyebilir): her komut çerçevenin O ANKİ ortamına gider; ortam değiştiyse önce formun yeniden hazır olması
    beklenir; komut tam o sırada kesildiyse bir kez yeniden denenir (komutlar durum tutmaz: alan her seferinde yeniden bulunur)."""

    def __init__(self, sayfa: Sayfa, cerceve: Cerceve, hazir_bekleme: float = 30.0) -> None:
        self.sayfa, self.cerceve, self._hazir_bekleme = sayfa, cerceve, hazir_bekleme
        self._ortam = cerceve.ortam

    def _guncel_ortam(self) -> int:
        bitis = time.monotonic() + self._hazir_bekleme
        while True:
            ortam = self.sayfa.ortam_bul(self.cerceve.kimlik)
            if ortam is not None and (ortam == self._ortam or self.sayfa.calistir(ortam, "yokla", {"kimlik": tarif.FORM_KIMLIGI}, 8.0).get("form")):
                self._ortam = ortam
                return ortam
            if time.monotonic() > bitis:
                raise CdpHatasi("baglanti", "Fatura formunun çerçevesi kapandı ya da yeniden yüklenip hazır olmadı")
            time.sleep(0.3)

    def komut(self, ad: str, arg: dict[str, Any] | None = None, sure: float = 30.0) -> dict[str, Any]:
        try:
            return self.sayfa.calistir(self._guncel_ortam(), ad, arg, sure)
        except CdpHatasi as hata:
            if hata.kod != "komut_hatasi" or not _ORTAM_GITTI.search(hata.mesaj):
                raise
        return self.sayfa.calistir(self._guncel_ortam(), ad, arg, sure)
