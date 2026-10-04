"""
Gün klasörü (T-135) — Tuğçe'nin düzeni: <kök>/ggaayyyy/EKSTRELER (bankaların e-postaları) ve MAILLER (kendi yazışmaları; belge değil —
boş açılır). Kök: ekranda seçilen yer (T-135 eki, kok.py; ilk kullanımda sorulur, kalıcı), seçilmediyse GUN_KLASORU_KOKU (masaüstü
paketinde veri kökünün altı; baslat.pyw verir — ekrandaki sorunun önerisi de odur).

- Aynı düzeni elle klasör yükleme (T-98) ve toplu yükleme (T-127) de tanır: bu klasör istenirse elle de bırakılabilir.
- E-postanın dosya adı kararlı: <alınma ggaayyyy_SSDD>_<gönderenin alan adı>_<kimliğin özeti>.<msg|eml> — aynı e-posta her seferinde
  aynı adı alır. Konu dosya adına girmez (hesap no, şirket adı taşıyabilir); alan adı bankanın kurum adresidir.
- Tekrar güvenli: dosya varsa üstüne yazılmaz. Yazma önce gizli geçici dosyaya (".ad"), bitince yerine taşınır: yarım dosya
  EKSTRELER'de kalmaz; çökmede kalan geçici dosyayı klasör yüklemesi gizli dosya diye atlar (T-98).
- Klasör açılamazsa (kök yok, izin yok, disk dolu) gun_klasoru_yazilamadi; yol günlüğe yazılmaz (kişinin kullanıcı adını taşır).
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .kaynak import GUN_KLASORU_YAZILAMADI, POSTA_KAYDEDILEMEDI, PostaBaglantisi, PostaHatasi, PostaOgesi
from .secim import alan_adi

gunluk = logging.getLogger("parity.sabah")
EKSTRELER, MAILLER = "EKSTRELER", "MAILLER"


@dataclass(frozen=True)
class GunKlasoru:
    kok: Path  # <kök>/ggaayyyy
    ekstreler: Path
    mailler: Path


def klasor_adi(tarih: date) -> str:
    """Tuğçe'nin gün klasörü adı: 03.10.2026 → "03102026"."""
    return tarih.strftime("%d%m%Y")


def ac(kok: str, tarih: date) -> GunKlasoru:
    """Günün klasörünü EKSTRELER ve MAILLER'iyle açar (varsa dokunmaz)."""
    if not kok.strip():
        raise PostaHatasi(GUN_KLASORU_YAZILAMADI, "GUN_KLASORU_KOKU tanımlı değil")
    gun = Path(kok) / klasor_adi(tarih)
    try:
        for alt in (EKSTRELER, MAILLER):
            (gun / alt).mkdir(parents=True, exist_ok=True)
    except OSError as hata:
        raise PostaHatasi(GUN_KLASORU_YAZILAMADI, f"gün klasörü açılamadı ({type(hata).__name__})") from None
    return GunKlasoru(gun, gun / EKSTRELER, gun / MAILLER)


def dosya_adi(oge: PostaOgesi) -> str:
    """Kararlı ad (bkz. dosya başı): "03102026_0812_bilgi.banka.com.tr_3fa9c1d2e4.msg"."""
    alan = re.sub(r"[^a-z0-9.-]", "_", alan_adi(oge.gonderen)).strip("._") or "gonderen"
    ozet = hashlib.sha256(oge.anahtar.encode("utf-8")).hexdigest()[:10]
    return f"{oge.alindi:%d%m%Y_%H%M}_{alan[:60]}_{ozet}.{oge.uzanti}"


def kaydet(baglanti: PostaBaglantisi, oge: PostaOgesi, klasor: Path) -> tuple[Path, bool]:
    """E-postayı klasöre yazar; aynı adla dosya varsa dokunmaz. (yol, bu çağrıda yazıldı mı). Olmazsa PostaHatasi (kaynağın kodu)."""
    yol = klasor / dosya_adi(oge)
    if yol.exists():
        return yol, False
    gecici = yol.with_name("." + yol.name)
    try:
        baglanti.kaydet(oge, gecici)
        os.replace(gecici, yol)
    except OSError as hata:
        sil(gecici)
        raise PostaHatasi(POSTA_KAYDEDILEMEDI, f"e-posta gün klasörüne kaydedilemedi ({type(hata).__name__})") from None
    except BaseException:
        sil(gecici)
        raise
    return yol, True


def sil(yol: Path) -> None:
    """Bu turda yazılmış ama gerekmediği anlaşılan (ya da yarım kalan geçici) dosyayı siler; silinemezse günlüğe yazar."""
    try:
        yol.unlink(missing_ok=True)
    except OSError as hata:
        gunluk.warning("sabah: gün klasöründen bir dosya silinemedi (%s)", type(hata).__name__)
