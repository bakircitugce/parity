"""
Portal için tarayıcı (T-220) — bu bilgisayarda kurulu Edge'i (yoksa Chrome'u) Parity'ye ait AYRI bir profille açar ve kapısını bulur.

- Yeni program kurulmaz, indirilmez: bilgisayarda zaten kurulu tarayıcı kullanılır (Tuğçe'nin bilgisayarında kurulum yapılamıyor).
- Ayrı profil: kişinin kendi Edge'ine, sekmelerine ve kayıtlı şifrelerine dokunulmaz. Portala GİRİŞİ İNSAN YAPAR (şifre ve doğrulama
  resmi); Parity şifre görmez, saklamaz.
- Tarayıcı `--remote-debugging-port=0` ile açılır: kapı yalnız bu bilgisayara (127.0.0.1) açıktır, numarasını tarayıcı seçer ve profil
  klasöründeki `DevToolsActivePort` dosyasına yazar. Parity bu kapıdan yalnız portalın adresindeki sekmeyle konuşur (sayfa.py).
- Aynı profille açık bir tarayıcı varsa yenisi açılmaz, ona bağlanılır (ikinci pencere yeni kapı vermez).
- Sunucu kutuda (Docker) çalışıyorsa kurulu tarayıcı yoktur: `tarayici_yok` — bu özellik masaüstü kurulumu içindir.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .cdp import Cdp, CdpHatasi, WebSoket

_KAPI_DOSYASI = "DevToolsActivePort"
_YERLER = (("PROGRAMFILES(X86)", r"Microsoft\Edge\Application\msedge.exe"), ("PROGRAMFILES", r"Microsoft\Edge\Application\msedge.exe"),
           ("LOCALAPPDATA", r"Microsoft\Edge\Application\msedge.exe"), ("PROGRAMFILES", r"Google\Chrome\Application\chrome.exe"),
           ("PROGRAMFILES(X86)", r"Google\Chrome\Application\chrome.exe"), ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe"))
_KOMUTLAR = ("microsoft-edge", "microsoft-edge-stable", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
_VEKILSIZ = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 127.0.0.1 isteği kurumun vekil sunucusuna GİTMESİN
# Açılış bayrakları — hepsi tarayıcının kendi, belgeli seçenekleri (otomasyon araçlarının olağan açılışı; Tuğçe'nin aracı da böyle açıyordu):
# - kapı yalnız bu bilgisayara açılır, numarasını tarayıcı seçer;
# - ilk açılış karşılaması ve "varsayılan tarayıcı yap" sorusu çıkmaz;
# - eşitleme ve eklentiler KAPALI: 🔴 yeni profilde Edge kişinin hesabıyla kendiliğinden oturum açıp eşitleme penceresi gösteriyor ve
#   eklentilerini bu profile kuruyordu (07.12.2026 görünür denemede: eşitleme penceresi + bir eklentinin karşılama sekmesi). Parity'nin
#   profili temiz kalmalı: kişinin eklentileri portal sayfasına karışmasın, eşitlenen verisi bu profile gelmesin;
# - portal girişten sonra uygulamayı açılır pencerede açarsa engellenmesin (yeni profilde site izni yoktur);
# - pencere arkada ya da simge durumundayken sayfanın zamanlayıcıları yavaşlatılmasın: kişi düğmeye Parity'nin penceresinde basar, portal
#   penceresi o sırada arkadadır (odak öykünmesi de bunu sağlar — sayfa.py; bayraklar onun olmadığı eski sürümler için ikinci emniyet);
# - çeviri önerisi balonu çıkmasın.
_BAYRAKLAR = ("--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-extensions",
              "--disable-default-apps", "--disable-popup-blocking", "--disable-background-timer-throttling",
              "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-features=Translate")


def tarayici_bul(ayar: str = "") -> str | None:
    """Kullanılacak tarayıcının yolu: ayarda verilmişse o (yoksa None — sessizce başkasına geçilmez), değilse Edge, sonra Chrome."""
    if ayar:
        return ayar if Path(ayar).is_file() else None
    for degisken, yol in _YERLER:
        kok = os.environ.get(degisken)
        if kok and (Path(kok) / yol).is_file():
            return str(Path(kok) / yol)
    return next((bulunan for bulunan in map(shutil.which, _KOMUTLAR) if bulunan), None)


def profil_klasoru(ayar: str = "") -> Path:
    """Parity'nin tarayıcı profili: ayarda verilmişse o, değilse kişinin kendi alanında (yalnız o Windows kullanıcısı okur)."""
    if ayar:
        return Path(ayar)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Parity" / "iade_tarayici"


def ayni_site(adres: str, portal: str) -> bool:
    """Sayfa portalın sitesinde mi (şema + sunucu adı + kapı aynı). Parity başka sitedeki sekmeye dokunmaz."""
    a, p = urlsplit(adres), urlsplit(portal)
    return bool(p.hostname) and a.scheme == p.scheme and (a.hostname or "").lower() == p.hostname.lower() and a.port == p.port


class Tarayici:
    """Parity'nin açtığı (ya da önceki açılıştan kalan) tarayıcı. `ek` yalnız testler içindir (başsız çalıştırma bayrakları)."""

    def __init__(self, komut: str, profil: Path, ek: tuple[str, ...] = ()) -> None:
        self.komut = komut
        self.profil = profil
        self._ek = ek
        self._surec: subprocess.Popen[bytes] | None = None

    def kapi(self) -> int | None:
        """Tarayıcının açık kapısı; tarayıcı kapalıysa (ya da dosya eski bir açılıştan kalmışsa) None."""
        try:
            kapi = int((self.profil / _KAPI_DOSYASI).read_text(encoding="ascii").split("\n", 1)[0])
        except (OSError, ValueError):
            return None
        try:
            self._getir(kapi, "/json/version", 1.5)
        except CdpHatasi:
            return None
        return kapi

    def ac(self, adres: str, bekleme: float = 30.0) -> int:
        """Tarayıcıyı `adres`te açar; aynı profille açık olan varsa ona yeni sekme açtırır. Kapı numarası döner."""
        kapi = self.kapi()
        if kapi is not None:
            self._calistir([adres])  # açık tarayıcıya "bu adresi aç" der; yeni kapı açılmaz, eskisi geçerlidir
            return kapi
        try:
            self.profil.mkdir(parents=True, exist_ok=True)
            (self.profil / _KAPI_DOSYASI).unlink(missing_ok=True)  # eski açılışın dosyası yenisiyle karışmasın
        except OSError as hata:
            raise CdpHatasi("profil", f"Tarayıcı profili hazırlanamadı: {hata}") from None
        self._surec = self._calistir([*_BAYRAKLAR, *self._ek, adres])
        bitis = time.monotonic() + bekleme
        while time.monotonic() < bitis:
            kapi = self.kapi()
            if kapi is not None:
                return kapi
            time.sleep(0.2)
        raise CdpHatasi("acilamadi", "Tarayıcı açıldı ama Parity'nin konuşacağı kapıyı vermedi (kurum ayarı engelliyor olabilir)")

    def _calistir(self, ek: list[str]) -> subprocess.Popen[bytes]:
        try:
            return subprocess.Popen([self.komut, f"--user-data-dir={self.profil}", *ek], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as hata:
            raise CdpHatasi("acilamadi", f"Tarayıcı başlatılamadı: {hata}") from None

    def sayfalar(self, kapi: int) -> list[dict[str, Any]]:
        """Açık sekmeler: her biri `url` ve `webSocketDebuggerUrl` taşır (yalnız sayfa türündekiler)."""
        liste = self._getir(kapi, "/json/list", 5.0)
        return [s for s in liste if isinstance(s, dict) and s.get("type") == "page" and s.get("webSocketDebuggerUrl")]

    @staticmethod
    def _getir(kapi: int, yol: str, sure: float) -> Any:
        try:
            with _VEKILSIZ.open(f"http://127.0.0.1:{kapi}{yol}", timeout=sure) as cevap:
                return json.loads(cevap.read().decode("utf-8"))
        except (OSError, ValueError) as hata:
            raise CdpHatasi("baglanti", f"Tarayıcının kapısı cevap vermedi: {hata}") from None

    def kapat(self, bekleme: float = 15.0) -> None:
        """Yalnız testler ve denemeler: tarayıcıyı BÜTÜN süreçleriyle kapatır. Uygulamada tarayıcıyı İNSAN kapatır.
        🔴 Başlatılan süreci sonlandırmak yetmez: Edge asıl tarayıcı sürecini kendisi başlatıp ilk süreçten çıkabiliyor — ilk hâlinde her
        test koşusu arkada penceresiz tarayıcı süreçleri bırakıyordu (07.12.2026: 359 süreç birikmişti). Tarayıcıya kendi kapısından
        "kapan" denir ve kapının sustuğu görülür; başlatılan süreç hâlâ duruyorsa o da sonlandırılır."""
        kapi = self.kapi()
        if kapi is not None:
            try:
                adres = str(self._getir(kapi, "/json/version", 3.0).get("webSocketDebuggerUrl") or "")
                Cdp(WebSoket(adres, 5.0)).komut("Browser.close", sure=5.0)
            except CdpHatasi:
                pass  # tarayıcı kapanırken bağlantıyı keser: beklenen durum; kapandığı aşağıda kapıdan görülür
            bitis = time.monotonic() + bekleme
            while time.monotonic() < bitis and self.kapi() is not None:
                time.sleep(0.2)
        if self._surec is not None and self._surec.poll() is None:
            self._surec.terminate()
            try:
                self._surec.wait(10)
            except subprocess.TimeoutExpired:
                self._surec.kill()
        self._surec = None
