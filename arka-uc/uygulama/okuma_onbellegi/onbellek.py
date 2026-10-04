"""
Önbellekli saf okuma (T-58) — bir isteğin belgeleri için: kayıt varsa ve damgası tutuyorsa ondan, yoksa belge okunur ve saklanır.

- `hazirla(bag, icerikler)`: kayıtlar tek sorguda yüklenir, damga bir kez hesaplanır. `oku(icerik, ad)`: o belgenin saf okuması.
- `tespit(bag, icerik, ad)`: yüklemedeki tür tespiti (dosyalar.dosya_al, eposta_alma) aynı kayıttan: aynı belge yeniden yüklenince
  (gün sıfırlanıp klasör yeniden yüklenince) görüntüden yeniden okunmaz; ilk yüklemede okunan sonuç günün okumasına da hazır kalır.
- Anahtar içeriğin kendisinden hesaplanır (SHA-256; dosya tablosundaki özete güvenilmez — okunan bayt neyse anahtar odur).
- 🔴 Yanlış ya da eskimiş sonuç dönmez: damgası farklı (okuyucu, araç, kitaplık değişti), çözülemeyen ya da biçimi bozuk kayıt
  kullanılmaz — belge yeniden okunur, kayıt üstüne yazılır, günlüğe uyarı düşer.
- Saklanmayan okuma (o istekte kullanılır, bir sonraki okuma yeniden dener): okuma sırasında görüntüden okuma aracı hata verdiyse
  (okuyucular/ocr_araci.py — geçici bir hata okuyucu tarafından yutulmuş olabilir), okuyucu çöktüyse, dosya hiç açılamadıysa
  ("dosya" kodu; saf.saklanabilir_mi), kayıt biçimi bir değeri tanımadıysa ya da kayıt çözülünce aynı nesne çıkmadıysa.
- Önbellek bir isteği hiçbir nedenle düşürmez: kayıt çözülemez, damga hesaplanamaz ya da tablo okunamazsa belge önbelleksiz okunur.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable

import psycopg

from ..dosya_turu import Tespit, uzanti_uyarilari
from ..okuyucular import ocr_araci
from . import depo
from .damga import damga as damga_hesapla
from .kodlama import coz, kodla
from .saf import SafOkuma, saf_oku, saklanabilir_mi

_logger = logging.getLogger("parity.okuma_onbellegi")


def _ozet(icerik: bytes) -> str:
    return hashlib.sha256(icerik).hexdigest()


class Onbellek:
    """Bir isteğin okuma önbelleği (aynı veritabanı işleminde). `damga` None: damga hesaplanamadı, önbellek bu istekte kullanılmaz."""

    def __init__(self, bag: psycopg.Connection, kayitlar: dict[str, tuple[str, str]], damga: str | None) -> None:
        self._bag, self._kayitlar, self._damga = bag, kayitlar, damga

    def oku(self, icerik: bytes, ad: str = "") -> SafOkuma:
        """Belgenin saf okuması: geçerli kayıttan ya da belge okunarak (dosya başı). `ad` yalnız günlük içindir."""
        if self._damga is None:
            return saf_oku(icerik, ad)
        ozet = _ozet(icerik)
        kayit = self._kayitlar.get(ozet)
        if kayit is not None:
            kayitli_damga, metin = kayit
            if kayitli_damga == self._damga:
                try:
                    return coz(metin)
                except Exception as hata:  # noqa: BLE001 — kayıt hiçbir nedenle sayfayı düşürmez (BozukKayit ya da beklenmeyen)
                    _logger.warning("okuma önbelleği: %s… kaydı bozuk (%s: %s); belge yeniden okunuyor", ozet[:12], type(hata).__name__, hata)
            else:
                _logger.warning("okuma önbelleği: %s… kaydı eski sürümden; belge yeniden okunuyor", ozet[:12])
        once = ocr_araci.sayac()
        saf = saf_oku(icerik, ad)
        if ocr_araci.sayac() != once:
            _logger.warning("okuma önbelleği: %s… okunurken görüntüden okuma aracı hata verdi; sonuç saklanmadı", ozet[:12])
        elif saklanabilir_mi(saf):
            self._sakla(ozet, saf)
        return saf

    def _sakla(self, ozet: str, saf: SafOkuma) -> None:
        assert self._damga is not None
        try:
            metin = kodla(saf)
            ayni = coz(metin) == saf and kodla(coz(metin)) == metin  # çözülünce birebir aynısı mı (yazım dahil)
        except Exception as hata:  # noqa: BLE001 — DesteklenmeyenDeger, BozukKayit ya da beklenmeyen: saklanmaz, okuma sürer
            _logger.warning("okuma önbelleği: %s… kayıt biçimine çevrilemedi (%s: %s); saklanmadı", ozet[:12], type(hata).__name__, hata)
            return
        if not ayni:
            _logger.warning("okuma önbelleği: %s… kayıt çözülünce aynı sonuç çıkmadı; saklanmadı", ozet[:12])
            return
        if depo.kaydi_yaz(self._bag, ozet, self._damga, metin):
            self._kayitlar[ozet] = (self._damga, metin)


def hazirla(bag: psycopg.Connection, icerikler: Iterable[bytes]) -> Onbellek:
    """İsteğin belgeleri için önbellek: kayıtlar tek sorguda yüklenir, damga bir kez hesaplanır. Damga hesaplanamazsa (ör. dil dosyası
    o an değiştiriliyor) önbellek bu istekte kullanılmaz: belgeler okunur, hiçbir şey saklanmaz (fail-safe, günlüğe uyarı)."""
    try:
        damga = damga_hesapla()
    except Exception as hata:  # noqa: BLE001 — önbellek bir isteği hiçbir nedenle düşürmez
        _logger.warning("okuma önbelleği: sürüm damgası hesaplanamadı (%s); bu istekte önbellek kullanılmıyor", type(hata).__name__)
        return Onbellek(bag, {}, None)
    return Onbellek(bag, depo.kayitlari_oku(bag, sorted({_ozet(i) for i in icerikler})), damga)


def tespit(bag: psycopg.Connection, icerik: bytes, ad: str) -> Tespit:
    """Yüklenen dosyanın türü (dosya_turu.tespit_et ile aynı sonuç): biçim ve tür saf okumadan, uzantı uyarısı addan (her seferinde)."""
    saf = hazirla(bag, [icerik]).oku(icerik, ad)
    return Tespit(saf.bicim, saf.tur, uzanti_uyarilari(ad, saf.bicim))
