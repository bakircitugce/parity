"""
Kullanıcı kayıtları — bulma, oluşturma, şirket bağı, hatalı giriş sayacı ve kilit, ilk yönetici.

Şifre özeti yalnız giriş denetimi için okunur; dışarı verilen `Kullanici` nesnesinde bulunmaz.
Kullanıcı adı büyük/küçük harfe duyarsız tekildir (veritabanında lower() dizini).
Şirket bağı (T-36): kullanıcı bir ya da birkaç şirkette çalışır (kullanici_sirket); yönetici için bağ tutulmaz, hepsini görür.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, replace

import psycopg

from . import denetim
from .ayarlar import Ayarlar
from .sifre import sifre_ozeti

gunluk = logging.getLogger("parity.kullanicilar")

ROLLER = ("hazirlayan", "kontrol", "onaylayan", "yonetici")


class BilinmeyenSirket(ValueError):
    """Şirket kodu hesap listesinde yok."""

    def __init__(self, kodlar: list[str]) -> None:
        super().__init__("bilinmeyen şirket: " + ", ".join(kodlar))
        self.kodlar = kodlar


@dataclass(frozen=True)
class Kullanici:
    id: int
    kullanici_adi: str
    ad_soyad: str
    rol: str
    etkin: bool
    sirketler: tuple[str, ...] = ()  # bağlı olduğu şirketlerin kodları (yönetici için boş: hepsini görür)
    unvan: str = ""  # T-61: üst bardaki rozette adın altında
    fotograf_surumu: str | None = None  # T-61: profil fotoğrafı varsa değişme zamanı (ISO); yoksa None

    @property
    def fotograf_var(self) -> bool:
        return self.fotograf_surumu is not None

    def disari(self) -> dict[str, object]:
        """Arayüze giden biçim (şifre özeti ve iç kimlik yok)."""
        return {"kullaniciAdi": self.kullanici_adi, "adSoyad": self.ad_soyad, "rol": self.rol, "sirketler": list(self.sirketler),
                "unvan": self.unvan, "fotografVar": self.fotograf_var, "fotografSurumu": self.fotograf_surumu}


@dataclass(frozen=True)
class GirisKaydi:
    kullanici: Kullanici
    sifre_ozeti: str


_ALANLAR = "id, kullanici_adi, ad_soyad, rol, etkin"


def giris_kaydi_bul(bag: psycopg.Connection, kullanici_adi: str) -> GirisKaydi | None:
    """Giriş denetimi için kullanıcıyı ve şifre özetini okur. Deneme sayacı ve kilit giris_denemesi.py'dedir
    (hesap var olsun olmasın aynı kural; GPT incelemesi R5)."""
    satir = bag.execute(
        f"SELECT {_ALANLAR}, sifre_ozeti FROM kullanici WHERE lower(kullanici_adi) = lower(%s)",
        (kullanici_adi,),
    ).fetchone()
    if satir is None:
        return None
    return GirisKaydi(sirketleri_yukle(bag, Kullanici(*satir[:5])), satir[5])


def sirketleri_yukle(bag: psycopg.Connection, kullanici: Kullanici) -> Kullanici:
    """Kullanıcının şirket kodlarını (kod sırasıyla) ve profil alanlarını (unvan, fotoğraf sürümü; T-61) nesneye ekler."""
    kodlar = [k for (k,) in bag.execute("SELECT s.kod FROM kullanici_sirket ks JOIN sirket s ON s.id = ks.sirket_id "
                                        "WHERE ks.kullanici_id = %s ORDER BY s.kod", (kullanici.id,)).fetchall()]
    unvan, surum = bag.execute("SELECT unvan, CASE WHEN fotograf IS NULL THEN NULL ELSE fotograf_degisti END FROM kullanici WHERE id = %s",
                               (kullanici.id,)).fetchone()
    return replace(kullanici, sirketler=tuple(kodlar), unvan=unvan, fotograf_surumu=surum.isoformat() if surum else None)


def sirketleri_ata(bag: psycopg.Connection, kullanici_id: int, kodlar: Iterable[str]) -> tuple[str, ...]:
    """Kullanıcının şirketlerini verilen kod listesiyle DEĞİŞTİRİR (eskileri kalkar). Bilinmeyen kod → BilinmeyenSirket,
    hiçbir şey yazılmaz. Kaydetme işini çağıranın işlemi yapar."""
    temiz = sorted({k.strip().upper() for k in kodlar if k and k.strip()})
    bulunan = dict(bag.execute("SELECT kod, id FROM sirket WHERE kod = ANY(%s)", (temiz,)).fetchall()) if temiz else {}
    eksik = [k for k in temiz if k not in bulunan]
    if eksik:
        raise BilinmeyenSirket(eksik)
    bag.execute("DELETE FROM kullanici_sirket WHERE kullanici_id = %s", (kullanici_id,))
    for kod in temiz:
        bag.execute("INSERT INTO kullanici_sirket (kullanici_id, sirket_id) VALUES (%s, %s)", (kullanici_id, bulunan[kod]))
    return tuple(temiz)


def olustur(bag: psycopg.Connection, kullanici_adi: str, ad_soyad: str, rol: str, sifre: str, maliyet: int,
            sirketler: Iterable[str] = ()) -> Kullanici:
    """Yeni kullanıcı (şifre kuralı sifre.py'de denetlenir); `sirketler` bağlanacağı şirket kodları. Kaydetme çağıranın işlemi."""
    if rol not in ROLLER:
        raise ValueError(f"bilinmeyen rol: {rol}")
    satir = bag.execute(
        f"INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_ozeti) VALUES (%s, %s, %s, %s) RETURNING {_ALANLAR}",
        (kullanici_adi.strip(), ad_soyad.strip(), rol, sifre_ozeti(sifre, maliyet)),
    ).fetchone()
    kullanici = Kullanici(*satir)
    return replace(kullanici, sirketler=sirketleri_ata(bag, kullanici.id, sirketler))


def listele(bag: psycopg.Connection) -> list[Kullanici]:
    baglar: dict[int, list[str]] = {}
    for kullanici_id, kod in bag.execute("SELECT ks.kullanici_id, s.kod FROM kullanici_sirket ks JOIN sirket s ON s.id = ks.sirket_id "
                                         "ORDER BY s.kod").fetchall():
        baglar.setdefault(kullanici_id, []).append(kod)
    return [Kullanici(*s[:5], tuple(baglar.get(s[0], [])), s[5], s[6].isoformat() if s[6] else None)
            for s in bag.execute(f"SELECT {_ALANLAR}, unvan, CASE WHEN fotograf IS NULL THEN NULL ELSE fotograf_degisti END "
                                 "FROM kullanici ORDER BY lower(kullanici_adi)").fetchall()]


def ilk_yonetici_olustur(bag: psycopg.Connection, ayarlar: Ayarlar) -> bool:
    """Hiç kullanıcı yoksa ve ayarlarda ilk yönetici tanımlıysa onu oluşturur (denetim kaydıyla). Oluşturduysa True."""
    if bag.execute("SELECT EXISTS (SELECT 1 FROM kullanici)").fetchone()[0]:
        return False
    if not (ayarlar.ilk_yonetici_kullanici and ayarlar.ilk_yonetici_sifre):
        gunluk.warning("henüz kullanıcı yok ve ILK_YONETICI_KULLANICI / ILK_YONETICI_SIFRE tanımlı değil — kimse giriş yapamaz")
        return False
    yonetici = olustur(bag, ayarlar.ilk_yonetici_kullanici, "", "yonetici", ayarlar.ilk_yonetici_sifre, ayarlar.sifre_maliyeti)
    denetim.yaz(bag, "ilk_yonetici_olusturuldu", kullanici_id=yonetici.id, kullanici_adi=yonetici.kullanici_adi, nesne="kullanici")
    gunluk.info("ilk yönetici oluşturuldu: %s", yonetici.kullanici_adi)
    return True
