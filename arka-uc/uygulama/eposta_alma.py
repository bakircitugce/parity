"""
E-postadan belge çıkarma (T-31) — yüklenen Outlook e-postası (.msg) parçalarına ayrılır: ekler ve okunabilir gövde günün
belgeleri olur; e-postanın kendisi kaynak (kanıt) olarak saklanır, güne bağlanmaz.

- Her ek `dosya` tablosuna ayrı kayıt olur (kaynak 'posta', ust_dosya_id = e-posta). İçerik özeti tekildir: aynı ekstre ikinci
  kez gelince (e-posta yeniden yüklendi, banka yeniden gönderdi) yeni kayıt açılmaz, var olan güne bağlanır — mükerrer belge
  olmaz. Türü rapor ya da ekstre olan ekler güne bağlanır; ötekiler (imza görseli, tanınmayan biçim) saklanır ama güne girmez.
- Gövde: bir okuyucu gövde metnini ekstre olarak tanıyorsa (Garanti gibi bankalar ekstreyi gövdede tablo olarak gönderir)
  "<konu> (gövde).txt" adıyla belge olur ve güne bağlanır. Eksiz ama gövdeli e-posta böylece geçerlidir (GPT görüşü).
- Eksiz cevap (Denizbank "Hareket bulunmamaktadır.", ürün sahibi onayı 04.10.2026): gövde tek başına okunmuyorsa e-postanın cevap belgesi
  yazılır (okuyucular/eposta_cevabi.py: gönderen, hesap listesinde göndericiyi yazan bankalar, konu, ekler, gövde) ve bir okuyucu onu
  tanırsa (denizbank_cevap.py) aynı adla belge olur. Karar okuyucunundur; burada yalnız gerçekler toplanır.
- Güne bağlanan ek de okunabilir gövde de yoksa uyarı `eposta_okunabilir_belge_yok` (sessiz kalmaz); gömülü/OLE ekler
  `atlananlar`da adıyla listelenir (`eposta_ek_atlandi`). E-posta kaydı `eposta` tablosuna (göç 0012).
- Gün kapalıysa güne bağlama 409 verir (olağan yüklemeyle aynı kural); e-posta kaydı yine saklanır (işlem çağıranındır).
- Şirket (T-36): aynı e-postada üç şirketin ekstresi gelebilir. Her parçanın şirketi IBAN'larından bulunur (sirketler.py):
  parça hedef günün şirketine aitse (ya da şirketi bilinmiyorsa) hedef güne; başka şirkete aitse ve kullanıcı o şirketi
  görebiliyorsa O ŞİRKETİN aynı tarihli gününe bağlanır (toplayıcı belgeyi IBAN'dan şirkete ayırır); göremiyorsa saklanır ama
  güne girmez, `eposta_ek_baska_sirket` uyarısı verilir.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass

import psycopg

from . import denetim
from .dosya_turu import tespit_et
from .kullanicilar import Kullanici
from .mutabakat.gun import Gun
from .okuma_onbellegi import onbellek as okuma_onbellegi
from .okuyucular import eposta, eposta_cevabi
from .okuyucular.tablo import OkumaHatasi
from .sirketler import belgenin_sirketleri, erisilebilir

GuneEkle = Callable[[psycopg.Connection, Gun | None, int, Kullanici, str], None]
GUNE_GIREN_TURLER = ("tbase_raporu", "ekstre")
_DENETIM_KARAKTERI = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class Parca:
    dosya_id: int
    ad: str
    bicim: str
    tur: str
    tekrar: bool  # aynı içerik daha önce kaydedilmişti
    gune_eklendi: bool
    sirketler: tuple[str, ...] = ()  # bağlandığı şirket kodları
    baska_sirket: tuple[str, ...] = ()  # ait olduğu ama kullanıcının göremediği şirketler (güne girmedi)

    def disari(self) -> dict[str, object]:
        return {"id": self.dosya_id, "ad": self.ad, "bicim": self.bicim, "tur": self.tur, "tekrar": self.tekrar, "guneEklendi": self.gune_eklendi,
                "sirketler": list(self.sirketler), "baskaSirket": list(self.baska_sirket)}


def _temiz_ad(ad: str, varsayilan: str) -> str:
    ad = _DENETIM_KARAKTERI.sub("", ad.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    return (ad or varsayilan)[:255]


def _hedef_gunler(bag: psycopg.Connection, gun: Gun, ad: str, icerik: bytes, kullanici: Kullanici) -> tuple[list[Gun], list[str]]:
    """Parçanın bağlanacağı günler ve (varsa) kullanıcının göremediği şirket kodları."""
    sirketler = belgenin_sirketleri(bag, ad, icerik, gun.tarih)
    if not sirketler or gun.sirket_id in sirketler:
        hedefler = {gun.sirket_id: gun.sirket_kodu, **{k: v for k, v in sirketler.items()}}
    else:
        hedefler = dict(sirketler)
    izinli = {s.id: s.kod for s in erisilebilir(bag, kullanici)}
    gunler = [Gun(s, kod, gun.tarih) for s, kod in sorted(hedefler.items(), key=lambda h: h[1]) if s in izinli or s == gun.sirket_id]
    disarida = sorted(kod for s, kod in hedefler.items() if s not in izinli and s != gun.sirket_id)
    return gunler, disarida


def _parca_kaydet(bag: psycopg.Connection, ust_id: int, ad: str, icerik: bytes, gun: Gun | None, kullanici: Kullanici, adres: str,
                  gune_ekle: GuneEkle) -> Parca:
    ozet = hashlib.sha256(icerik).hexdigest()
    tespit = okuma_onbellegi.tespit(bag, icerik, ad)  # T-58: aynı ek yeniden gelince görüntüden yeniden okunmaz
    satir = bag.execute(
        "INSERT INTO dosya (ozet, ad, tur, bicim, boyut, icerik, kaynak, ust_dosya_id, yukleyen_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'posta', %s, %s) ON CONFLICT (ozet) DO NOTHING RETURNING id, tur, bicim",
        (ozet, ad, tespit.tur, tespit.bicim, len(icerik), icerik, ust_id, kullanici.id)).fetchone()
    tekrar = satir is None
    if tekrar:
        satir = bag.execute("SELECT id, tur, bicim FROM dosya WHERE ozet = %s", (ozet,)).fetchone()
    kimlik, tur, bicim = satir
    if gun is None or tur not in GUNE_GIREN_TURLER:
        return Parca(int(kimlik), ad, bicim, tur, tekrar, False)
    hedefler, disarida = _hedef_gunler(bag, gun, ad, icerik, kullanici)
    for hedef in hedefler:
        gune_ekle(bag, hedef, kimlik, kullanici, adres)
    return Parca(int(kimlik), ad, bicim, tur, tekrar, bool(hedefler), tuple(h.sirket_kodu for h in hedefler), tuple(disarida))


def _listedeki_bankalar(bag: psycopg.Connection, adres: str) -> tuple[str, ...]:
    """Hesap listesinde bu göndericiyi posta_gondericisi olarak yazan bankalar ("KOD Ad"). Listedeki yazım tam adres ya da alan adıdır
    ('|' ile birden çok); eşleşme tam adres ya da alan adı (alt alan dahil) — parça araması değil: gönderen kimliği okuyucunun kararına girer."""
    adres = adres.strip().lower()
    alan = adres.rsplit("@", 1)[1] if "@" in adres else ""
    bankalar: set[str] = set()
    for kod, ad, gondericiler in bag.execute(
            "SELECT DISTINCT b.kod, b.ad, h.posta_gondericisi FROM hesap h JOIN banka b ON b.id = h.banka_id "
            "WHERE h.etkin AND h.posta_gondericisi <> ''").fetchall():
        for yazim in (g.strip() for g in str(gondericiler).lower().split("|")):
            alan_yazimi = yazim.removeprefix("@")  # "@denizbank.com" de alan adıdır
            if yazim and (yazim == adres or (alan and "@" not in alan_yazimi and (alan == alan_yazimi or alan.endswith("." + alan_yazimi)))):
                bankalar.add(f"{kod} {ad}")
    return tuple(sorted(bankalar))


def _cevap_belgesi(bag: psycopg.Connection, posta: eposta.Eposta) -> bytes | None:
    """Eksiz banka cevabının belgesi (okuyucular/eposta_cevabi.py), bir okuyucu tanıyorsa; tanımıyorsa None (belge olmaz)."""
    if not posta.govde.strip():
        return None
    belge = eposta_cevabi.belge_yaz(posta, _listedeki_bankalar(bag, posta.gonderen_adres))
    return belge if tespit_et(belge, "cevap.txt").tur == "ekstre" else None


def govde_belgesi(bag: psycopg.Connection, posta: eposta.Eposta) -> bytes | None:
    """Gövdeden çıkan belge: gövdedeki tabloyu bir okuyucu ekstre olarak tanıyorsa gövdenin kendisi (Garanti), tanımıyorsa eksiz cevabın
    belgesi (Denizbank "hareket yok"); ikisi de değilse None. Yükleme (epostayi_isle) ve sabah tek tuşun gün kararı (sabah/gun_karari.py)
    ikisi de bunu kullanır. 🔴 T-168 incelemesi (05.10.2026): karar cevap belgesini kurmuyordu; Denizbank'ın eksiz cevabı tarihsiz sayılıp
    geliş saatine düşüyor, geç gelen cevap alınmıyordu."""
    govde = posta.govde.encode("utf-8")
    if posta.govde.strip() and tespit_et(govde, "govde.txt").tur == "ekstre":
        return govde
    return _cevap_belgesi(bag, posta)


def epostayi_isle(bag: psycopg.Connection, dosya_id: int, icerik: bytes, gun: Gun | None, kullanici: Kullanici, adres: str,
                  gune_ekle: GuneEkle, bicim: str = "msg") -> dict[str, object]:
    """E-postayı (.msg ya da .eml) çözer, kaydını yazar, eklerini ve okunabilir gövdesini belge yapar; ekrana dönecek özet."""
    try:
        posta = eposta.oku(icerik, bicim)
    except OkumaHatasi as hata:
        return {"konu": "", "gonderen": "", "parcalar": [], "atlananlar": [], "uyarilar": ["eposta_okunamadi"], "hata": str(hata)}
    bag.execute(
        "INSERT INTO eposta (dosya_id, konu, gonderen_adi, gonderen_adres, gonderim, mesaj_kimligi, govde_metni, ek_sayisi, kod_sayfasi) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (dosya_id) DO NOTHING",
        (dosya_id, posta.konu[:500], posta.gonderen_adi[:200], posta.gonderen_adres[:200], posta.gonderim, posta.mesaj_kimligi[:500],
         posta.govde, len(posta.ekler), posta.kod_sayfasi))
    parcalar = [_parca_kaydet(bag, dosya_id, _temiz_ad(ek.ad, f"ek-{sira}"), ek.icerik, gun, kullanici, adres, gune_ekle)
                for sira, ek in enumerate(posta.ekler, start=1)]
    ad = _temiz_ad(f"{posta.konu or 'e-posta'} (gövde).txt", "e-posta (gövde).txt")
    if (belge := govde_belgesi(bag, posta)) is not None:  # gövdedeki tablo ya da eksiz cevap (Denizbank "hareket yok"): okuyucusu tanıyor
        parcalar.append(_parca_kaydet(bag, dosya_id, ad, belge, gun, kullanici, adres, gune_ekle))
    uyarilar: list[str] = []
    if not any(p.gune_eklendi for p in parcalar) if gun is not None else not any(p.tur in GUNE_GIREN_TURLER for p in parcalar):
        uyarilar.append("eposta_okunabilir_belge_yok")
    if any(p.baska_sirket for p in parcalar):
        uyarilar.append("eposta_ek_baska_sirket")
    if posta.atlananlar:
        uyarilar.append("eposta_ek_atlandi")
    denetim.yaz(bag, "eposta_ayristirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"dosya:{dosya_id}",
                ayrinti={"konu": posta.konu[:200], "gonderen": posta.gonderen_adres[:200], "ek": len(posta.ekler),
                         "belge": sum(1 for p in parcalar if p.tur in GUNE_GIREN_TURLER), **(gun.denetim() if gun else {"tarih": None}),
                         "uyarilar": uyarilar}, adres=adres)
    return {"konu": posta.konu, "gonderen": posta.gonderen_adres, "parcalar": [p.disari() for p in parcalar],
            "atlananlar": list(posta.atlananlar), "uyarilar": uyarilar}
