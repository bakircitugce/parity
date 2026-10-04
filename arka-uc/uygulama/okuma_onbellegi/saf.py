"""
Belgenin saf okunuşu (T-58) — okuma önbelleğinin sakladığı şeyin TAMAMI: yalnız belgenin içeriğine bağlı okuma.

- Biçim (içerikten, dosya_turu.bicim_bul), belge türü (okuyucuların tanıma kuralları, dosya_turu.tur_bul) ve ekstre belgesinde
  okuyucunun sonucu: okunan ekstreler + okunamayan hesaplar (T-122) ya da okuyucunun hatası (kod, satır, okuyucunun cümlesi).
- 🔴 Önbelleğe GİRMEYENLER — her okumada yeniden yapılır (mutabakat/hazirlik.dosyayi_oku, mutabakat/okuma.gunu_oku), çünkü belgeden
  saf okuma değildir; güne, şirkete, dosya adına ya da hesap listesine bağlıdır:
  · dosya adına bağlı uzantı uyarısı (dosya_turu.uzanti_uyarilari);
  · T-Base raporu ve vadeli listesi (tarih kolonu yoksa günü dosya adından ya da yüklendiği günden alır; vadeli listesi bayrağa bağlı);
  · hareketsiz belgenin bakiyesi (önceki günün kapanışı ya da 0, T-118), dönem ve anlık belgenin güne çekilmesi (takvim, T-115);
  · hesap listesine bağlama (T-48) ve doğrulama (o anki geçmişe göre).
- Okuyucunun hatası KOD + DEĞER olarak taşınır: kod (başlığı iki dilde aciklama_uyari.OKUMA_HATASI'nda), satır; teknik hatada (T-102,
  okuyucular/teknik_hata.py) cümle değil KALIP + DEĞERLER — cümle her dönüşte kalıptan kurulur (`cumle`): kalıbın cümlesi değişince
  eski kayıt da yeni cümleyle görünür, önbellekte metin donmaz. Kalıpsız hatada (okuyucunun iş kuralı cümlesi: "satır 7: bakiye zinciri
  tutmuyor …") okuyucunun kendi cümlesi okuyucunun çıktısıdır, olduğu gibi taşınır; o cümleyi üreten kod değişince damga da değişir
  (damga.py: okuyucu kodunun özetleri), kayıt eskir. Günün okumasının kendi cümleleri ("belge türü tanınmadı", okuyucu çöktü) burada
  YOKTUR: hazirlik.py her seferinde koddan kurar.
- Okuyucu beklenmedik hatayla çökerse sonuç `cokme` taşır; istisna yığın iziyle günlüğe yazılır (sessiz değil). Önbellek bunu saklamaz.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

from ..dosya_turu import bicim_bul, tur_bul
from ..okuyucular import ekstre as ekstre_okuyucu
from ..okuyucular import teknik_hata
from ..okuyucular.ekstre import OkumaSonucu
from ..okuyucular.tablo import OkumaHatasi

_logger = logging.getLogger("parity.okuma")


@dataclass(frozen=True)
class OkuyucuHatasi:
    """Okuyucu belgeyi okuyamadı (OkumaHatasi): kodu, biliniyorsa belgedeki satırı ve cümlenin kaynağı — teknik hatada kalıp + değerler
    (`neden` boş), öteki hatada okuyucunun kendi cümlesi (`neden`)."""

    kod: str
    neden: str
    satir: int | None = None
    kalip: str = ""
    degerler: Mapping[str, object] = field(default_factory=dict, hash=False)

    def cumle(self) -> str:
        """Hatanın Türkçe cümlesi: kalıplıysa kalıptan bugünkü haliyle (teknik_hata.cumle), değilse okuyucunun cümlesi."""
        return teknik_hata.cumle(self.kalip, self.degerler) if self.kalip else self.neden


def _okuyucu_hatasi(hata: OkumaHatasi) -> OkuyucuHatasi:
    if hata.kalip:  # teknik hata: cümle saklanmaz, kalıp + değerler saklanır (dosya başı)
        return OkuyucuHatasi(hata.kod, "", hata.satir, hata.kalip, dict(hata.degerler))
    return OkuyucuHatasi(hata.kod, str(hata), hata.satir)


@dataclass(frozen=True)
class SafOkuma:
    """Belgenin içerikten okunuşu. `ekstre` ya da `hata` yalnız tür "ekstre" iken dolar; `cokme`: okuyucu beklenmedik hatayla çöktü."""

    bicim: str
    tur: str
    ekstre: OkumaSonucu | None = None
    hata: OkuyucuHatasi | None = None
    cokme: bool = False


def saf_oku(icerik: bytes, ad: str = "") -> SafOkuma:
    """Belgeyi içeriğinden okur (yazmaz, önbelleğe bakmaz). `ad` yalnız günlük satırı içindir: sonuç ada bağlı değildir."""
    bicim = bicim_bul(icerik)
    tur = tur_bul(icerik, bicim)
    if tur != "ekstre":
        return SafOkuma(bicim, tur)
    try:
        return SafOkuma(bicim, tur, ekstre=ekstre_okuyucu.okuma_sonucu(icerik, bicim))  # T-122: okunabilen + okunamayan hesaplar
    except OkumaHatasi as hata:
        return SafOkuma(bicim, tur, hata=_okuyucu_hatasi(hata))
    except Exception:  # noqa: BLE001 — okuyucu beklenmedik hatayla çöktü (gerçek Akbank belgesi, T-52): belge insana düşer, sunucu 500 vermez
        _logger.exception("okuyucu çöktü: %s (%s)", ad, tur)  # teknik ayrıntı (istisna ve yığın izi) yalnız günlükte
        return SafOkuma(bicim, tur, cokme=True)


def saklanabilir_mi(saf: SafOkuma) -> bool:
    """Önbelleğe yazılabilir mi? Çöken okuma ve "dosya" kodlu hata (bozuk dosya ya da çalışmayan araç: geçici olabilir — zaman aşımı,
    bellek —, yeniden okuması da ucuz) saklanmaz — bir sonraki okuma yeniden dener."""
    return not saf.cokme and not (saf.hata is not None and saf.hata.kod == "dosya")
