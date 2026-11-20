"""
Canlı ilerleme (T-59) — uzun süren işlerde (günün dosyalarının okunması, çalıştırma) sunucunun o an hangi adımda olduğu.

- Süreç içi, kilitli sözlük; anahtar günün şirketi + tarihi. Veritabanına yazılmaz; kutu yeniden başlayınca silinir.
- İş başlarken `basla`, her adımda `adim`, biterken `bitir`. Kayıt bittikten sonra da kalır (bitti=True): geç gelen son
  yoklama "tamamlandı"yı görür; yeni iş başlayınca üstüne yazılır. Adım için açık kayıt yoksa "okuma" işi kendiliğinden
  açılır (gunu_oku başka yollardan da çağrılır).
- Ekran GET /api/gunler/{tarih}/ilerleme ile yoklar. Yalnız gösterim içindir: hiçbir karar, sonuç ya da kayıt buna dayanmaz;
  ekran sunucunun söylediğinden fazlasını göstermez (uydurma ilerleme çubuğu yok).

Adımlar (sırayla): dosya_okunuyor (dosya, sira, toplam) → hesaplar_baglaniyor → dogrulaniyor (ekstre) →
[yalnız çalıştırmada] karsilastiriliyor (hesap) → kaydediliyor → tamamlandi.
Sabah tek tuş (T-135, iş "sabah"): posta_cekiliyor → posta_kaydediliyor (sira, toplam) → posta_yukleniyor (sira, toplam); sonra
karşılaştırma kendi işini ("calistirma") açar — ekran bunu sabahın son adımı sayar (arayuz gun/sabahIlerleme.ts). Değerlerde e-posta
adresi, konu ya da dosya adı YOK: yalnız sayılar (gizlilik).
T-206: talimat klasörü tanımlıysa yüklemeden sonra talimatlar_aliniyor (sira, toplam: klasörden okunan talimat dosyası); bu adım sürerken
günün okuması (dosya_okunuyor …) da "sabah" işinin içinde geçer — ekran onları talimat adımının parçası sayar (sabahIlerleme.ts).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from .mutabakat.gun import Gun

ISLER = ("okuma", "calistirma", "sabah")
ADIMLAR = ("dosya_okunuyor", "hesaplar_baglaniyor", "dogrulaniyor", "karsilastiriliyor", "kaydediliyor", "tamamlandi",
           "posta_cekiliyor", "posta_kaydediliyor", "posta_yukleniyor", "talimatlar_aliniyor")


@dataclass
class Kayit:
    is_: str
    adim: str = ""
    degerler: dict[str, object] = field(default_factory=dict)
    baslangic: float = field(default_factory=time.monotonic)
    guncellendi: float = field(default_factory=time.monotonic)
    bitti: bool = False
    gecen: list[str] = field(default_factory=list)  # geçilen adım kodları, sırayla, tekrarsız (ekran tamamlananları işaretler)


_KAYITLAR: dict[tuple[int, str], Kayit] = {}
_KILIT = threading.Lock()


def _anahtar(gun: Gun) -> tuple[int, str]:
    return gun.sirket_id, gun.tarih.isoformat()


def basla(gun: Gun, is_: str) -> None:
    """Yeni iş: önceki kayıt (bitmiş ya da yarım) silinir."""
    if is_ not in ISLER:
        raise ValueError(f"bilinmeyen iş: {is_}")
    with _KILIT:
        _KAYITLAR[_anahtar(gun)] = Kayit(is_)


def adim(gun: Gun, kod: str, **degerler: object) -> None:
    """Sunucu şu an bu adımda. Açık kayıt yoksa 'okuma' işi olarak açılır."""
    if kod not in ADIMLAR:
        raise ValueError(f"bilinmeyen adım: {kod}")
    with _KILIT:
        kayit = _KAYITLAR.get(_anahtar(gun))
        if kayit is None or kayit.bitti:
            kayit = _KAYITLAR[_anahtar(gun)] = Kayit("okuma")
        kayit.adim = kod
        kayit.degerler = dict(degerler)
        kayit.guncellendi = time.monotonic()
        if not kayit.gecen or kayit.gecen[-1] != kod:
            kayit.gecen.append(kod)


def bitir(gun: Gun) -> None:
    """İş bitti: kayıt 'tamamlandi' adımıyla kalır (geç gelen yoklama görsün); yeni iş başlayınca silinir."""
    with _KILIT:
        kayit = _KAYITLAR.get(_anahtar(gun))
        if kayit is None:
            return
        kayit.adim = "tamamlandi"
        kayit.degerler = {}
        kayit.bitti = True
        kayit.guncellendi = time.monotonic()
        if kayit.gecen[-1:] != ["tamamlandi"]:
            kayit.gecen.append("tamamlandi")


def oku(gun: Gun) -> dict[str, object] | None:
    """Ekranın gördüğü hâl; kayıt yoksa None."""
    with _KILIT:
        kayit = _KAYITLAR.get(_anahtar(gun))
        if kayit is None:
            return None
        return {"is": kayit.is_, "adim": kayit.adim, "degerler": dict(kayit.degerler), "bitti": kayit.bitti,
                "gecen": list(kayit.gecen), "sure": round(time.monotonic() - kayit.baslangic, 1)}


def temizle() -> None:
    """Testler için: bütün kayıtlar silinir."""
    with _KILIT:
        _KAYITLAR.clear()
