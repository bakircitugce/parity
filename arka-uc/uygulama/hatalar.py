"""
Tek hata biçimi — her hata cevabı {"kod": "...", "mesaj": "..."} döner.

Arayüz `kod`a göre sözlükten mesaj seçer (arayuz/src/api/istemci.ts). FastAPI'nin varsayılan {"detail": ...}
biçimi kullanılmaz. Beklenmeyen hatada ayrıntı dışarı sızmaz: cevap yalnız "ic_hata" der, ayrıntı günlüğe yazılır.
Ek alan (T-87): UygulamaHatasi(..., **ek) gövdeye eklenir, yalnız veren hatada (doğrulama hatasının `alanlar`ı gibi);
ör. ay_sonu_acik_hesap → acikHesap, aySonuGunu. Ek alanı olmayan hatanın gövdesi yine yalnız {kod, mesaj}.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

gunluk = logging.getLogger("parity.hata")

DURUM_KODLARI = {
    400: "gecersiz_istek",
    401: "oturum_yok",
    403: "yetki_yok",
    404: "bulunamadi",
    405: "yontem_yok",
    409: "cakisma",
    413: "cok_buyuk",
    422: "gecersiz_istek",
    429: "cok_fazla_istek",
}


class UygulamaHatasi(Exception):
    """Bilinen, kodlu hata. Yönlendiriciler bunu fırlatır; kullanıcıya kod + kısa mesaj gider."""

    def __init__(self, durum: int, kod: str, mesaj: str = "", **ek: object) -> None:
        super().__init__(f"{durum} {kod}: {mesaj}")
        self.durum = durum
        self.kod = kod
        self.mesaj = mesaj
        self.ek = ek  # gövdenin ek alanları (T-87); durum/kod/mesaj adı verilemez (aynı adlı parametre: TypeError)


def hata_cevabi(durum: int, kod: str, mesaj: str = "", **ek: object) -> JSONResponse:
    """Tek biçimli hata cevabı: {kod, mesaj, ...ek alanlar}."""
    return JSONResponse(status_code=durum, content={"kod": kod, "mesaj": mesaj, **ek})


def hata_isleyicileri_kur(uygulama: FastAPI) -> None:
    """Bütün hata türlerini tek biçime bağlar: bilinen, HTTP, alan doğrulama ve beklenmeyen hata."""

    @uygulama.exception_handler(UygulamaHatasi)
    async def _bilinen(_: Request, hata: UygulamaHatasi) -> JSONResponse:
        return hata_cevabi(hata.durum, hata.kod, hata.mesaj, **hata.ek)

    @uygulama.exception_handler(StarletteHTTPException)
    async def _http(_: Request, hata: StarletteHTTPException) -> JSONResponse:
        return hata_cevabi(hata.status_code, DURUM_KODLARI.get(hata.status_code, "hata"), str(hata.detail or ""))

    @uygulama.exception_handler(RequestValidationError)
    async def _dogrulama(_: Request, hata: RequestValidationError) -> JSONResponse:
        alanlar = [".".join(str(p) for p in h.get("loc", ())) for h in hata.errors()]
        return hata_cevabi(422, "gecersiz_istek", "İstek alanları geçersiz", alanlar=alanlar)

    @uygulama.exception_handler(Exception)
    async def _beklenmeyen(istek: Request, hata: Exception) -> JSONResponse:
        gunluk.exception("beklenmeyen hata: %s %s", istek.method, istek.url.path)
        return hata_cevabi(500, "ic_hata", "Beklenmeyen bir hata oluştu")
