"""
Günü yeniden açma adresi (T-106) — kurallar yeniden_acma.py'de, okuma tarafı (eski kapanışın indirmesi, önceki kapanışlar) kapanislar.py'de.
Gün = şirket + tarih (T-36; şirket X-Sirket başlığı ya da ?sirket=KOD).

  POST /api/gunler/{tarih}/yeniden-ac   {neden, calisma}   kapanmış günü yeniden açar (hazırlayan, yönetici) → 200, gün gövdesi

`calisma`: ekranda görülen kapanmış çalıştırma. Cevap GET /api/gunler/{tarih} ile aynı gövdedir (günü sıfırlama gibi): ekran onu
doğrudan günün hâli yapar; commit'ten ÖNCE, gün kilitliyken kurulur (araya giren bir yazma cevabı başka bir güne çevirmesin).
Hata kodları: 403 yetki_yok (kontrol eden, onaylayan) · 403 yeniden_acma_kapali (ayar kapalı) · 422 neden_gecersiz · 409 gun_kapali_degil
· 409 sonuc_degisti (görülen kapanış değişti) · 422 gecersiz_istek (calisma eksik ya da sayı değil). Yazma denetim kaydında (kural 21).
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..kullanicilar import Kullanici
from ..oturum import istemci_adresi, rol_gerekli
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .api import _gun_govdesi as gun_govdesi  # gün gövdesi tek yerde kurulur (GET gün ve sıfırlama da onu döner)
from .gun import Gun
from .yeniden_acma import yeniden_ac

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")  # mutabakatı yapan tanımlı kullanıcılar (Tuğçe 03.10): dosya yükleme ve teyitle aynı


class YenidenAcmaIstegi(BaseModel):
    # Kural (boşluk sayılmadan 10–500) gövdede denetlenir: kod gecersiz_istek değil neden_gecersiz olsun; üst sınır yalnız aşırı gövdeye
    neden: str = Field(default="", max_length=5000)
    calisma: int  # ekranda görülen kapanmış çalıştırma (GPT S2 deseni): değiştiyse 409 sonuc_degisti


@yonlendirici.post("/api/gunler/{tarih}/yeniden-ac")
def gunu_yeniden_ac(govde: YenidenAcmaIstegi, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                    bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    yeniden_ac(bag, gun, kullanici, govde.neden, istemci_adresi(istek), gorulen_calisma=govde.calisma)
    cevap = gun_govdesi(bag, gun)  # commit'ten ÖNCE, gün kilitliyken (api.gunu_sifirla gibi)
    bag.commit()
    return cevap
