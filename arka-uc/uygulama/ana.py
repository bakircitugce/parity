"""
Uygulama fabrikası — FastAPI örneğini kurar: ayarlar, açılış işleri, tek hata biçimi, yönlendiriciler.

Çalıştırma (kutu içinde; önce kurulum adımı `python -m uygulama.kurulum` şemayı kurmuş olmalı):
    uvicorn uygulama.ana:uygulama_olustur --factory --host 0.0.0.0 --port 8180

Açılışta sırayla: şemanın eksiksiz ve değişmemiş olduğu denetlenir (goc.denetle — uygulama şemayı KENDİSİ KURMAZ,
sınırlı hesabıyla buna yetkisi de yoktur), bağlantı havuzu açılır, hiç kullanıcı yoksa ayarlardaki ilk yönetici
oluşturulur. Bunlardan biri olmazsa uygulama AÇILMAZ (fail-closed) ve hata şifreden ayıklanmış olarak yazılır.
Durum değiştiren istekler özel başlık ister (istek_korumasi.py). API belge sayfaları kapalıdır.
İşlem mutabakatı bayrağı (T-42a, ISLEM_MUTABAKATI) her isteğin başında ayardan istek bağlamına konur (islem_ayari.BayrakAktarimi);
eksik ekstre taslağı bayrağı (T-134, EKSIK_EKSTRE_TASLAGI) da aynı yolla (eksik_ekstre_ayari.BayrakAktarimi).
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI

from . import __version__, dosyalar, goc, gunluk_suzgeci, hesaplar, islem_ayari, kullanicilar, oturum, profil, saglik, sifre_api, veritabani, yonetim
from . import en_son_ekstre_ayari  # T-196 en son ekstre bayrağı
from . import talimat_ayari  # T-197 talimat kontrolü bayrağı
from . import doviz_ayari  # T-42c döviz listesi bayrağı
from .mutabakat import api as mutabakat_api
from .mutabakat import is_akisi_api, liste_api, okuma_api, onay_api, secim_api, toplama_api
from .mutabakat import ay_api  # T-87 aylık mutabakat: GET /api/aylar/{ay}
from .mutabakat import islem_api  # T-42a işlem mutabakatı: kredi / döviz "bugün işlem yok" beyanı (bayrak kapalıyken 404)
from .mutabakat import ozet_api  # T-128 günün özeti: GET /api/gunler/{tarih}/ozet
from .mutabakat import teyit_api  # T-120 hazine ve muhasebe teyidi: POST / DELETE /api/gunler/{tarih}/teyit
from .mutabakat import yeniden_acma_api  # T-106 kapanmış günü yeniden açma: POST /api/gunler/{tarih}/yeniden-ac (ayar kapalıyken 403)
from .mutabakat import eksik_ekstre_api  # T-134 eksik ekstre e-postası taslakları (.eml; bayrak kapalıyken 404)
from . import eksik_ekstre_ayari
from . import yonetici_ozeti_ayari  # T-194 yönetici özeti taslağı bayrağı
from .mutabakat import yonetici_ozeti_api  # T-194 (.eml; bayrak kapalıyken 404)
from .mutabakat import hatirlatma_api  # T-200 gün sonu hatırlatması (ayar kapalıyken {"acik": false})
from .mutabakat import talimat_toplama_api  # T-201 talimatları klasörden alma (ayar boşken 404)
from . import ayar_api, pano, pano_donem, sirketler, takvim_api
from .rapor import api as rapor_api
from .rakam_yeri import api as rakam_yeri_api  # T-132 rakamın yeri: GET /api/gunler/{tarih}/rakam-yeri (ayar kapalıyken 404)
from .sabah import api as sabah_api  # T-135 sabah tek tuş: POST /api/gunler/{tarih}/sabah-baslat (ayar kapalıyken 404)
from .sabah import durum_api as sabah_durum_api  # T-135 eki: GET /api/gunler/{tarih}/sabah, PUT /api/sabah/klasor (ayar kapalıyken 404)
from .iade import api as iade_api  # T-219 iade faturası modülü: /api/iade (ayar IADE_MODULU kapalıyken 404)
from .iade.portal import api as iade_portal_api  # T-220 portalı doldurma: /api/iade/portal (ayar IADE_PORTAL kapalıyken 404)
from .iade.portal import toplu_api as iade_toplu_api  # T-223 toplu kesim: /api/iade/portal/toplu/kes (ayar IADE_TOPLU kapalıyken 404)
from .arayuz_sunumu import arayuzu_bagla, etkin_marka_klasoru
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
    if ayar.arayuz_klasoru:  # T-164 masaüstü paketi: ekran ve Excel raporları aynı marka klasörünü okur (karar tek yerde)
        ayar = dataclasses.replace(ayar, marka_klasoru=etkin_marka_klasoru(ayar.arayuz_klasoru, ayar.marka_klasoru))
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
    uygulama.add_middleware(eksik_ekstre_ayari.BayrakAktarimi, acik=ayar.eksik_ekstre_taslagi)  # T-134
    uygulama.add_middleware(en_son_ekstre_ayari.BayrakAktarimi, acik=ayar.en_son_ekstre)  # T-196
    uygulama.add_middleware(talimat_ayari.BayrakAktarimi, acik=ayar.talimat_kontrolu)  # T-197
    uygulama.add_middleware(doviz_ayari.BayrakAktarimi, acik=ayar.doviz_listesi)  # T-42c
    uygulama.add_middleware(yonetici_ozeti_ayari.BayrakAktarimi, acik=ayar.yonetici_ozeti)  # T-194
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
    uygulama.include_router(teyit_api.yonlendirici)
    uygulama.include_router(yeniden_acma_api.yonlendirici)
    uygulama.include_router(secim_api.yonlendirici)
    uygulama.include_router(okuma_api.yonlendirici)
    uygulama.include_router(toplama_api.yonlendirici)
    uygulama.include_router(eksik_ekstre_api.yonlendirici)
    uygulama.include_router(yonetici_ozeti_api.yonlendirici)
    uygulama.include_router(hatirlatma_api.yonlendirici)
    uygulama.include_router(talimat_toplama_api.yonlendirici)
    uygulama.include_router(liste_api.yonlendirici)
    uygulama.include_router(ay_api.yonlendirici)
    uygulama.include_router(islem_api.yonlendirici)
    uygulama.include_router(ozet_api.yonlendirici)
    uygulama.include_router(pano.yonlendirici)
    uygulama.include_router(pano_donem.yonlendirici)
    uygulama.include_router(is_akisi_api.yonlendirici)
    uygulama.include_router(ayar_api.yonlendirici)
    uygulama.include_router(takvim_api.yonlendirici)
    uygulama.include_router(rapor_api.yonlendirici)
    uygulama.include_router(rakam_yeri_api.yonlendirici)
    uygulama.include_router(sabah_api.yonlendirici)
    uygulama.include_router(sabah_durum_api.yonlendirici)
    uygulama.include_router(iade_api.yonlendirici)
    uygulama.include_router(iade_portal_api.yonlendirici)
    uygulama.include_router(iade_toplu_api.yonlendirici)
    if ayar.arayuz_klasoru:  # T-40 masaüstü paketi: kapı yok, ekranı sunucu sunar (yakalayıcı yol en sonda; kutuda boş)
        arayuzu_bagla(uygulama, ayar.arayuz_klasoru, ayar.marka_klasoru)
    return uygulama
