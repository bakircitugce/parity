"""
Formu doldurma (T-220) — tarifin adımlarını (tarif.py) sırayla çalıştırır ve HER ADIMDAN SONRA portaldan geri okunan değeri
Parity'nin yazmak istediğiyle karşılaştırır. Tarayıcıyı bilmez: komutları bir yürütücü çalıştırır (robot.py gerçek tarayıcıyı, testler
sahtesini verir).

Sessiz hata yok (AGENTS kural 9) — her adımın açık bir sonucu vardır:
  tamam      yazıldı ve portaldan geri okunan değer aynı
  kontrol    yapıldı ama doğrulanamadı ya da alan zayıf kanıtla bulundu (insan portalda bakmalı)
  atlandi    yazılacak değer yok (asıl faturada yok) ya da kuruma özel ayar verilmemiş
  yapilamadi alan / sütun / seçenek bulunamadı ya da yazılamadı (neden kodu ve tanılama ayrıntısıyla)
  uyusmuyor  yazıldı ama portal başka bir değer gösteriyor (yuvarlama, büyük harfe çevirme, geçersiz sayma …); ya da alan kilitli ve
             değeri isteneni tutmuyor. Kilitli alanın değeri zaten doğruysa adım "tamam"dır (yazmaya gerek yoktu).
Bir adım yapılamazsa SONRAKİLERE DEVAM EDİLİR: tek denemede eksiklerin hepsi görülsün; form zaten kaydedilmez ("Kaydet"e insan basar).
Durduran durumlar (kalan adımlar çalışmaz): portal uyarı kutusu açtı, tarayıcı uyarısı çıktı, bağlantı koptu, süre doldu.
Başlamadan önce form boş olmalı: dolu forma ikinci kez yazılmaz (aynı satırlar iki kez eklenmesin).
Bir satırda aynı sütuna iki adım yazamaz: sütun yanlış bulunduysa önceki adımın yazdığı sessizce ezilmesin (T-222 — 07.12.2026'da mal /
hizmet adı kod sütununa yazılmış, geri okuma "doğru" demişti). Ekrana giden sonuç, adımın portalda NEREYE yazdığını (alanın etiketi /
sütunun başlığı) ve seçenek bulunamadıysa listede NE olduğunu da taşır: yanlış yer ya da yanlış yazım tek bakışta görülsün.

Para kuralı (AGENTS kural 5): tutar ve kur metin olarak taşınır, karşılaştırma Decimal ile yapılır; "yaklaşık eşit" yoktur.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from . import tarif
from .cdp import CdpHatasi
from .tarif import Adim, kat

EN_UZUN_SURE = 240.0  # bir formun doldurulması en çok bu kadar sürer (saniye); aşılırsa durur
_SALT_OKUR = ("oku", "depoda_ara")
_AYRINTI = ("denenen", "sayi", "ornek", "etiket", "baslik", "sira", "secenek", "kademe", "mesaj", "dugme", "hassasiyet", "gecersiz",
            "metin", "kapali", "yer", "yol", "eklendi", "dokunulmadi")  # tanılamaya giren alanlar: yapı ve neden; YAZILAN / OKUNAN değer girmez
_IADE_KOMUTLARI = ("iade_yaz", "iade_ekle")  # iade edilen fatura satırının kaydını (varsa) alan komutlar
_IADE_SATIRI = -1  # `kullanilan` sütun kümesinde iade satırının anahtarı (mal / hizmet satırları 1, 2, …)
_SECENEK_NEDENLERI = ("secenek_yok", "secenek_belirsiz")
_TRY = re.compile(r"(^|[^a-z])(try|tl)([^a-z]|$)|turk lirasi")


class Yurutucu(Protocol):
    def komut(self, ad: str, arg: dict[str, Any] | None = None, sure: float = 30.0) -> dict[str, Any]: ...


class Durduruldu(Exception):
    """Doldurma kesildi: kod (form_dolu · pencere · tarayici_uyarisi · baglanti · zaman_asimi · sure_doldu · ext_yok) ve ayrıntı."""

    def __init__(self, kod: str, ayrinti: dict[str, Any] | None = None) -> None:
        super().__init__(kod)
        self.kod = kod
        self.ayrinti = ayrinti or {}


@dataclass
class AdimSonucu:
    kod: str
    grup: str
    satir: int
    durum: str
    neden: str = ""
    beklenen: str = ""
    okunan: str = ""
    ayrinti: dict[str, Any] = field(default_factory=dict)

    def disari(self) -> dict[str, Any]:
        """Ekrana giden hâl (değerlerle: yazılan ve portalda görünen). `yer`: portaldaki alanın etiketi ya da sütunun başlığı (Parity
        nereye yazdı); `secenekler`: aranan seçenek listede yoksa / belirsizse listenin ilk seçenekleri (doğru yazım görülsün)."""
        secenekler = self.ayrinti.get("ornek") if self.neden in _SECENEK_NEDENLERI else None
        return {"kod": self.kod, "grup": self.grup, "satir": self.satir, "durum": self.durum, "neden": self.neden,
                "beklenen": self.beklenen, "okunan": self.okunan, "yer": str(self.ayrinti.get("yer") or self.ayrinti.get("etiket") or "")[:80],
                "secenekler": [str(s)[:80] for s in secenekler[:8]] if isinstance(secenekler, list) else []}

    def tani(self) -> dict[str, Any]:
        """Tanılama dosyasına giren hâl: değer yok, yalnız neden ve yapı."""
        return {"kod": self.kod, "satir": self.satir, "durum": self.durum, "neden": self.neden, "ayrinti": self.ayrinti}


@dataclass
class Sonuc:
    sonuc: str  # tamam · kontrol · eksik · durdu
    adimlar: list[AdimSonucu]
    neden: str = ""  # durduysa kodu
    ayrinti: dict[str, Any] = field(default_factory=dict)  # durduysa: uyarı kutusunun başlığı ve yazısı …


def _sayi(metin: str) -> Decimal | None:
    try:
        return Decimal(metin.strip().replace("%", "").replace(" ", "").replace(",", "."))
    except (InvalidOperation, AttributeError):
        return None


def _tarih(metin: str) -> str:
    """Geri okunan tarih ISO'ya: tarih alanı ISO verir, düz yazı alanı gün.ay.yıl."""
    m = re.fullmatch(r"\s*(\d{1,2})[./-](\d{1,2})[./-](\d{4})\s*", metin)
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else metin.strip()[:10]


def _secim_tutarli(c: dict[str, Any]) -> bool:
    """Seçimden sonra alan gerçekten seçilen kaydı mı tutuyor: saklanan değer aynı, ya da ekranda seçilenin yazısı görünüyor."""
    if str(c.get("okunan", "")) == str(c.get("secilen", "")) and c.get("secilen") is not None:
        return True
    gorunen, ekranda = kat(c.get("gorunen")), kat(c.get("hucre") or c.get("ham"))
    return bool(gorunen) and gorunen in ekranda


def _kademe_tutuyor(adim: Adim, c: dict[str, Any]) -> bool:
    """İkinci yoldan denetim: yardımcının seçtiğini söylediği kayıt, seçildiği kademenin desenine gerçekten uyuyor mu (yazısı ya da kodu)."""
    ara = adim.arg.get("ara") or []
    sira = int(c.get("kademe", 0))
    if not 0 <= sira < len(ara):
        return False
    deger = {"gorunen": c.get("gorunen"), "deger": c.get("secilen")}.get(ara[sira].get("nerede"))
    return True if deger is None else re.search(ara[sira]["duzen"], kat(deger)) is not None


def karar(adim: Adim, c: dict[str, Any]) -> tuple[str, str, str]:
    """Yardımcının cevabından adımın sonucu: (durum, neden, portalda görünen değer)."""
    salt_okur = adim.komut in _SALT_OKUR or bool(adim.arg.get("yalnizOku"))
    if not c.get("tamam"):
        return ("kontrol" if salt_okur else "yapilamadi"), str(c.get("kod") or "bilinmiyor"), ""
    okunan, gorunen, olcut = str(c.get("okunan", "")), str(c.get("gorunen", "")), adim.olcut
    durum, neden, gosterilen = "tamam", "", gorunen or okunan
    if olcut == "metin":
        if okunan.strip() != adim.beklenen.strip():  # yalnız harf büyüklüğü farkı (portal büyük harfe çeviriyor): içerik aynı, insan baksın
            durum, neden = ("kontrol", "harf_farki") if kat(okunan) == kat(adim.beklenen) else ("uyusmuyor", "")
    elif olcut == "sayi":
        beklenen, bulunan = _sayi(adim.beklenen), _sayi(okunan)
        if bulunan != beklenen or beklenen is None:
            secimle = "gorunen" in c and _secim_tutarli(c) and _sayi(gorunen) == beklenen and beklenen is not None
            durum = "tamam" if secimle else "uyusmuyor"
    elif olcut == "tarih":
        gosterilen = _tarih(okunan)
        durum = "tamam" if gosterilen == adim.beklenen else "uyusmuyor"
    elif olcut in ("gorunen", "onek", "kod"):  # listeden seçim: alan seçilen kaydı tutuyor mu + kayıt kademenin desenine uyuyor mu
        if not (_secim_tutarli(c) and _kademe_tutuyor(adim, c)):
            durum = "uyusmuyor"
        elif adim.arg["ara"][int(c.get("kademe", 0))].get("zayif"):
            durum, neden = "kontrol", "kodsuz_secim"
    elif olcut == "bos":
        durum = "tamam" if okunan.strip() == "" else "uyusmuyor"
    elif olcut == "bir":
        sayi = int(c.get("sayi", 0))
        if sayi == 1:
            durum, neden = "tamam", ""
        elif sayi == 0:
            durum, neden = "uyusmuyor", "listede_gorulmedi"
        else:
            durum, neden = "uyusmuyor", "listede_birden_cok"
        gosterilen = ""
    elif olcut == "try":
        metin = kat(f"{okunan} {c.get('ham', '')}")
        durum, neden = ("tamam", "") if _TRY.search(metin) else (("kontrol", "bos") if not metin else ("uyusmuyor", ""))
        gosterilen = str(c.get("ham") or okunan)
    elif olcut == "desen":  # yalnız okunan alan (T-224 senaryonun son denetimi): ekranda yazan ya da saklanan değer desene uyuyor mu
        desen = str(adim.arg.get("desen") or "^$")
        uyar = any(re.search(desen, kat(m)) for m in (c.get("ham"), okunan) if str(m or "").strip())
        durum, gosterilen = ("tamam" if uyar else "uyusmuyor"), str(c.get("ham") or okunan)
    if durum == "tamam" and c.get("gecersiz"):
        durum, neden = "uyusmuyor", "gecersiz"
    if durum == "uyusmuyor" and c.get("kapali") and not neden:  # alan portalda kilitli: yazılamadı ve değeri isteneni tutmuyor
        neden = "alan_kapali"
    if durum == "tamam" and c.get("zayif"):
        durum, neden = "kontrol", "zayif_kanit"
    return durum, neden, gosterilen


def genel_sonuc(adimlar: list[AdimSonucu]) -> str:
    """Bütün adımlardan formun sonucu: eksik (yapılamayan / uyuşmayan var) · kontrol (insanın bakacağı var) · tamam."""
    if any(a.durum in ("yapilamadi", "uyusmuyor") for a in adimlar):
        return "eksik"
    if any(a.durum == "kontrol" or (a.durum == "atlandi" and a.neden == "ayar_yok") for a in adimlar):
        return "kontrol"
    return "tamam"


def _ayikla(ayrinti: object) -> dict[str, Any]:
    return {k: v for k, v in ayrinti.items() if k in _AYRINTI} if isinstance(ayrinti, dict) else {}


def doldur(yurutucu: Yurutucu, form: dict[str, Any], bugun: date, bildir: Callable[[AdimSonucu], None] | None = None,
           saat: Callable[[], float] = time.monotonic) -> Sonuc:
    """Açık ve BOŞ forma hazırlanan değerleri yazar. Dönen sonuç her adımı taşır; `bildir` her adım bitince çağrılır (canlı ilerleme)."""
    bitenler: list[AdimSonucu] = []
    kayitlar: dict[int, object] = {}  # satır no → portalın o satır için açtığı kaydın kimliği
    kullanilan: dict[int, set[int]] = {}  # satır no → o satırda yazılmış sütunlar (aynı sütuna ikinci adım yazamaz)
    iade_kaydi: object = None  # iade edilen fatura tabloya satır olarak eklendiyse o satırın kaydı (iade_satiri.js `yol: satir`)
    baslangic = saat()

    def calistir(ad: str, arg: dict[str, Any], sure: float = 30.0) -> dict[str, Any]:
        if saat() - baslangic > EN_UZUN_SURE:
            raise Durduruldu("sure_doldu")
        try:
            cevap = yurutucu.komut(ad, arg, sure)
        except CdpHatasi as hata:
            raise Durduruldu(hata.kod, {"metin": hata.mesaj[:300]}) from None
        if not cevap.get("tamam") and cevap.get("kod") in ("pencere", "ext_yok"):
            raise Durduruldu(str(cevap["kod"]), _ayikla(cevap.get("ayrinti")))
        return cevap

    def sakinles() -> None:
        cevap = calistir("sakin", {"sure": 20000, "form": tarif.FORM_KIMLIGI}, 30.0)
        if cevap.get("pencere"):
            raise Durduruldu("pencere", dict(cevap["pencere"]))

    try:
        durum = calistir("durum", {"bosOlmali": list(tarif.BOS_OLMALI), "izgara": tarif.IZGARA, "form": tarif.FORM_KIMLIGI})
        if durum.get("pencere"):
            raise Durduruldu("pencere", dict(durum["pencere"]))
        if durum.get("dolu") or int(durum.get("satir") or 0) > 0:
            raise Durduruldu("form_dolu")
        sakinles()
        for adim in tarif.adimlar(form, bugun):
            sonuc = AdimSonucu(adim.kod, adim.grup, adim.satir, "atlandi", adim.atla, adim.beklenen)
            if not adim.atla:
                arg = dict(adim.arg)
                if adim.komut == "hucre":
                    if adim.satir not in kayitlar:
                        sonuc.durum, sonuc.neden = ("kontrol" if arg.get("yalnizOku") else "yapilamadi"), "satir_yok"
                        bitenler.append(sonuc)
                        if bildir:
                            bildir(sonuc)
                        continue
                    arg["kayit"] = kayitlar[adim.satir]
                elif adim.komut in _IADE_KOMUTLARI:
                    arg["kayit"] = iade_kaydi
                yazar = adim.komut in ("hucre", "iade_yaz") and not arg.get("yalnizOku") and arg.get("kayit") is not None
                anahtar = _IADE_SATIRI if adim.komut == "iade_yaz" else adim.satir
                if yazar:
                    arg["kullanilan"] = sorted(kullanilan.get(anahtar, ()))
                cevap = calistir(adim.komut, arg)
                if adim.komut == "satir_ekle" and cevap.get("tamam"):
                    kayitlar[adim.satir] = cevap.get("kayit")
                if adim.komut == "iade_ac" and cevap.get("tamam"):
                    iade_kaydi = cevap.get("kayit")
                if yazar and cevap.get("tamam") and isinstance(cevap.get("sira"), int):
                    kullanilan.setdefault(anahtar, set()).add(cevap["sira"])
                sonuc.durum, sonuc.neden, sonuc.okunan = karar(adim, cevap)
                sonuc.ayrinti = _ayikla(cevap if cevap.get("tamam") else cevap.get("ayrinti"))
            bitenler.append(sonuc)
            if bildir:
                bildir(sonuc)
            if adim.sakin and sonuc.durum != "atlandi":
                sakinles()
    except Durduruldu as durdu:
        return Sonuc("durdu", bitenler, durdu.kod, durdu.ayrinti)
    return Sonuc(genel_sonuc(bitenler), bitenler)
