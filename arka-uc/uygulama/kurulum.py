"""
Kurulum adımı — şemayı kurar (göçler) ve uygulamanın sınırlı çalışma hesabını hazırlar. Tek seferlik çalışır:

    python -m uygulama.kurulum

Tek kutuda ayrı bir "kurulum" konteyneri bunu çalıştırır ve biter; uygulama ancak bu başarıyla bitince açılır.
Şema sahibinin (yönetici) bağlantısı YALNIZ bu adıma verilir; uygulamanın kendisi o bilgiyi hiç görmez.

Ortam değişkenleri:
    VERITABANI_GOC_URL      şema sahibi bağlantısı (zorunlu)
    UYGULAMA_DB_KULLANICI   uygulama hesabının adı (varsayılan: parity_uygulama)
    UYGULAMA_DB_SIFRESI     uygulama hesabının şifresi (zorunlu, en az 16 karakter)
Çıktıya şifre yazılmaz; hata durumunda çıkış kodu 1.
Veri geçişleri göçte değil burada, tekrar çalıştırılabilir adımlarla yapılır (AGENTS §9): bugün tek adım var —
göç 0010'dan önce yazılmış sonuç satırlarına hesabın o anki adı bir kez yazılır (GPT Y3). Geçişin sonucu kurulum ÇIKTISINA
(satır sayısıyla) ve `kurulum` tablosuna (zamanıyla) yazılır; 🔴 GPT Z4 (27.09.2026): önce yalnız INFO günlüğüne yazılıyordu,
bu girişte günlük kurulmadığından kutu çıktısında hiç görünmüyordu.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

import psycopg

from . import goc, yetkiler

VARSAYILAN_ROL = "parity_uygulama"
GECIS_ANAHTARI = "hesap_adi_gecisi_0010"  # kurulum tablosunda geçişin kaydı: kaç satır, ne zaman


@dataclass(frozen=True)
class KurulumSonucu:
    surum: int  # son şema sürümü
    tamamlanan_kayit: int  # bu koşuda hesap adı yazılan eski sonuç satırı sayısı (0: yapacak iş yoktu)


def calistir(ortam: Mapping[str, str] | None = None) -> KurulumSonucu:
    """Göçleri uygular, uygulama hesabını hazırlar, veri geçişlerini çalıştırır. Eksik ayar ValueError."""
    kaynak = os.environ if ortam is None else ortam
    sahip_url = kaynak.get("VERITABANI_GOC_URL", "").strip()
    rol = kaynak.get("UYGULAMA_DB_KULLANICI", "").strip() or VARSAYILAN_ROL
    sifre = kaynak.get("UYGULAMA_DB_SIFRESI", "")
    if not sahip_url or not sifre:
        raise ValueError("VERITABANI_GOC_URL ve UYGULAMA_DB_SIFRESI tanımlı olmalı")
    surum = goc.uygula(sahip_url)
    yetkiler.ayarla(sahip_url, rol, sifre)
    return KurulumSonucu(surum, eski_kayitlari_tamamla(sahip_url))


def eski_kayitlari_tamamla(sahip_url: str) -> int:
    """Göç 0010'dan önceki sonuç satırlarına hesabın ŞU ANKİ adını bir kez yazar; tamamlanan satır sayısı. Tekrar çalışması
    güvenlidir: dolu satıra dokunmaz. 🔴 GPT Y3 (27.09.2026): eski kapanmış günlerin raporu ana liste değişince hâlâ
    değişiyordu. Tarihsel ad bilinmediği için bilinen en iyi bilgi (bugünkü ad) kalıcı yazılır; sonrası sabittir. Geçişin
    kaynağı ve zamanı `kurulum` tablosunda görünür kalır."""
    with psycopg.connect(sahip_url) as bag:
        sayi = bag.execute(
            "UPDATE mutabakat m SET hesap_adi = COALESCE(NULLIF(h.kisa_ad, ''), h.iban) FROM hesap h "
            "WHERE h.id = m.hesap_id AND m.hesap_adi IS NULL").rowcount
        if sayi:
            not_ = f"{sayi} satıra hesabın bugünkü adı yazıldı, {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
            bag.execute("INSERT INTO kurulum (anahtar, deger) VALUES (%s, %s) ON CONFLICT (anahtar) DO UPDATE "
                        "SET deger = kurulum.deger || ' · ' || EXCLUDED.deger, guncellendi = now()", (GECIS_ANAHTARI, not_))
        bag.commit()
    return sayi


def main() -> int:
    try:
        sonuc = calistir()
    except (ValueError, goc.GocHatasi, yetkiler.YetkiHatasi) as hata:
        print(f"[kurulum] BAŞARISIZ: {hata}", file=sys.stderr)
        return 1
    if sonuc.tamamlanan_kayit:
        print(f"[kurulum] göç 0010 geçişi: eski sonuç satırlarına hesap adı yazıldı: {sonuc.tamamlanan_kayit} satır "
              f"(bugünkü ad; kayıt: kurulum tablosu '{GECIS_ANAHTARI}')")
    print(f"[kurulum] tamam: şema sürümü {sonuc.surum}; uygulama hesabı hazır")
    return 0


if __name__ == "__main__":
    sys.exit(main())
