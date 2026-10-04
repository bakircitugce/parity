"""
Çatışan belgede seçim (T-17) — aynı hesap-gün için birden çok farklı ekstre varsa insan hangisinin esas olduğunu seçer.
Gün = şirket + tarih (T-36; şirket X-Sirket başlığı ya da ?sirket=KOD ile).

  POST   /api/gunler/{tarih}/secim         {iban, dosyaId, aciklama?}   seçer (hazırlayan, yönetici)
  DELETE /api/gunler/{tarih}/secim/{iban}                                seçimi kaldırır

- Seçim ancak gerçekten çatışma varsa yapılır (o gün o IBAN için en az iki farklı dosyada ekstre); seçilen dosya
  adaylardan biri olmalı. Adaylar son çalıştırmada okunmuş ekstrelerdir (çatışma sonuçta MÜKERRER BELGE olarak görülür).
- Seçim ya da kaldırma günün girdisini değiştirir: gün kendiliğinden yeniden hesaplanır (T-120: hazine ve muhasebe teyidini
  beklemez); eski sonuç ve onayları geçersiz olur. Kapalı günde seçim yapılamaz. Her seçim denetim kaydına yazılır.
- Düzeltilmiş belge yüklemek de bir yoldur: yanlış dosya günden çıkarılır, doğrusu eklenir (teyit düşer, yeniden işaretlenir).
- Seçim değişince bağımlı öteki açık günler de yeniden hesaplanır (ertesi günün sürekliliği seçilen belgeye dayanır — GPT S5);
  bağımlılık günün BÜTÜN dosyalarının en eski ekstre tarihine göre bulunur (GPT Y2/Z2).
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .. import denetim, iban
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import istemci_adresi, rol_gerekli
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .calistirma import gunu_yenile, sonraki_gunleri_yenile
from .gun import Gun
from .gun_durumu import GunKapali, kapaliysa_dur
from .saklama import en_eski_ekstre_tarihi

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")


class SecimIstegi(BaseModel):
    iban: str = Field(min_length=15, max_length=50)
    dosyaId: int
    aciklama: str = Field(default="", max_length=500)


def _kapaliysa_409(bag: psycopg.Connection, gun: Gun) -> None:
    try:
        kapaliysa_dur(bag, gun)
    except GunKapali as hata:
        raise UygulamaHatasi(409, "gun_kapali", str(hata)) from None


def _bagimli_gunleri_yenile(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, istek: Request) -> None:
    """Seçim günü yeniden hesaplarken günün dosyalarındaki BÜTÜN ekstreler geçmişe girer (o güne yeni yüklenmiş eski tarihli
    belge dahil): bağımlı günler, günün bütün dosyalarının en eski ekstre tarihinden sonrakilerdir.
    🔴 GPT Z2 (27.09.2026): eşik verilmiyor, yalnız işlem gününden sonrasına bakılıyordu; 25'e yüklenen 23 tarihli belge
    seçimle geçmişe girince 24 eski sonucuyla (OK) kalıyordu."""
    sonraki_gunleri_yenile(bag, gun, "önceki günün belge seçimi değişti", kullanici, istemci_adresi(istek),
                           esik=en_eski_ekstre_tarihi(bag, gun=gun))


@yonlendirici.post("/api/gunler/{tarih}/secim")
def sec(govde: SecimIstegi, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
        bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    _kapaliysa_409(bag, gun)
    hesap = iban.esitle(govde.iban)
    adaylar = {d for (d,) in bag.execute(
        "SELECT DISTINCT e.dosya_id FROM ekstre e JOIN gun_dosyasi g ON g.dosya_id = e.dosya_id AND g.sirket_id = %s AND g.tarih = %s "
        "WHERE e.iban = %s AND e.tarih = %s", (gun.sirket_id, gun.tarih, hesap, gun.tarih)).fetchall()}
    if len(adaylar) < 2:
        raise UygulamaHatasi(409, "secim_gereksiz", "Bu hesap-gün için çatışan belge yok")
    if govde.dosyaId not in adaylar:
        raise UygulamaHatasi(422, "secim_gecersiz", "Seçilen dosya bu hesap-günün belgelerinden biri değil")
    bag.execute("INSERT INTO gun_secimi (sirket_id, tarih, iban, dosya_id, secen_id, aciklama) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (sirket_id, tarih, iban) DO UPDATE SET dosya_id = EXCLUDED.dosya_id, secen_id = EXCLUDED.secen_id, "
                "secildi = now(), aciklama = EXCLUDED.aciklama",
                (gun.sirket_id, gun.tarih, hesap, govde.dosyaId, kullanici.id, govde.aciklama.strip()))
    denetim.yaz(bag, "belge_secildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"dosya:{govde.dosyaId}",
                ayrinti={**gun.denetim(), "iban": hesap, "aciklama": govde.aciklama.strip()}, adres=istemci_adresi(istek))
    yenilendi = gunu_yenile(bag, gun, "belge seçildi", kullanici, istemci_adresi(istek))
    _bagimli_gunleri_yenile(bag, gun, kullanici, istek)
    bag.commit()
    return {**gun.disari(), "iban": hesap, "dosyaId": govde.dosyaId, "yenidenHesaplandi": yenilendi}


@yonlendirici.delete("/api/gunler/{tarih}/secim/{hesap_iban}")
def secimi_kaldir(hesap_iban: str, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                  bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    _kapaliysa_409(bag, gun)
    hesap = iban.esitle(hesap_iban)
    if bag.execute("DELETE FROM gun_secimi WHERE sirket_id = %s AND tarih = %s AND iban = %s RETURNING 1",
                   (gun.sirket_id, gun.tarih, hesap)).fetchone() is None:
        raise UygulamaHatasi(404, "secim_yok", "Bu hesap-gün için seçim yok")
    denetim.yaz(bag, "belge_secimi_kaldirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=gun.etiket, ayrinti={**gun.denetim(), "iban": hesap}, adres=istemci_adresi(istek))
    yenilendi = gunu_yenile(bag, gun, "belge seçimi kaldırıldı", kullanici, istemci_adresi(istek))
    _bagimli_gunleri_yenile(bag, gun, kullanici, istek)
    bag.commit()
    return {**gun.disari(), "iban": hesap, "yenidenHesaplandi": yenilendi}
