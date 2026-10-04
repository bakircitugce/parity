"""
Eksik ekstre e-postası taslakları (T-134) — ayar EKSIK_EKSTRE_TASLAGI açıkken; kapalıyken uçlar yok gibidir (404 bulunamadi, öteki
denetimlerden önce — islem_api.py deseni).

  GET /api/gunler/{tarih}/eksik-ekstre-taslaklari?dil=tr|en&sirket=KOD    taslakların listesi: banka başına hesap sayısı, konu ve dosya
                                                                          adı; kurum içi özetin konusu (eksik yoksa liste boş, özet null)
  GET /api/gunler/{tarih}/eksik-ekstre-taslagi.eml?banka=KOD&dil&sirket   bankaya ekstre talebinin taslağı (.eml, X-Unsent: 1)
  GET /api/gunler/{tarih}/eksik-ekstre-taslagi.eml?tur=ozet&dil&sirket    kurum içi "Eksik Ekstreler Hakkında" taslağı (bütün bankalar)

- Eksik hesaplar sabah toplamanın kararından (toplama_api.py): ekranda "Ekstre yok" görünen hesaplar; okunan, çelişen ve ekstresi
  beklenmeyen (payroll gibi, T-114) hesap girmez. Günün dosyaları her istekte okunur (toplama gibi; hiçbir şey yazmaz — denetim hariç).
- Parity e-posta GÖNDERMEZ: kişi taslağı Outlook'ta açar, kontrol eder, alıcıyı seçer, gönderir. Alıcı boştur: hesap listesinde bankanın
  talep adresi yok (posta_gondericisi bankanın GÖNDEREN adresidir, alıcı yapılmaz).
- Yetki: oturum + günün şirketi (gunu_coz: oturumsuz 401, başka şirketin günü 403). Rol sınırı yok: günün raporunu indirebilen taslağı da
  indirir (rapor/api.py deseni).
- Her taslak indirmesi denetim kaydına yazılır (eksik_ekstre_taslagi_indirildi: tür, banka(lar), hesap sayısı, dil, içeriğin özeti);
  rapor indirmeleri gibi kanıt paketinin denetim bölümüne girmez (indirme günü değiştirmez; rapor/veri.py denetim_satirlari).
- Eksik hesabı olmayan banka ya da eksiksiz günde özet: 404 eksik_ekstre_yok (ekran düğmeyi zaten çizmez; arada ekstre geldiyse söylenir).
- Dosya adı Türkçe harfli olabilir: başlıkta filename* (UTF-8) ve harfleri sadeleştirilmiş düz filename birlikte.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Literal
from urllib.parse import quote

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from .. import denetim, eksik_ekstre_ayari
from ..aciklama import dil_sec
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import gecerli_kullanici, istemci_adresi
from ..sirketler import gunu_coz, sirket_bul
from ..veritabani import baglanti
from .eksik_ekstre import EksikBanka, eksik_bankalar, eksik_hesap_sayisi
from .eksik_ekstre_taslagi import ozet_dosya_adi, ozet_konusu, ozet_taslagi, talep_dosya_adi, talep_konusu, talep_taslagi
from .gun import Gun
from .toplama_api import toplama, toplama_okumasi

yonlendirici = APIRouter()
EML = "message/rfc822"
_TR_HARF = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def taslak_acik() -> None:
    """Bağımlılık: ayar kapalıysa adres yok (404) — oturum ve şirket denetiminden önce."""
    if not eksik_ekstre_ayari.acik_mi():
        raise UygulamaHatasi(404, "bulunamadi", "Eksik ekstre taslakları açık değil (ayar EKSIK_EKSTRE_TASLAGI)")


def _eksikler(bag: psycopg.Connection, gun: Gun) -> list[EksikBanka]:
    """Toplamanın eksik hesapları, banka banka; T-Base hücreleri günün raporundan (aynı okuma, bir kez)."""
    okuma = toplama_okumasi(bag, gun)
    govde = toplama(bag, gun, "tr", okuma)
    satirlar = [s for _, rapor, _ in okuma.raporlar() for s in rapor.satirlar]
    return eksik_bankalar(govde["bankalar"], satirlar, gun.tarih)  # type: ignore[arg-type]


def _ek_basligi(ad: str) -> str:
    """Content-Disposition: düz filename (Türkçe harfler sadeleşir, başka harf atılır) + UTF-8 filename* (ekran bunu okur)."""
    duz = unicodedata.normalize("NFKD", ad.translate(_TR_HARF)).encode("ascii", "ignore").decode("ascii")
    duz = re.sub(r'["\\]', "_", duz).strip() or "taslak.eml"
    return f"attachment; filename=\"{duz}\"; filename*=UTF-8''{quote(ad, safe='')}"


@yonlendirici.get("/api/gunler/{tarih}/eksik-ekstre-taslaklari", dependencies=[Depends(taslak_acik)])
def taslak_listesi(dil: str = "tr", gun: Gun = Depends(gunu_coz), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Günün taslakları: ekstresi gelmeyen hesabı olan her banka için bir talep, hepsi için bir kurum içi özet (eksik yoksa ikisi de yok)."""
    dil = dil_sec(dil)
    bankalar = _eksikler(bag, gun)
    sirket = sirket_bul(bag, gun.sirket_id)
    return {
        **gun.disari(),
        "taslaklar": [{"banka": b.kod, "ad": b.ad, "hesapSayisi": len(b.hesaplar), "konu": talep_konusu(b, sirket.ad, gun.tarih, dil),
                       "dosyaAdi": talep_dosya_adi(b, gun.tarih, dil)} for b in bankalar],
        "ozet": {"bankaSayisi": len(bankalar), "hesapSayisi": eksik_hesap_sayisi(bankalar),
                 "konu": ozet_konusu(gun.sirket_kodu, gun.tarih, dil), "dosyaAdi": ozet_dosya_adi(gun.sirket_kodu, gun.tarih, dil)}
        if bankalar else None,
    }


@yonlendirici.get("/api/gunler/{tarih}/eksik-ekstre-taslagi.eml", dependencies=[Depends(taslak_acik)])
def taslak_indir(istek: Request, banka: str = "", tur: Literal["banka", "ozet"] = "banka", dil: str = "tr",
                 gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(gecerli_kullanici),
                 bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Bir taslağın .eml dosyası (`tur=banka` + `banka=KOD` ya da `tur=ozet`); imza oturumdaki kişinin adı. İndirme denetim kaydında."""
    dil = dil_sec(dil)
    bankalar = _eksikler(bag, gun)
    if tur == "ozet":
        if not bankalar:
            raise UygulamaHatasi(404, "eksik_ekstre_yok", "Bu gün için ekstresi gelmeyen hesap yok")
        icerik = ozet_taslagi(bankalar, gun.sirket_kodu, gun.tarih, dil, kullanici.ad_soyad)
        ad = ozet_dosya_adi(gun.sirket_kodu, gun.tarih, dil)
        ayrinti: dict[str, object] = {"tur": "ozet", "bankalar": [b.kod for b in bankalar], "hesap_sayisi": eksik_hesap_sayisi(bankalar)}
    else:
        secilen = next((b for b in bankalar if b.kod == banka.strip().upper()), None)
        if secilen is None:
            raise UygulamaHatasi(404, "eksik_ekstre_yok", f"Bu bankanın ({banka.strip()}) bu gün için ekstresi gelmeyen hesabı yok")
        icerik = talep_taslagi(secilen, sirket_bul(bag, gun.sirket_id).ad, gun.tarih, dil, kullanici.ad_soyad)
        ad = talep_dosya_adi(secilen, gun.tarih, dil)
        ayrinti = {"tur": "banka", "banka": secilen.kod, "hesap_sayisi": len(secilen.hesaplar)}
    denetim.yaz(bag, "eksik_ekstre_taslagi_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), **ayrinti, "dil": dil, "ozet": hashlib.sha256(icerik).hexdigest()}, adres=istemci_adresi(istek))
    bag.commit()
    return Response(icerik, media_type=EML, headers={"Content-Disposition": _ek_basligi(ad), "Cache-Control": "no-store"})
