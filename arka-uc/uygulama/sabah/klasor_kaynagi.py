"""
Klasör posta kaynağı (T-135) — yerel bir klasördeki .msg / .eml dosyaları (POSTA_KAYNAGI=klasor, POSTA_KLASORU).

Neden: Tuğçe'nin betiği e-postaları zaten bir klasöre kaydediyorsa ilk gün Outlook'a hiç dokunmadan bu yol kullanılır; testler de akışı
bununla uçtan uca dener (kutu ve Linux'ta Outlook yok).
- Yalnız klasörün kendisi gezilir (alt klasörler değil). Office kilit dosyası (~$…) ve gizli dosya (. ile başlayan) atlanır. Uzantı
  .msg / .eml olanlara bakılır; biçim İÇERİKTEN doğrulanır (dosya_turu.bicim_bul — yükleme yoluyla aynı karar).
- Alınma zamanı e-postanın kendi zamanıdır (eposta.oku: gönderim, yoksa teslim; UTC) ve Türkiye saatine çevrilir (rapor/stil.py
  TURKIYE_SAATI: ekrandaki ve rapordaki yerel saatle aynı sabit fark). Zamanı olmayan e-posta pencereye konamaz: tahmin edilmez,
  okunamayan sayılır (ekranda söylenir, günlüğe yazılır). Dosyanın değişme zamanına bakılmaz (klasör kopyalanınca değişir).
- İleti kimliği e-postanın Message-ID'si; yedek kimlik içeriğin SHA-256'sı. Kaydetme baytları olduğu gibi kopyalar: elle yüklenen
  aynı dosyayla aynı özet (yükleme yolu aynı içeriği bir kez saklar).
- Klasör yoksa ya da klasör değilse posta_klasoru_yok; okunamayan dosya işi durdurmaz (sayılır).
"""

from __future__ import annotations

import hashlib
import logging
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..dosya_turu import bicim_bul
from ..okuyucular import eposta
from ..rapor.stil import TURKIYE_SAATI
from .kaynak import POSTA_KAYDEDILEMEDI, POSTA_KLASORU_YOK, POSTA_OKUNAMADI, Pencere, PostaHatasi, PostaOgesi, Toplanan

gunluk = logging.getLogger("parity.sabah")
UZANTILAR = (".msg", ".eml")


class KlasorBaglantisi:
    def __init__(self, kok: Path) -> None:
        self._kok = kok
        self._yollar: list[Path] = []  # PostaOgesi.sira → dosya

    def _adaylar(self) -> list[Path]:
        try:
            return sorted(p for p in self._kok.iterdir()
                          if p.is_file() and not p.name.startswith(("~$", ".")) and p.suffix.lower() in UZANTILAR)
        except OSError as hata:
            raise PostaHatasi(POSTA_OKUNAMADI, f"posta klasörü listelenemedi ({type(hata).__name__})") from None

    def epostalar(self, pencere: Pencere) -> Toplanan:
        toplanan = Toplanan()
        for yol in self._adaylar():
            try:
                icerik = yol.read_bytes()
                bicim = bicim_bul(icerik)
                if bicim not in ("msg", "eml"):
                    raise ValueError(f"e-posta değil (biçim {bicim})")
                posta = eposta.oku(icerik, bicim)
            except Exception as hata:  # noqa: BLE001 — bozuk / okunamayan dosya: sayılır, iş sürer (bkz. dosya başı)
                toplanan.okunamayan += 1
                gunluk.warning("sabah: posta klasöründe bir dosya okunamadı (%s)", type(hata).__name__)
                continue
            if posta.gonderim is None:
                toplanan.okunamayan += 1
                gunluk.warning("sabah: posta klasöründe zamanı olmayan bir e-posta atlandı (pencereye konamaz)")
                continue
            alindi = posta.gonderim.astimezone(TURKIYE_SAATI).replace(tzinfo=None, microsecond=0)
            if not pencere.icinde_mi(alindi):
                continue
            toplanan.ogeler.append(PostaOgesi(len(self._yollar), posta.gonderen_adres, posta.konu, alindi, posta.mesaj_kimligi,
                                              hashlib.sha256(icerik).hexdigest(), bicim))
            self._yollar.append(yol)
        return toplanan

    def kaydet(self, oge: PostaOgesi, yol: Path) -> None:
        """Dosyanın baytları olduğu gibi `yol`a."""
        try:
            shutil.copyfile(self._yollar[oge.sira], yol)
        except OSError as hata:
            raise PostaHatasi(POSTA_KAYDEDILEMEDI, f"e-posta gün klasörüne kaydedilemedi ({type(hata).__name__})") from None


class KlasorKaynagi:
    """POSTA_KAYNAGI=klasor."""

    tur = "klasor"

    def __init__(self, klasor: str) -> None:
        self.klasor = klasor

    @contextmanager
    def baglan(self) -> Iterator[KlasorBaglantisi]:
        kok = Path(self.klasor) if self.klasor.strip() else None
        if kok is None or not kok.is_dir():
            raise PostaHatasi(POSTA_KLASORU_YOK, "POSTA_KLASORU bulunamadı ya da klasör değil")
        yield KlasorBaglantisi(kok)
