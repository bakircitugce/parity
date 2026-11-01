"""
En son gönderilen ekstre (T-196; Tuğçe 10.10 "aynı gün birden fazla ekstre gelirse en son gönderilen kullanılsın", 01.11 "olur";
Mehmet 01.11: "Parity önerir, insan onaylar") — ayar EN_SON_EKSTRE, varsayılan KAPALI (en_son_ekstre_ayari.py; AGENTS kural 8).

Kural (saf; veritabanına yalnız `belge_zamanlari` bakar):
- Aday: aynı hesap (IBAN) ve aynı gün için günün dosyalarından okunmuş, en az iki AYRI dosyadaki ekstreler (okuma_api._catismalar ve
  secim_api.sec ile aynı tanım).
- Belgenin zamanı = onu getiren banka e-postasının gönderim zamanı (dosya.ust_dosya_id → eposta.gonderim; Tuğçe: "en güncel saatte
  gönderilen"). Elle yüklenmiş dosyanın ya da gönderim yazmayan e-postanın zamanı YOK; belgenin kendi saati okunmaz (okuyucular
  değişmez — 12.10 lisans planında korunacak parça). Zamanı olmayan aday varsa öneri yok: bugünkü gibi insan seçer.
- Öneri: zamanı en geç olan TEK aday. En geç zaman iki adayda da varsa (aynı e-postanın iki eki) öneri yok.
- Otomatik seçim: adayların kapanışı AYNI ise (karsilastirma.ayni_kapanis) önerilen kendiliğinden esas alınır — sonuç değişmez, yalnız
  hangi belgenin kullanıldığı değişir (Excel'e gömülen, Banka sütunu); ekranda "N belge; en son gönderilen kullanıldı" notu, dışarıda
  kalan belge "en_son_ekstre_disarida" uyarısıyla görünür. Kapanış FARKLI ise otomatik seçim YOK: sonuç yine "mükerrer belge" (insana
  düşer); ekrandaki seçim kutusu önerileni işaretli gösterir, insan onaylar ya da ötekini seçer (secim_api.sec — bugünkü yol). İnsanın
  seçtiği hesapta öneri işlemez.
🔴 Neden "en son gelen" tek başına yetmez (12.10 incelemesi): farklı bakiyeli iki belgede en son gelen bankanın düzeltmesi de olabilir,
yarım günlük bir döküm de; sessiz seçim yanlış OK üretebilir. Son söz insanda ("sessiz hata yok", AGENTS kural 9).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable, Mapping

import psycopg

from .kapsam import GunBelgesi
from .karsilastirma import ayni_kapanis
from .okuma import GunOkumasi

UYARI_KODU = "en_son_ekstre_disarida"  # rapor/etiketler.py ve arayüz sözlüğünde karşılığı var


@dataclass(frozen=True)
class Oneri:
    iban: str
    dosya_id: int  # önerilen (en son gönderilen) belgenin dosyası
    aday_sayisi: int
    otomatik: bool  # kapanışlar aynı: kendiliğinden esas alınır; farklı: insan onaylar


def belge_zamanlari(bag: psycopg.Connection, dosya_idleri: Iterable[int]) -> dict[int, datetime | None]:
    """Dosya → onu getiren e-postanın gönderim zamanı; e-postadan gelmemiş ya da gönderimi bilinmeyen dosyada None."""
    zamanlar: dict[int, datetime | None] = {int(d): None for d in dosya_idleri}
    if zamanlar:
        for dosya_id, gonderim in bag.execute(
                "SELECT d.id, e.gonderim FROM dosya d JOIN eposta e ON e.dosya_id = d.ust_dosya_id WHERE d.id = ANY(%s)",
                (list(zamanlar),)).fetchall():
            zamanlar[int(dosya_id)] = gonderim
    return zamanlar


def gruplar(okuma: GunOkumasi, tarih: date) -> dict[str, list[tuple[int, GunBelgesi]]]:
    """IBAN → o günün adayları (dosya no, belge); yalnız en az iki ayrı dosyası olan hesaplar. Aynı dosyanın ikinci belgesi aday değil."""
    toplanan: dict[str, list[tuple[int, GunBelgesi]]] = {}
    for dosya_id, _, belge in okuma.belgeler():
        if belge.ekstre.tarih == tarih:
            adaylar = toplanan.setdefault(belge.ekstre.iban, [])
            if all(d != dosya_id for d, _ in adaylar):
                adaylar.append((dosya_id, belge))
    return {iban: adaylar for iban, adaylar in toplanan.items() if len(adaylar) > 1}


def onerilen(adaylar: Iterable[tuple[int, object]], zamanlar: Mapping[int, datetime | None]) -> int | None:
    """Zamanı en geç olan tek adayın dosyası; bir adayın zamanı yoksa ya da en geç zaman birden çok adaydaysa None."""
    zamanli = [(zamanlar.get(d), d) for d, _ in adaylar]
    if not zamanli or any(z is None for z, _ in zamanli):
        return None
    en_gec = max(z for z, _ in zamanli if z is not None)
    sonlar = [d for z, d in zamanli if z == en_gec]
    return sonlar[0] if len(sonlar) == 1 else None


def oneriler(okuma: GunOkumasi, tarih: date, zamanlar: Mapping[int, datetime | None]) -> list[Oneri]:
    """Her çatışan hesap-gün için öneri (varsa), IBAN sırasıyla."""
    sonuc: list[Oneri] = []
    for iban, adaylar in sorted(gruplar(okuma, tarih).items()):
        dosya = onerilen(adaylar, zamanlar)
        if dosya is not None:
            sonuc.append(Oneri(iban, dosya, len(adaylar), ayni_kapanis(tuple(b for _, b in adaylar))))
    return sonuc


def otomatik_secim(okuma: GunOkumasi, tarih: date, zamanlar: Mapping[int, datetime | None],
                   insan_secimi: Mapping[str, int]) -> dict[str, int]:
    """Kendiliğinden esas alınacaklar (IBAN → dosya): aynı kapanışlı çatışmada önerilen; insanın seçtiği hesapta öneri işlemez."""
    return {o.iban: o.dosya_id for o in oneriler(okuma, tarih, zamanlar) if o.otomatik and o.iban not in insan_secimi}
