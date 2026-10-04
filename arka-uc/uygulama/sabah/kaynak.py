"""
Posta kaynağı soyutlaması (T-135) — "bu pencerede alınan e-postaları ver, istediğimi şu yola kaydet" diyen TEK arayüz. Outlook
(outlook.py) ve yerel klasör (klasor_kaynagi.py) aynı biçimi döner; akış (akis.py) hangisinin olduğunu bilmez.

- Bağlantı bir bağlamdır (`with kaynak.baglan() as b`): Outlook'ta COM bu bağlamın iş parçacığında açılır ve sonunda kapanır;
  öğeler COM nesnesi taşımaz (yalnız veri), kaydetme bağlantının işidir — bağlam kapandıktan sonra elde COM nesnesi kalmaz.
- Kaynak YALNIZ okur: e-posta göndermez, silmez, taşımaz, okundu işaretlemez (outlook.py; testler sahte COM ile ölçer).
- Hata sessiz geçmez: bilinen her durumun kendi kodu vardır (PostaHatasi.kod → ekranda iki dilde cümle; sabah/api.py HTTP durumu).
  Tek bir e-postanın okunamaması bütün işi durdurmaz: sayılır (`okunamayan`), ekranda söylenir, günlüğe yazılır.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

# Kodlar (sözlükte iki dilde cümlesi var — arayuz i18n gun.*.ts → hata): sabah/api.py bunları HTTP durumuyla eşler
OUTLOOK_YOK = "outlook_yok"  # bu bilgisayarda Outlook ya da pywin32 yok (kutu / Linux dahil)
OUTLOOK_ACILAMADI = "outlook_acilamadi"  # Outlook var ama bağlanılamadı (kapalı ve açılamadı, profil bekliyor, izin yok)
POSTA_KUTUSU_YOK = "posta_kutusu_yok"  # OUTLOOK_POSTA_KUTUSU bulunamadı ya da izin yok
POSTA_KLASORU_YOK = "posta_klasoru_yok"  # OUTLOOK_KLASORU yolu ya da POSTA_KLASORU bulunamadı
POSTA_OKUNAMADI = "posta_okunamadi"  # e-postalar okunurken kaynak hata verdi
POSTA_KAYDEDILEMEDI = "posta_kaydedilemedi"  # bir e-posta gün klasörüne kaydedilemedi (tek e-postanın hatası: iş sürer, sayılır)
GUN_KLASORU_YAZILAMADI = "gun_klasoru_yazilamadi"  # gün klasörü açılamadı (kök yok, izin yok, disk dolu)


class PostaHatasi(Exception):
    """Posta kaynağının bilinen hatası. `mesaj` günlüğe gider: içinde e-posta adresi, konu ya da içerik OLMAZ."""

    def __init__(self, kod: str, mesaj: str) -> None:
        super().__init__(f"{kod}: {mesaj}")
        self.kod = kod
        self.mesaj = mesaj


@dataclass(frozen=True)
class Pencere:
    """E-postanın alınma zamanının girmesi gereken aralık [baslangic, bitis) — yerel saat, saat dilimsiz (pencere.py kurar)."""

    baslangic: datetime
    bitis: datetime

    def icinde_mi(self, zaman: datetime) -> bool:
        return self.baslangic <= zaman < self.bitis


@dataclass(frozen=True)
class PostaOgesi:
    """Kaynaktaki bir e-postanın akışın karar vermek için gerektirdiği bilgisi (COM nesnesi değil; kaydetmek için `sira`)."""

    sira: int  # bağlantının kendi listesindeki yeri: baglanti.kaydet bununla bulur
    gonderen: str  # gönderen adresi — günlüğe/çıktıya YAZILMAZ (yalnız secim.maskeli_alan)
    konu: str  # günlüğe/çıktıya YAZILMAZ; bugün karar için kullanılmıyor (MAILLER konu süzgeci gerekirse hazır)
    alindi: datetime  # alınma zamanı, yerel saat, saat dilimsiz
    kimlik: str  # İnternet ileti kimliği (Message-ID); yoksa boş — "daha önce yüklendi mi" buna bakar (eposta.mesaj_kimligi)
    yedek_kimlik: str  # kaynağa özgü kimlik (Outlook EntryID, dosyanın SHA-256'sı): dosya adı ve aynı turda tekrar için
    uzanti: str  # kaydedilecek biçim: "msg" ya da "eml"

    @property
    def anahtar(self) -> str:
        """Aynı e-postayı tanıyan anahtar: ileti kimliği, yoksa kaynağın kimliği."""
        return self.kimlik or self.yedek_kimlik


@dataclass
class Toplanan:
    """Pencerede bulunan e-postalar ve okunamadığı için atlananların sayısı."""

    ogeler: list[PostaOgesi] = field(default_factory=list)
    okunamayan: int = 0


class PostaBaglantisi(Protocol):
    def epostalar(self, pencere: Pencere) -> Toplanan: ...

    def kaydet(self, oge: PostaOgesi, yol: Path) -> None:
        """E-postayı (ham .msg / .eml) yola yazar; olmazsa PostaHatasi(POSTA_KAYDEDILEMEDI)."""
        ...


class PostaKaynagi(Protocol):
    tur: str  # "outlook" | "klasor" — denetim kaydında ve ekranda

    def baglan(self) -> AbstractContextManager[PostaBaglantisi]: ...
