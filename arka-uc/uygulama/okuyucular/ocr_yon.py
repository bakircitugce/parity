"""
Görüntüden okumada YÖN TESPİTİ (T-117) — ocr.py'nin yardımcısı. 🔴 Gerçek VakıfBank taramaları (25.05 ve 01.06.2026, 13 sayfa) 180° ters
geliyor; Tesseract ters sayfayı okuyup anlamsız harf yığını üretir ve her sözcüğe düşük güven verir. Düz okumanın ortalama sözcük güveni
eşiğin altındaysa yön Tesseract OSD (psm 0, "Rotate: N") ile bulunur, görüntü döndürülür, sayfa yeniden okunur; yeni okuma daha güvenliyse
o kalır — döndürülmüş görüntüyle birlikte, okuyucular hücreyi aynı koordinatlarda yeniden okusun. Dik belgede OSD hiç çalışmaz (ek
maliyet yok). OSD çalışamazsa (osd dil dosyası yok) ya da döndürme okumayı düzeltmezse düz okuma kalır, günlüğe uyarı yazılır — sessiz
değil; döndürülen her sayfa da günlükte (kaç kez devreye girdiği ölçülebilir).

Ölçüm (02.10.2026, 3+ karakterlik sözcüklerin ortalama Tesseract güveni): dik sayfalarda 87–94 (gerçek Akbank 07.05, gerçek Ziraat
taramaları, fikstürler), ters taranmış gerçek VakıfBank sayfalarında 17–28; eşik ikisinin ortasında. 🔴 Sözcük biçimine bakan ölçüt
(harf+rakam karışık, temiz sözcük oranı) ters sayfayı ayırmıyordu: ters yazı da "SURU", "JEYEYN" gibi yalnız harften sözcükler üretiyor
(temiz oran ters sayfada %42–59, dik sayfada %54–89 — iç içe). OCR çağrıları parametre olarak gelir (ocr.py verir): döngüsel içe
aktarma yok, test kolay.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from .tablo import OkumaHatasi

if TYPE_CHECKING:
    from .ocr import OcrSatir

_logger = logging.getLogger("parity.okuma")
SUPHE_GUVENI = 50.0  # ortalama sözcük güveni bunun altındaysa yazı muhtemelen ters/yan
_EN_AZ_SOZCUK = 8  # bundan az sözcüklü (boş ya da neredeyse boş) sayfada ölçüm anlamsız: OSD çalışmaz, sayfa olduğu gibi kalır


def ortalama_guven(satirlar: list[OcrSatir]) -> float | None:
    """3+ karakterlik sözcüklerin ortalama Tesseract güveni (0–100); yeterli sözcük yoksa None."""
    guvenler = [w.guven for s in satirlar for w in s.sozcukler if len(w.metin) >= 3]
    return sum(guvenler) / len(guvenler) if len(guvenler) >= _EN_AZ_SOZCUK else None


def yon_acisi(osd_ciktisi: str) -> int:
    """Tesseract OSD çıktısındaki 'Rotate: N' — sayfayı dik okumak için SAAT YÖNÜNDE döndürülecek açı (0/90/180/270); yoksa 0."""
    e = re.search(r"Rotate:\s*(\d+)", osd_ciktisi)
    return int(e.group(1)) % 360 if e else 0


def yonu_duzelt(resim, satirlar: list[OcrSatir], sayfa_no: int,  # type: ignore[no-untyped-def]
                sayfayi_oku: Callable[[object, int], list[OcrSatir]], osd: Callable[[object], str]):
    """(görüntü, satırlar): düz okuma şüpheliyse yön bulunur, görüntü döndürülür ve `sayfayi_oku` ile yeniden okunur; yeni okuma daha
    güvenliyse döndürülmüş görüntü ve onun satırları döner, değilse düz okuma. `osd(resim)` Tesseract OSD metnini verir."""
    guven = ortalama_guven(satirlar)
    if guven is None or guven >= SUPHE_GUVENI:
        return resim, satirlar
    try:
        aci = yon_acisi(osd(resim))
    except OkumaHatasi as hata:
        _logger.warning("görüntüden okuma: sayfa %d şüpheli (güven %.0f) ama yön tespiti çalışmadı: %s", sayfa_no, guven, hata)
        return resim, satirlar
    if aci == 0:
        return resim, satirlar
    # 🔴 Tesseract'ın 'Rotate' açısı saat yönüdür, PIL rotate saat yönünün tersine döndürür: açı eksiyle verilir (90/270'te fark eder,
    # 180'de etmez; fikstür 90° döndürülüp ölçüldü — 02.10.2026)
    donuk = resim.rotate(-aci, expand=True)
    yeni = sayfayi_oku(donuk, sayfa_no)
    yeni_guven = ortalama_guven(yeni)
    if yeni_guven is None or yeni_guven <= guven:
        _logger.warning("görüntüden okuma: sayfa %d %d° döndürüldü ama okuma düzelmedi (güven %.0f → %s); düz okuma kaldı",
                        sayfa_no, aci, guven, "yok" if yeni_guven is None else f"{yeni_guven:.0f}")
        return resim, satirlar
    _logger.info("görüntüden okuma: sayfa %d %d° döndürüldü (güven %.0f → %.0f)", sayfa_no, aci, guven, yeni_guven)
    return donuk, yeni
