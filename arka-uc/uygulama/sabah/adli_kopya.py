"""
Ekstrenin görünen adıyla kopyası gün klasöründe (T-188'in klasör yarısı; Tuğçe 01.11: "hem Excel'deki simgelerde hem de klasördeki
dosya adlarında") — ayar EKSTRE_ADI_KLASORDE, varsayılan KAPALI (AGENTS kural 8).

Sabah tek tuş günü karşılaştırdıktan sonra, standart Excel'e gömülen belgelerin (rapor/veri.gomulecek_dosyalar: karşılaştırmada
kullanılan ekstreler, görünen adıyla — Excel'deki simgeyle AYNI liste ve ad, rapor/ekstre_adi.py) kopyaları <gün klasörü>/EKSTRELER/ADLI
altına yazılır: "07102026 ZIRAAT 6001 TRY.pdf"; e-postayla gelen belgede e-postanın kendisi ("… .eml" / ".msg"). Bankaların e-postaları
(EKSTRELER'deki asıllar) ve adları DEĞİŞMEZ: sabah tek tuşun "aynı e-posta ikinci kez yazılmaz" koruması (gun_klasoru.dosya_adi) ve T-98
klasör bırakma düzeni bozulmaz; ADLI'daki kopya ikinci kez yüklense de aynı içerik tek dosyadır (dosyalar.dosya_al, ON CONFLICT ozet).
- Tekrar güvenli: aynı adlı dosya varsa dokunulmaz (ikinci basışta yeniden yazılmaz). Yazma gizli geçici dosyaya, bitince yerine
  (yarım dosya kalmaz; gun_klasoru.kaydet gibi).
- Yazılamazsa (izin, disk) sabah akışı DURMAZ: günlüğe uyarı (ad yazılmaz: IBAN son 4 taşır), gövdede "hata" sayısı — kopya kolaylıktır,
  kanıt veritabanındadır (kanıt paketi).
- Elle yükleme ve "Yeniden çalıştır" klasöre yazmaz: yalnız sabah tek tuş (Tuğçe elle yüklediğini kendisi adlandırıyor).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:
    from ..rapor.standart import GomulecekBelge

gunluk = logging.getLogger("parity.sabah")
ALT_KLASOR = "ADLI"


@dataclass(frozen=True)
class KopyaSayilari:
    yazildi: int
    atlandi: int  # aynı adla dosya zaten vardı
    hata: int

    def disari(self) -> dict[str, int]:
        return {"yazildi": self.yazildi, "atlandi": self.atlandi, "hata": self.hata}


def yaz(ekstreler: Path, belgeler: Sequence[GomulecekBelge]) -> KopyaSayilari:
    """Belgeleri görünen adlarıyla EKSTRELER/ADLI altına yazar; hiç istisna fırlatmaz (bkz. dosya başı)."""
    klasor = ekstreler / ALT_KLASOR
    try:
        klasor.mkdir(parents=True, exist_ok=True)
    except OSError as hata:
        gunluk.warning("sabah: adlı kopya klasörü açılamadı (%s)", type(hata).__name__)
        return KopyaSayilari(0, 0, len(belgeler))
    yazildi = atlandi = hatali = 0
    for belge in belgeler:
        yol = klasor / belge.ad
        if yol.exists():
            atlandi += 1
            continue
        gecici = yol.with_name("." + yol.name)
        try:
            gecici.write_bytes(belge.icerik)
            os.replace(gecici, yol)
            yazildi += 1
        except OSError as hata:
            gunluk.warning("sabah: adlı kopya yazılamadı (%s)", type(hata).__name__)
            hatali += 1
            try:
                gecici.unlink(missing_ok=True)
            except OSError:
                pass
    return KopyaSayilari(yazildi, atlandi, hatali)
