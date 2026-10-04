"""
Gün klasörlerinin kökü (T-135 eki; ürün sahibi onayı 04.10.2026) — sabah tek tuş günün e-postalarını <kök>/ggaayyyy/EKSTRELER'e kaydeder
(gun_klasoru.py). Kökün yeri ilk kullanımda ekranda sorulur; seçilen yer veritabanında KALICI durur (ayarlar.gun_klasoru_koku, göç 0028),
bir daha sorulmaz; değiştirmek isteğe bağlıdır (PUT /api/sabah/klasor — durum_api.py).

- Etkin kök: veritabanındaki seçim varsa o; yoksa ortam ayarı GUN_KLASORU_KOKU. Geriye uyum: kutu, testler ve henüz seçim yapılmamış
  kurulum bugünkü gibi çalışır. Masaüstü paketi (baslat.pyw sabah_ortami) bugünkü gibi kendi veri kökünün altını verir: o yer ekranda
  sorunun ÖNERİSİ olur, paketin değişmesi gerekmedi.
- Seçilen yol, kaydedilmeden ÖNCE sunucuda (yolun gerçekten kullanılacağı bilgisayarda) denenir:
    tam yol olmalı (C:\\… ya da kutuda /…; göreli ya da sürücüsüz yol olmaz)                       → 422 gun_klasoru_yolu_gecersiz
    klasör olmalı; yoksa açılır — ama bir üstü de yoksa açılmaz: bir yazım hatası sessizce yeni bir
    klasör ağacı kurmasın (kişi e-postalarını beklediği yerde bulamazdı)                          → 422 gun_klasoru_bulunamadi
    içine yazılabilmeli: gizli bir deneme dosyası yazılıp hemen silinir (izin, salt okunur, dolu)  → 422 gun_klasoru_yazilamiyor
  Deneme için açılan klasör, deneme tutmazsa geri silinir (iz kalmaz). Var olan hiçbir dosyanın üstüne yazılmaz (deneme dosyası
  rastgele adla, "yalnız yoksa oluştur" kipiyle açılır).
- Kaydetme denetim kaydına yazılır (gun_klasoru_secildi: kim, ne zaman, eski → yeni yol; çağıranın işleminde). Yol GÜNLÜĞE yazılmaz:
  kişinin kullanıcı adını taşır (gun_klasoru.py kuralı); denetim kaydını yalnız yetkili okur ve ürün sahibi eski → yeni yolu istedi.
- Aynı yol yeniden kaydedilirse hiçbir şey değişmez, kayıt da yazılmaz. İki eşzamanlı kayıt satır kilidiyle sıralanır (ayar_api.py gibi).
"""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

import psycopg

from .. import denetim
from ..ayarlar import Ayarlar
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici

gunluk = logging.getLogger("parity.sabah")
EN_UZUN = 500  # göç 0028'deki sınırla aynı
DENEME_ONEKI = ".parity-yazma-denemesi-"


@dataclass(frozen=True)
class Kok:
    yol: str  # etkin kök: seçilmişse seçilen, değilse ortam ayarı (ekranda sorunun önerisi)
    secildi: bool  # kurumda yer seçildi mi — False iken ekran sabahtan önce sorar

    def disari(self) -> dict[str, object]:
        return {"yol": self.yol, "secildi": self.secildi}


def etkin_kok(bag: psycopg.Connection, ayarlar: Ayarlar) -> Kok:
    """Gün klasörlerinin kökü (bkz. dosya başı): veritabanındaki seçim, yoksa ortam ayarı."""
    secilen = bag.execute("SELECT gun_klasoru_koku FROM ayarlar").fetchone()[0]
    return Kok(secilen, True) if secilen else Kok(ayarlar.gun_klasoru_koku, False)


def _sil(yol: Path, klasor: bool = False) -> None:
    """Denemenin bıraktığı dosyayı (ya da denemede açılıp boş kalan klasörü) siler; silinemezse günlüğe yazar."""
    try:
        if klasor:
            yol.rmdir()
        else:
            yol.unlink(missing_ok=True)
    except OSError as hata:
        gunluk.warning("sabah: gün klasörü denemesinin izi silinemedi (%s)", type(hata).__name__)


def _yazilabilir_mi(klasor: Path) -> bool:
    """Klasöre gerçekten yazılabiliyor mu: rastgele adlı gizli dosya YALNIZ YOKSA oluşturulur, yazılır, silinir."""
    deneme = klasor / f"{DENEME_ONEKI}{secrets.token_hex(6)}"
    try:
        tanitici = os.open(deneme, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError as hata:
        gunluk.warning("sabah: seçilen gün klasörüne deneme dosyası açılamadı (%s)", type(hata).__name__)
        return False
    try:
        try:
            yazildi = os.write(tanitici, b"parity") > 0
        finally:
            os.close(tanitici)
    except OSError as hata:  # dosya açıldı ama yazılamadı (dolu disk)
        gunluk.warning("sabah: seçilen gün klasörüne yazılamadı (%s)", type(hata).__name__)
        yazildi = False
    _sil(deneme)
    return yazildi


def dogrula(yol: str) -> str:
    """Seçilen kökü dener (bkz. dosya başı); kullanılacak temiz tam yol. Olmazsa UygulamaHatasi (422, kendi koduyla)."""
    ham = (yol or "").strip()
    if not ham or len(ham) > EN_UZUN or "\x00" in ham or not Path(ham).is_absolute():
        raise UygulamaHatasi(422, "gun_klasoru_yolu_gecersiz", "Gün klasörünün yeri tam yol olmalı (ör. sürücü harfiyle başlayan)")
    kok = Path(os.path.normpath(ham))
    acildi = False
    if not kok.is_dir():
        if kok.exists() or not kok.parent.is_dir():
            raise UygulamaHatasi(422, "gun_klasoru_bulunamadi", "Seçilen yer bir klasör değil ya da bir üst klasörü yok")
        try:
            kok.mkdir()
            acildi = True
        except FileExistsError:  # o arada başka biri açtı: aşağıdaki deneme karar verir
            pass
        except OSError as hata:
            gunluk.warning("sabah: seçilen gün klasörü açılamadı (%s)", type(hata).__name__)
            raise UygulamaHatasi(422, "gun_klasoru_yazilamiyor", "Seçilen yerde klasör açılamadı (izin ya da disk)") from None
    if not _yazilabilir_mi(kok):
        if acildi:
            _sil(kok, klasor=True)
        raise UygulamaHatasi(422, "gun_klasoru_yazilamiyor", "Seçilen klasöre yazılamıyor (izin, salt okunur ya da dolu disk)")
    return str(kok)


def kaydet(bag: psycopg.Connection, ayarlar: Ayarlar, yeni: str, kullanici: Kullanici, adres: str) -> Kok:
    """Doğrulanmış kökü kalıcı yapar; değiştiyse denetim kaydı (eski → yeni) aynı işlemde. Kaydetme (commit) çağıranın işi."""
    once = bag.execute("SELECT gun_klasoru_koku FROM ayarlar FOR UPDATE").fetchone()[0]
    if once != yeni:
        bag.execute("UPDATE ayarlar SET gun_klasoru_koku = %s, guncelleyen_id = %s, guncellendi = now()", (yeni, kullanici.id))
        denetim.yaz(bag, "gun_klasoru_secildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne="ayarlar",
                    ayrinti={"once": once or ayarlar.gun_klasoru_koku, "sonra": yeni, "onceden_secilmisti": once is not None}, adres=adres)
        gunluk.info("sabah: gün klasörlerinin yeri %s", "değiştirildi" if once is not None else "ilk kez seçildi")
    return Kok(yeni, True)
