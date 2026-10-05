"""
Ekranın sunulması (T-40 masaüstü paketi) — tek kutuda ekranı kapı (nginx) sunar; masaüstü paketinde kapı yoktur, aynı işi
sunucunun kendisi yapar: derlenmiş ekran dosyaları (arayuz/dist) `ARAYUZ_KLASORU`'ndan, kurum markası `MARKA_KLASORU`'ndan
(verilmemişse ekranın kendi marka klasöründen).

- Yalnız `ARAYUZ_KLASORU` verilirse devreye girer; kutuda (boş) hiçbir şey değişmez.
- /api/ yolları etkilenmez: tanımsız bir GET /api isteği yine uygulamanın kendi 404 cevabını alır, ekran sayfası dönmez.
  (Tek fark: tanımsız bir /api adresine GET dışı istek 404 yerine 405 alır — ekran böyle istek atmaz.)
- Tek sayfalık uygulama: dosya olarak bulunmayan her yol index.html döner (tarayıcı /gun/2026-09-25'i doğrudan açabilsin);
  /marka/ altında bulunmayan dosya ise 404 (ekran marka.json bekler, HTML sayfası alırsa bozulur — kapıda da böyle).
- Güvenlik başlıkları kapıdakilerle aynı (kutu/kapi/nginx.conf.template): nosniff, DENY, no-referrer, izin politikası, CSP.
- Yol kaçışı yok: istenen dosya klasörün dışına çıkamaz (Path.resolve + is_relative_to).
- Marka (T-164): MARKA_KLASORU verilmiş ama içinde marka.json yoksa ekranın kendi marka klasörü (derlenmiş ekranın marka/'sı)
  kullanılır — ekran DA Excel raporları DA (karar tek yerde: etkin_marka_klasoru, uygulama_olustur ayara yazar); günlüğe yazılır.
  Eskiden her /marka/ isteği 404 olur, ekran sessizce varsayılan markaya düşerdi.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

GUVENLIK_BASLIKLARI = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self'; "
                                "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"),
}
# 🔴 Windows'ta içerik türü kayıt defterinden okunur ve bazı bilgisayarlarda .js "text/plain" kayıtlıdır; nosniff varken
# tarayıcı ekranın betiğini çalıştırmaz, ekran BOMBOŞ açılır. Türler bu yüzden tahmin edilmez, buradan verilir.
_TURLER = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
}
_KALICI = "public, max-age=31536000, immutable"  # derlenmiş dosyaların adı içeriğin özetini taşır (vite)
_TAZE = "no-cache"


class _GuvenlikBasliklari(BaseHTTPMiddleware):
    """Her cevaba kapıdaki güvenlik başlıkları (var olanı ezmez)."""

    async def dispatch(self, istek: Request, sonraki: RequestResponseEndpoint) -> Response:
        cevap = await sonraki(istek)
        for ad, deger in GUVENLIK_BASLIKLARI.items():
            cevap.headers.setdefault(ad, deger)
        return cevap


def _guvenli_dosya(kok: Path, yol: str) -> Path | None:
    """`kok` altındaki dosya; klasör dışına çıkan ya da olmayan yol None."""
    if not yol:
        return None
    aday = (kok / yol).resolve()
    return aday if aday.is_relative_to(kok) and aday.is_file() else None


def _dosya_cevabi(dosya: Path, onbellek: str) -> FileResponse:
    return FileResponse(dosya, media_type=_TURLER.get(dosya.suffix.casefold(), "application/octet-stream"),
                        headers={"Cache-Control": onbellek})


def etkin_marka_klasoru(arayuz_klasoru: str, marka_klasoru: str) -> str:
    """Ekranın ve raporların okuyacağı marka klasörü (T-164) — yalnız ekranı sunucunun sunduğu masaüstü paketinde değişir: MARKA_KLASORU
    verilmiş ama içinde marka.json yoksa derlenmiş ekranın marka/ klasörü. Karar tek yerde verilir ki ekran ile günün raporu, kanıt
    paketi, pano ve ay raporu aynı markayı göstersin (eskiden ekran düşüyor, Excel'ler aynı boş klasörü okuyup sessizce logosuz
    iniyordu). İkisinde de marka.json yoksa klasör olduğu gibi kalır ve günlük bunu söyler (her /marka/ isteği 404)."""
    if not (arayuz_klasoru and marka_klasoru) or (Path(marka_klasoru) / "marka.json").is_file():
        return marka_klasoru
    ekranin = Path(arayuz_klasoru).resolve() / "marka"
    if (ekranin / "marka.json").is_file():
        logging.getLogger("parity.arayuz").warning("MARKA_KLASORU içinde marka.json yok; ekran ve raporlar ekranın kendi markasını "
                                                   "kullanıyor")
        return str(ekranin)
    logging.getLogger("parity.arayuz").warning("marka yok: ne MARKA_KLASORU'nda ne ekranın marka klasöründe marka.json var; ekran "
                                               "ve raporlar varsayılan markayla")
    return marka_klasoru


def arayuzu_bagla(uygulama: FastAPI, arayuz_klasoru: str, marka_klasoru: str = "") -> None:
    """Ekran dosyalarını ve markayı sunan yolu ekler. Bütün API yönlendiricilerinden SONRA çağrılır (yakalayıcı yol en sonda)."""
    kok = Path(arayuz_klasoru).resolve()
    giris = kok / "index.html"
    if not giris.is_file():
        raise RuntimeError(f"ARAYUZ_KLASORU içinde index.html yok: {kok}")  # fail-closed: yanlış klasörle açılmaz
    marka = Path(marka_klasoru).resolve() if marka_klasoru else kok / "marka"  # uygulama_olustur etkin_marka_klasoru ile çözdü
    uygulama.add_middleware(_GuvenlikBasliklari)

    @uygulama.get("/{yol:path}", include_in_schema=False)
    def ekran(yol: str) -> Response:
        if yol == "api" or yol.startswith("api/"):
            raise HTTPException(status_code=404)  # uygulamanın kendi 404 biçimi (hatalar.py)
        if yol.startswith("marka/"):
            dosya = _guvenli_dosya(marka, yol.removeprefix("marka/"))
            if dosya is None:
                raise HTTPException(status_code=404)
            return _dosya_cevabi(dosya, _TAZE)  # kurum markası değişince hemen görünsün
        dosya = _guvenli_dosya(kok, yol)
        if dosya is not None:
            return _dosya_cevabi(dosya, _KALICI if yol.startswith("assets/") else _TAZE)
        return _dosya_cevabi(giris, _TAZE)
