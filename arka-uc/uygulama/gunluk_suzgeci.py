"""
Günlük süzgeci — günlüğe (log) giden her kayıttan bilinen şifreleri ve adres içi kimlik bilgisini siler.

🔴 GPT incelemesi (27.09.2026, R1): açılış hatası, bağlantı adresini şifresiyle birlikte günlüğe taşıyabiliyordu.
Asıl düzeltme hata yollarındadır (goc.py, ana.py: ayıklanmış hata, zincirsiz). Bu süzgeç ikinci kattır:
bir yol gözden kaçarsa da mesaj, argümanlar ve hata izi (traceback) yazılmadan önce temizlenir.

🔴 T-42a (30.09.2026, masaüstü paketi): süzgeç her kaydın argümanlarını siliyordu (args = None, mesaj önceden kurulmuş). Uvicorn'un
erişim günlüğü biçimleyicisi argümanlardan (istemci, yöntem, yol, sürüm, durum) kurar: her istekte "--- Logging error ---" ve hata
yığını basılıyor, masaüstünde sunucu.log şişiyordu, erişim satırı hiç yazılmıyordu. Artık kayıt yerinde temizlenir:
- Kurulmuş mesajda sır yoksa kayda DOKUNULMAZ (mesaj ve argümanlar olduğu gibi; biçimleyici bozulmaz).
- Sır varsa mesaj ve metin argümanlar tek tek temizlenir, yapı (demet / sözlük, sayılar) korunur; temizlenmiş parçalar birleşince yine
  sır çıkıyorsa (sır mesajla argüman arasında bölünmüş, ya da metin olmayan bir argümanın yazısında) eski yol: kurulmuş temiz mesaj,
  argümansız — sır hiçbir yolda yazılmaz.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Mapping

from .gizlilik import GIZLI, gizli_ayikla


class GizliSuzgec(logging.Filter):
    """Kayıt biçimlenmeden önce mesaj, argümanlar ve hata izinden sırları siler."""

    def __init__(self, sirlar: list[str]) -> None:
        super().__init__()
        self.sirlar = sorted({s for s in sirlar if s and len(s) >= 4}, key=len, reverse=True)

    def _temizle(self, metin: str) -> str:
        temiz = gizli_ayikla(metin)
        for sir in self.sirlar:
            temiz = temiz.replace(sir, GIZLI)
        return temiz

    def _parca(self, deger: object) -> object:
        return self._temizle(deger) if isinstance(deger, str) else deger

    def _mesaj_ve_argumanlar(self, kayit: logging.LogRecord) -> tuple[object, object]:
        """Kaydın (mesaj, argümanlar) çiftinin temiz hâli (bkz. dosya başı)."""
        kurulmus = kayit.getMessage()
        temiz = self._temizle(kurulmus)
        if temiz == kurulmus:
            return kayit.msg, kayit.args
        argumanlar = kayit.args
        if isinstance(argumanlar, tuple):
            argumanlar = tuple(self._parca(a) for a in argumanlar)
        elif isinstance(argumanlar, Mapping):
            argumanlar = {ad: self._parca(a) for ad, a in argumanlar.items()}
        mesaj = self._parca(kayit.msg)
        try:
            birlesik = str(mesaj) % argumanlar if argumanlar else str(mesaj)
        except (TypeError, ValueError, KeyError):
            birlesik = None
        if birlesik is not None and self._temizle(birlesik) == birlesik:
            return mesaj, argumanlar
        return temiz, None

    def filter(self, kayit: logging.LogRecord) -> bool:
        kayit.msg, kayit.args = self._mesaj_ve_argumanlar(kayit)  # type: ignore[assignment]
        if kayit.exc_info:
            kayit.exc_text = self._temizle("".join(traceback.format_exception(*kayit.exc_info)))
            kayit.exc_info = None
        return True


def kur(sirlar: list[str], gunlukculer: tuple[str, ...] = ("", "uvicorn", "uvicorn.error", "uvicorn.access")) -> None:
    """Süzgeci verilen günlükçülerin ve işleyicilerinin hepsine ekler (aynı süzgeç iki kez eklenmez)."""
    suzgec = GizliSuzgec(sirlar)
    for ad in gunlukculer:
        gunlukcu = logging.getLogger(ad)
        for hedef in [gunlukcu, *gunlukcu.handlers]:
            for eski in [f for f in hedef.filters if isinstance(f, GizliSuzgec)]:
                hedef.removeFilter(eski)
            hedef.addFilter(suzgec)
