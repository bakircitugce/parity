"""
Gün sonu hatırlatması (T-200; Tuğçe 10.10 "17:00 hatırlatma", Mehmet 01.11.2026) — GET /api/hatirlatma

Ayar GUN_SONU_HATIRLATMASI (kapalı başlar; AGENTS kural 8). Açıkken: bugün iş günüyse bir önceki mutabakat gününün şirket başına durumu
ve kesim saatinin (Ayarlar → kesim saati, T-56; veritabanındaki ayar) geçip geçmediği söylenir; ekran üst barın altında şerit çizer
("Kesim saati 17:00 geçti: 24.09.2026 günü kapanmadı — PMPS: karşılaştırılmadı · PMTM: onay bekliyor", "Güne git"). Kapalıyken gövde
{"acik": false}; ekran oturum gövdesinde "gunSonuHatirlatmasi" yoksa hiç sormaz (oturum.oturum_govdesi).
- Hangi gün: bankaların gün sonu ekstreleri ertesi sabah gelir; D günü D+1'de kapanır. Bugün iş günü değilse (hafta sonu, tatil) hatırlatma
  yok — gün None, şirket listesi boş. Ay sonu Cumartesisi mutabakat günüdür ama iş günü değildir: onun işi Pazartesi yapılır, Pazartesi
  hatırlatılır (önceki mutabakat günü = ay sonu Cumartesisi; takvim.onceki_mutabakat_gunu).
- Durum şirket başına: kapali (listeye girmez; gun_durumu.gun_kapali_mi — onay zinciri tamam) · onay_bekliyor (geçerli çalıştırma var, zincir
  tamam değil) · calistirilmadi (karşılaştırma hiç yok: dosya yüklenmemiş de olabilir).
- Saat: sunucunun Türkiye saati (rapor/stil.TURKIYE_SAATI; masaüstü paketinde bilgisayarın saati zaten Türkiye). Kesim saatinin varsayılanı
  23:59 (göç 0004): ayar açılsa da yönetici saati koyana kadar şerit çıkmaz — sessiz değil, ekranın Ayarlar sayfası bunu söyler.
  `simdi()` testte değiştirilir (zaman makinesi yok).
- Yalnız okur; denetim kaydı yazmaz. Şirketler kişinin görebildikleri (sirketler.gorunen_sirketler; şirket başlığı verilirse yalnız o).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time

import psycopg
from fastapi import APIRouter, Depends, Request

from .. import takvim
from ..rapor.stil import TURKIYE_SAATI
from ..oturum import Kullanici, gecerli_kullanici
from ..sirketler import Sirket, gorunen_sirketler
from ..veritabani import baglanti
from .gun import Gun
from .gun_durumu import gun_kapali_mi
from .sorgular import calisma_ozeti

yonlendirici = APIRouter()
KAPALI, ONAY_BEKLIYOR, CALISTIRILMADI = "kapali", "onay_bekliyor", "calistirilmadi"


def simdi() -> datetime:
    """Sunucunun Türkiye saati, saat dilimsiz — testler bu adı değiştirir."""
    return datetime.now(TURKIYE_SAATI).replace(tzinfo=None)


def kesim_saati(bag: psycopg.Connection) -> time:
    """Ayarlardaki kesim saati (tek satırlı ayarlar tablosu; ayar_api ile değişir)."""
    return bag.execute("SELECT kesim_saati FROM ayarlar").fetchone()[0]


def gun_durumu(bag: psycopg.Connection, gun: Gun) -> str:
    """kapali · onay_bekliyor · calistirilmadi (bkz. dosya başı)."""
    if gun_kapali_mi(bag, gun):
        return KAPALI
    return ONAY_BEKLIYOR if calisma_ozeti(bag, gun) else CALISTIRILMADI


def hatirlatma(bag: psycopg.Connection, sirketler: list[Sirket], an: datetime, tatiller: Iterable[date] = ()) -> dict[str, object]:
    """Gövde: acik, kesimSaati, simdi, gun (bugün iş günü değilse None), gecti (an ≥ kesim saati), acikSirketler [{kod, ad, durum}]."""
    kume = set(tatiller)
    kesim = kesim_saati(bag)
    govde: dict[str, object] = {"acik": True, "kesimSaati": kesim.strftime("%H:%M"), "simdi": an.isoformat(timespec="minutes"),
                                "gun": None, "gecti": False, "acikSirketler": []}
    if not takvim.is_gunu_mu(an.date(), kume):
        return govde
    gun = takvim.onceki_mutabakat_gunu(an.date(), kume)
    acik = []
    for s in sirketler:
        durum = gun_durumu(bag, Gun(s.id, s.kod, gun))
        if durum != KAPALI:
            acik.append({"kod": s.kod, "ad": s.ad, "durum": durum})
    return {**govde, "gun": gun.isoformat(), "gecti": an.time() >= kesim, "acikSirketler": acik}


@yonlendirici.get("/api/hatirlatma")
def hatirlatmayi_getir(istek: Request, kullanici: Kullanici = Depends(gecerli_kullanici),
                       bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Ayar kapalıyken {"acik": false} (ekran zaten sormaz); açıkken bugünün hatırlatma gövdesi. Şirketler bayrak denetiminden SONRA
    çözülür (gorunen_sirketler bağımlılık olsaydı şirketsiz yöneticide kapalı ayarda bile 404 sirket_tanimsiz dönerdi)."""
    if not istek.app.state.ayarlar.gun_sonu_hatirlatmasi:
        return {"acik": False}
    return hatirlatma(bag, gorunen_sirketler(istek, kullanici, bag), simdi(), takvim.tatiller(bag))
