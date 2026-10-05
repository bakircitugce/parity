"""
Gün klasörünün yerini Windows'un klasör seçme penceresiyle seçtirme (T-162; ürün sahibi 05.10.2026: "yolu klasör seçerek de verebilmeliyiz,
şu an elle yazıyoruz") — ekrandaki "Klasör seç…" düğmesi POST /api/sabah/klasor/sec ister (durum_api.py); sunucu pencereyi açar, seçilen
klasörün tam yolunu döner; ekran onu yol alanına yazar. KAYDETMEK yine kişinin işidir: "Kaydet ve başla" / "Kaydet" → PUT /api/sabah/klasor
(kok.py dener ve kalıcı yapar, denetim kaydı orada). Bu uç hiçbir şey kaydetmez, veriye dokunmaz.

- Neden sunucu açar: tarayıcı güvenlik gereği seçilen klasörün TAM yolunu sayfaya vermez (klasör seçicisi yalnız göreli adlar verir).
  Masaüstü paketinde sunucu kişinin kendi bilgisayarında (127.0.0.1) çalışır: pencere onun ekranında açılır.
- Yalnız ayar KLASOR_SECICI açıkken: kurulumun tohumu açar (kurulum.json klasor_secici → baslat.pyw OZELLIK_ORTAMI; kural 8: yeni
  özellik kapalı başlar). Kutuda (Linux kabı) açılmaz: ekran yok, pencere kimseye görünmezdi. Kapalıyken uç 404 (oturumdan önce —
  durum_api.secici_acik) ve oturum gövdesinde işaret yok (sabah/ayar.py): ekranda düğme görünmez.
- Pencere AYRI bir süreçte açılır (sunucunun kendi Python'u + tkinter askdirectory): sunucunun iş parçacıklarında Tk çalıştırılmaz (Tk tek
  iş parçacığı ister, sunucu çok iş parçacıklı). Konsol penceresi açılmaz (CREATE_NO_WINDOW); pencere en üstte açılır. Başlığı Windows
  kendi dilinde yazar ("Klasör Seç" / "Select Folder"): sabit Türkçe başlık İngilizce ekranda yanlış olurdu. Seçilen yol UTF-8
  baytlarıyla geçer (Windows'un konsol kodlaması "Masaüstü" gibi adları bozardı). Parity kapanırken sunucunun süreç ağacı kapatılır:
  açık kalmış pencere de kapanır (baslat.pyw Sunucu.durdur).
- Aynı anda tek pencere: ikinci istek 409 klasor_secici_acik (iki pencere üst üste açılmasın).
- Vazgeçilirse yol None (ekran alanı değiştirmez). Pencere açılamaz ya da PENCERE_SURESI içinde kapanmazsa 503 klasor_secilemedi; günlüğe
  nedeni (hatanın TÜRÜ) yazılır, yol ve hata iletisi yazılmaz (kişinin kullanıcı adını taşıyabilir — gun_klasoru.py kuralı). Başlangıç
  yolunda NUL karakteri varsa 422 gun_klasoru_yolu_gecersiz (alt süreç bunu reddederdi: 500 olurdu). Ekran isteği PENCERE_SURESI'nden
  biraz uzun bekler (arayuz/src/api/sabah.ts KLASOR_SECIMI_ZAMAN_ASIMI_MS): süre dolunca bu 503 tarayıcının kesmesinden önce gelir.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from typing import Any

from ..hatalar import UygulamaHatasi

gunluk = logging.getLogger("parity.sabah")
PENCERE_SURESI = 600  # sn: kişi pencereyi açık bırakıp giderse istek sonsuza dek beklemesin (ekran 615 sn bekler: api/sabah.ts)
_KILIT = threading.Lock()

# Ayrı süreçte çalışan betik: argv[1] başlangıç klasörü (boş olabilir); çıktı seçilen yol (UTF-8) ya da boş. Başlık verilmez (dosya başı).
BETIK = (
    "import sys, tkinter\n"
    "from tkinter import filedialog\n"
    "kok = tkinter.Tk()\n"
    "kok.withdraw()\n"
    "kok.attributes('-topmost', True)\n"
    "kok.update()\n"
    "yol = filedialog.askdirectory(parent=kok, initialdir=sys.argv[1] or None, mustexist=True)\n"
    "kok.destroy()\n"
    "sys.stdout.buffer.write((yol or '').encode('utf-8'))\n"
)

Calistirici = Callable[..., Any]  # subprocess.run imzası; testler sahtesini verir
_HATA_TURU = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception))\b")


def _hata_turu(stderr: bytes | None) -> str:
    """Alt sürecin son hata satırının yalnız TÜRÜ (ör. _tkinter.TclError); ileti yazılmaz (yol / kullanıcı adı taşıyabilir)."""
    for satir in reversed((stderr or b"").decode("utf-8", errors="replace").splitlines()):
        eslesme = _HATA_TURU.match(satir.strip())
        if eslesme:
            return eslesme.group(1)
    return "?"


def sec(baslangic: str, calistir: Calistirici = subprocess.run) -> str | None:
    """Pencereyi açar, kişinin seçtiği klasörün tam yolunu döner; vazgeçilirse None. Hatalar dosya başındaki kodlarla."""
    if "\x00" in baslangic:
        raise UygulamaHatasi(422, "gun_klasoru_yolu_gecersiz", "Başlangıç yolunda geçersiz karakter var")
    if not _KILIT.acquire(blocking=False):
        raise UygulamaHatasi(409, "klasor_secici_acik", "Klasör seçme penceresi zaten açık")
    try:
        try:
            sonuc = calistir([sys.executable, "-c", BETIK, baslangic.strip()], capture_output=True, timeout=PENCERE_SURESI,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            gunluk.warning("klasör seçme penceresi %s sn içinde kapanmadı", PENCERE_SURESI)
            raise UygulamaHatasi(503, "klasor_secilemedi", "Klasör seçme penceresi zaman aşımına uğradı") from None
        except OSError as hata:
            gunluk.warning("klasör seçme penceresi açılamadı (%s)", type(hata).__name__)
            raise UygulamaHatasi(503, "klasor_secilemedi", "Klasör seçme penceresi açılamadı") from None
        if sonuc.returncode != 0:
            gunluk.warning("klasör seçme penceresi hatayla kapandı (çıkış kodu %s, %s)", sonuc.returncode, _hata_turu(sonuc.stderr))
            raise UygulamaHatasi(503, "klasor_secilemedi", "Klasör seçme penceresi açılamadı")
        yol = (sonuc.stdout or b"").decode("utf-8", errors="replace").strip()
        return os.path.normpath(yol) if yol else None  # tkinter "C:/Users/…" verir; Windows'ta ters bölüye çevrilir
    finally:
        _KILIT.release()
