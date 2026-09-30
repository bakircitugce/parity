"""
Uygulama fabrikası — FastAPI örneğini kurar: ayarlar, açılış işleri, tek hata biçimi, yönlendiriciler.

Çalıştırma (kutu içinde; önce kurulum adımı `python -m uygulama.kurulum` şemayı kurmuş olmalı):
    uvicorn uygulama.ana:uygulama_olustur --factory --host 0.0.0.0 --port 8180

Açılışta sırayla: şemanın eksiksiz ve değişmemiş olduğu denetlenir (goc.denetle — uygulama şemayı KENDİSİ KURMAZ,
sınırlı hesabıyla buna yetkisi de yoktur), bağlantı havuzu açılır, hiç kullanıcı yoksa ayarlardaki ilk yönetici
oluşturulur. Bunlardan biri olmazsa uygulama AÇILMAZ (fail-closed) ve hata şifreden ayıklanmış olarak yazılır.
Durum değiştiren istekler özel başlık ister (istek_korumasi.py). API belge sayfaları kapalıdır.
İşlem mutabakatı bayrağı (T-42a, ISLEM_MUTABAKATI) her isteğin başında ayardan istek bağlamına konur (islem_ayari.BayrakAktarimi).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI

from . import __version__, dosyalar, goc, gunluk_suzgeci, hesaplar, islem_ayari, kullanicilar, oturum, profil, saglik, sifre_api, veritabani, yonetim
from .mutabakat import api as mutabakat_api
from .mutabakat import is_akisi_api, liste_api, okuma_api, onay_api, secim_api, toplama_api
from .mutabakat import ay_api  # T-87 aylık mutabakat: GET /api/aylar/{ay}
from .mutabakat import islem_api  # T-42a işlem mutabakatı: kredi / döviz "bugün işlem yok" beyanı (bayrak kapalıyken 404)
from . import ayar_api, pano, pano_donem, sirketler, takvim_api
from .rapor import api as rapor_api
from .arayuz_sunumu import arayuzu_bagla
from .ayarlar import Ayarlar, ayarlari_oku
from .gizlilik import gizli_ayikla
from .hatalar import hata_isleyicileri_kur
from .istek_korumasi import IstekKorumasi

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class AcilisHatasi(RuntimeError):
    """Uygulama açılamadı (şema eksik/değişmiş, veritabanına ulaşılamıyor…). Metni şifreden ayıklanmıştır."""


def _sirlar(ayar: Ayarlar) -> list[str]:
    try:
        veritabani_sifresi = urlsplit(ayar.veritabani_url).password or ""
    except ValueError:
        veritabani_sifresi = ""
    return [veritabani_sifresi, ayar.ilk_yonetici_sifre]


def uygulama_olustur(
    ayarlar: Ayarlar | None = None,
    baglanti_dene: Callable[[str], bool] | None = None,
    veritabani_hazirla: bool = True,
    goc_dizini: Path | None = None,
) -> FastAPI:
    """Uygulamayı kurar.

    `ayarlar` verilmezse ortamdan okunur; `baglanti_dene` testlerde sahtesiyle değiştirilir;
    `veritabani_hazirla=False` açılış denetimini ve havuzu atlar (veritabanısız birim testleri için);
    `goc_dizini` testlerde geçici göç klasörü verir.
    """
    ayar = ayarlar or ayarlari_oku()
    gunluk_suzgeci.kur(_sirlar(ayar))

    def _acilis(uyg: FastAPI) -> None:
        uyg.state.sema_surumu = goc.denetle(ayar.veritabani_url, goc_dizini or goc.GOC_DIZINI)
        uyg.state.havuz = veritabani.havuz_ac(ayar.veritabani_url)
        if goc_dizini is None:  # geçici göç klasörlü testlerde kullanıcı tablosu olmayabilir
            with uyg.state.havuz.connection() as bag:
                kullanicilar.ilk_yonetici_olustur(bag, ayar)

    @asynccontextmanager
    async def yasam_dongusu(uyg: FastAPI) -> AsyncIterator[None]:
        if veritabani_hazirla:
            try:
                _acilis(uyg)
            except Exception as hata:
                if uyg.state.havuz is not None:
                    uyg.state.havuz.close()
                    uyg.state.havuz = None
                # 🔴 GPT incelemesi (R1): özgün hata zincire eklenmez; metin ayıklanır (açılış günlüğüne şifre düşmez)
                raise AcilisHatasi(f"uygulama açılamadı: {type(hata).__name__}: {gizli_ayikla(str(hata), ayar.veritabani_url)[:400]}") from None
        try:
            yield
        finally:
            if uyg.state.havuz is not None:
                uyg.state.havuz.close()
                uyg.state.havuz = None

    uygulama = FastAPI(title="Parity", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=yasam_dongusu)
    uygulama.state.ayarlar = ayar
    uygulama.state.baglanti_dene = baglanti_dene or veritabani.baglanti_dene
    uygulama.state.sema_surumu = None
    uygulama.state.havuz = None
    hata_isleyicileri_kur(uygulama)
    uygulama.add_middleware(IstekKorumasi)
    uygulama.add_middleware(islem_ayari.BayrakAktarimi, acik=ayar.islem_mutabakati)
    uygulama.include_router(saglik.yonlendirici)
    uygulama.include_router(oturum.yonlendirici)
    uygulama.include_router(yonetim.yonlendirici)
    uygulama.include_router(sifre_api.yonlendirici)
    uygulama.include_router(profil.yonlendirici)
    uygulama.include_router(dosyalar.yonlendirici)
    uygulama.include_router(hesaplar.yonlendirici)
    uygulama.include_router(sirketler.yonlendirici)
    uygulama.include_router(mutabakat_api.yonlendirici)
    uygulama.include_router(onay_api.yonlendirici)
    uygulama.include_router(secim_api.yonlendirici)
    uygulama.include_router(okuma_api.yonlendirici)
    uygulama.include_router(toplama_api.yonlendirici)
    uygulama.include_router(liste_api.yonlendirici)
    uygulama.include_router(ay_api.yonlendirici)
    uygulama.include_router(islem_api.yonlendirici)
    uygulama.include_router(pano.yonlendirici)
    uygulama.include_router(pano_donem.yonlendirici)
    uygulama.include_router(is_akisi_api.yonlendirici)
    uygulama.include_router(ayar_api.yonlendirici)
    uygulama.include_router(takvim_api.yonlendirici)
    uygulama.include_router(rapor_api.yonlendirici)
    if ayar.arayuz_klasoru:  # T-40 masaüstü paketi: kapı yok, ekranı sunucu sunar (yakalayıcı yol en sonda; kutuda boş)
        arayuzu_bagla(uygulama, ayar.arayuz_klasoru, ayar.marka_klasoru)
    return uygulama
