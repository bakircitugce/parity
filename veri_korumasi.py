"""
Veri klasörünün izinleri (T-165; ürün sahibi onayı 05.10.2026, üretim farkı taraması) — masaüstü başlatıcısının (baslat.pyw) parçası;
onun yanında durur, paketle.py kopyalar (BASLATICI_DOSYALARI).

Kural kurulum programınınkiyle aynı (masaustu/kurulum/VeriKorumasi.cs): devralma kapalı; yalnız bu kullanıcı, SYSTEM ve Yöneticiler tam
yetkili; alt klasör ve dosyalar bunu devralır. Gruplar adla değil SID ile: Türkçe Windows'ta "Administrators" "Yöneticiler"dir.
🔴 Neden: Tuğçe'nin kurulum yolunda (git clone + Parity.cmd) kurulum programı hiç çalışmaz; C:\\Parity izinlerini C:\\'den devralır ve
bilgisayardaki her kullanıcı veriyi (veritabanı, yedekler, ayar\\gizli.json şifreleri, sabahın e-postaları) okuyabilirdi. Temiz
başlangıç da yeni veri klasörünü varsayılan izinle açar.

- Her açılışta klasörün GERÇEK izni okunur (korumali_mi: tek çağrı, ağaç dolaşılmaz); korumalıysa dokunulmaz. T-165 incelemesi: önce
  "bir kez yapıldı" işareti tutuluyordu — kopyalanan veri klasörü (yeni bilgisayar, başka disk, yedekten geri yükleme) izinleri yeni
  yerden devralır ama işaret de gelirdi, koruma bir daha uygulanmazdı.
- Uygulama iki adım: icacls /reset (kök klasöre elle verilmiş başka izinler de gider; kurulum programı izin listesini baştan yazar),
  sonra /inheritance:r ve üç hesabın tam yetkisi. Araçlar System32'den tam yolla çağrılır: adla çağrılınca Windows önce çağıranın
  klasörüne (uygulama\\python) bakar.
- Hiçbir hata Parity'nin açılışını durdurmaz (kurulum programı gibi); neden, aracın kendi sözüyle günlüğe yazılır.
"""

from __future__ import annotations

import csv
import ctypes
import logging
import os
import subprocess
import sys
from pathlib import Path

KORUMA_HESAPLARI = ("S-1-5-18", "S-1-5-32-544")  # SYSTEM, Yöneticiler (bu kullanıcının SID'i whoami'den)
_SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, _SE_DACL_PROTECTED = 1, 4, 0x1000
PENCERESIZ = getattr(subprocess, "CREATE_NO_WINDOW", 0)
gunluk = logging.getLogger("parity.baslatici")  # başlatıcının günlüğü (baslat.pyw _gunlugu_kur)


def sistem_araci(ad: str) -> str:
    """Windows aracının System32'deki tam yolu."""
    return str(Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / ad)


def korumali_mi(klasor: Path) -> bool | None:
    """Klasörün izin listesi üstten devralmaya kapalı mı (SE_DACL_PROTECTED)? Kurulum programı ya da önceki açılış koruduysa evet.
    Okunamazsa (klasör yok, izin listesi olmayan disk) None."""
    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    advapi.GetNamedSecurityInfoW.argtypes = [ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p,
                                             ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetNamedSecurityInfoW.restype = ctypes.c_uint32
    advapi.GetSecurityDescriptorControl.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint16), ctypes.POINTER(ctypes.c_uint32)]
    advapi.GetSecurityDescriptorControl.restype = ctypes.c_int
    kernel.LocalFree.argtypes, kernel.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p
    dacl, tanim = ctypes.c_void_p(), ctypes.c_void_p()
    if advapi.GetNamedSecurityInfoW(str(klasor), _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None, ctypes.byref(dacl), None,
                                    ctypes.byref(tanim)) != 0:
        return None
    try:
        kontrol, surum = ctypes.c_uint16(), ctypes.c_uint32()
        if not advapi.GetSecurityDescriptorControl(tanim, ctypes.byref(kontrol), ctypes.byref(surum)):
            return None
        return bool(kontrol.value & _SE_DACL_PROTECTED)
    finally:
        kernel.LocalFree(tanim)


def _arac_sozu(sonuc: subprocess.CompletedProcess[str]) -> str:
    """Aracın kendi çıktısı tek satırda, en çok son 300 karakter (günlüğe: destek nedeni görsün)."""
    return " ".join(f"{sonuc.stdout or ''} {sonuc.stderr or ''}".split())[-300:]


def veriyi_koru(veri: Path, calistir=subprocess.run) -> tuple[bool, str | None]:  # type: ignore[no-untyped-def]
    """Veri klasörünün izinlerini daraltır (dosya başındaki kural); korumalıysa dokunmaz. Döner: (bu çağrıda yapıldı mı, olmadıysa
    nedeni). Hata yükseltmez."""
    if sys.platform != "win32":
        return False, None
    try:
        if korumali_mi(veri):
            return False, None
        veri.mkdir(parents=True, exist_ok=True)
        kim = calistir([sistem_araci("whoami.exe"), "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, encoding="oem",
                       errors="replace", creationflags=PENCERESIZ, timeout=30)
        satir = next(csv.reader([(kim.stdout or "").strip()]), [])
        sid = satir[-1].strip() if satir else ""
        if kim.returncode != 0 or not sid.startswith("S-1-"):
            return False, f"kullanıcının kimliği (SID) okunamadı: {_arac_sozu(kim)}"
        icacls = sistem_araci("icacls.exe")
        izinler = [parca for hesap in (sid, *KORUMA_HESAPLARI) for parca in ("/grant:r", f"*{hesap}:(OI)(CI)F")]
        for komut in ([icacls, str(veri), "/reset"], [icacls, str(veri), "/inheritance:r", *izinler]):
            sonuc = calistir(komut, capture_output=True, text=True, encoding="oem", errors="replace", creationflags=PENCERESIZ,
                             timeout=300)
            if sonuc.returncode != 0:
                return False, f"icacls çıkış kodu {sonuc.returncode}: {_arac_sozu(sonuc)}"
    except (OSError, subprocess.TimeoutExpired) as hata:
        return False, f"{type(hata).__name__}: {hata}"
    return True, None


def verileri_koru(veri: Path, kok: Path, tasinan: Path | None) -> None:
    """Bu açılışın veri klasörü ve kenara alınmış eski veri klasörleri (temiz başlangıç: <kök>\\veri_eski_*). Hiçbir hata Parity'nin
    açılışını durdurmaz: beklenmeyen hata da günlüğe yazılır (pythonw'de yakalanmayan hata Parity'yi iz bırakmadan kapatırdı)."""
    try:
        klasorler = [veri, *sorted(kok.glob("veri_eski_*"))]
        if tasinan is not None and tasinan not in klasorler:
            klasorler.append(tasinan)
        for klasor in klasorler:
            if klasor != veri and not klasor.is_dir():
                continue
            yapildi, neden = veriyi_koru(klasor)
            if neden:
                gunluk.warning("veri klasörünün izinleri daraltılamadı (%s); Parity yine açılıyor: %s", neden, klasor.name)
            elif yapildi:
                gunluk.info("veri klasörünün izinleri daraltıldı (bu kullanıcı, SYSTEM, Yöneticiler): %s", klasor.name)
    except Exception:  # noqa: BLE001 — koruma açılışı durdurmaz (kurulum programındaki catch (Exception) gibi)
        gunluk.exception("veri koruması: beklenmeyen hata; Parity yine açılıyor")
