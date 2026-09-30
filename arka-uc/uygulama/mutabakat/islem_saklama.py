"""
İşlem mutabakatının veritabanı tarafı (T-42a) — çalıştırmanın vadeli listesi (liste düzeyi) ve satır sonuçları; kredi / döviz beyanı.

- Çalıştırmaya bağlı yazılır (calistirma.py, aynı veritabanı işleminde): gün değişip çalıştırma geçersiz olunca sonuç onunla geçersiz
  kalır; onay gördüğü çalıştırmaya bağlıdır; aynı çalıştırma aynı kanıtı verir. Tablolar yalnız eklenir (göç 0021, yetkiler.py).
- Satır sonucu kaynağına bağlanır: listenin dosyası + satır numarası, bakılan ekstre + bulunan girişin sırası (ekstre_hareket.sira).
  "Bu dönüş tutarı hangi hücreden, bankanın girişi hangi belgenin hangi satırından?" sorusunun cevabı veritabanında durur.
- Türkçe neden cümlesi kayda yazılır (kayıt budur); başka dil ekranda ve raporda kod + değerlerden kurulur (aciklama_yatirim.py).
- Hesabın o anki adı sonuca yazılır (hesap_adi): ana liste sonradan değişse de rapor ve kanıt paketi aynı kalır (göç 0010'un kuralı).
- Beyan (kredi, döviz) GÜNÜNDÜR, çalıştırmanın değil; geri alma da bir satırdır, geçerli olan son satır. Beyan edenin adı soyadı beyan
  anında saklanır: kişi profilinden adını değiştirse de kanıt paketi aynı baytlarla iner (T-57 denetimindeki sorun burada olmasın).
"""

from __future__ import annotations

from typing import cast

import psycopg
from psycopg.types.json import Jsonb

from ..aciklama_yatirim import metin
from ..kullanicilar import Kullanici
from ..okuyucular.tbase_yatirim import YatirimSatiri
from .gun import Gun
from .islem_adimi import VadeliAdimi

BEYAN_LISTELERI = ("kredi", "doviz")


def sakla(bag: psycopg.Connection, calisma_id: int, adim: VadeliAdimi, ekstre_no: dict[int, int]) -> None:
    """Çalıştırmanın vadeli listesini ve satır sonuçlarını yazar. `ekstre_no`: id(GunBelgesi) → ekstre kaydı (calistirma.py)."""
    hatalar = [{"satir_no": h.satir_no, "kod": h.kod, "neden": h.neden[:500]} for h in (adim.okuma.hatalar if adim.okuma else ())]
    bag.execute(
        "INSERT INTO islem_listesi (calisma_id, liste, durum, dosya_id, dosyalar, hata, hatalar) VALUES (%s, 'vadeli', %s, %s, %s, %s, %s)",
        (calisma_id, adim.durum, adim.dosya_id, Jsonb(list(adim.dosyalar)),
         Jsonb({"kod": adim.hata[0], "neden": adim.hata[1][:500]}) if adim.hata else None, Jsonb(hatalar)))
    for s in adim.sonuc.sonuclar if adim.sonuc else ():
        r = cast(YatirimSatiri, s.satir)  # motor yalnız VadeliSatiri alanlarını okur; kayıt okuyucunun satırının bütün alanlarını yazar
        bag.execute(
            "INSERT INTO islem_mutabakati (calisma_id, liste, dosya_id, satir_no, hesap_id, hesap_adi, iban, para_birimi, banka_metni, "
            "tur_metni, aktif_metni, islem_tarihi, valor_tarihi, vade_tarihi, anapara, faiz_orani, faiz, stopaj, diger_vergi, fon, "
            "net_kazanc, beklenen, sonuc, banka, fark, ekstre_id, hareket_sira, okuma_notu, sebep, alanlar, ayrinti) VALUES "
            "(%s, 'vadeli', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (calisma_id, adim.dosya_id, r.satir_no, s.hesap.kimlik if s.hesap else None, s.hesap.ad if s.hesap else None, r.iban,
             r.para_birimi, r.banka[:200], r.tur_metni[:200], r.aktif_metni[:50], r.islem_tarihi, r.valor_tarihi, r.vade_tarihi,
             r.anapara, r.faiz_orani, r.faiz, r.stopaj, r.diger_vergi, r.fon, r.net_kazanc, s.beklenen, s.sonuc, s.banka, s.fark,
             ekstre_no[id(s.belge)] if s.belge else None, s.hareket.sira if s.hareket else None, s.okuma_notu,
             metin(s.ayrinti, "tr")[:1000], Jsonb([[baslik, yazi[:200]] for baslik, yazi in r.alanlar]), Jsonb(s.ayrinti)))


def islemli_mi(bag: psycopg.Connection, calisma_id: int) -> bool:
    """Çalıştırma işlem mutabakatıyla mı yapıldı (vadeli listesi kaydı var mı)? Kapalıyken yapılmış çalıştırmada hayır."""
    return bag.execute("SELECT EXISTS (SELECT 1 FROM islem_listesi WHERE calisma_id = %s)", (calisma_id,)).fetchone()[0]


def gecerli_beyan(bag: psycopg.Connection, gun: Gun, liste: str) -> tuple[str, str, str, object] | None:
    """Günün geçerli "işlem yok" beyanı: (kullanıcı adı, ad soyad, beyan, zaman); son satır geri almaysa ya da hiç yoksa None."""
    satir = bag.execute(
        "SELECT k.kullanici_adi, b.ad_soyad, b.beyan, b.olusturuldu FROM islem_beyani b JOIN kullanici k ON k.id = b.kullanici_id "
        "WHERE b.sirket_id = %s AND b.tarih = %s AND b.liste = %s ORDER BY b.id DESC LIMIT 1", (gun.sirket_id, gun.tarih, liste)).fetchone()
    return tuple(satir) if satir and satir[2] == "islem_yok" else None  # type: ignore[return-value]


def beyan_yaz(bag: psycopg.Connection, gun: Gun, liste: str, beyan: str, kullanici: Kullanici) -> bool:
    """Beyan ya da geri alma satırı ekler; günün durumu zaten öyleyse hiçbir şey yazmaz (çift tıklama iz bırakmaz). Yazdıysa True."""
    var = gecerli_beyan(bag, gun, liste) is not None
    if var == (beyan == "islem_yok"):
        return False
    bag.execute("INSERT INTO islem_beyani (sirket_id, tarih, liste, beyan, kullanici_id, ad_soyad) VALUES (%s, %s, %s, %s, %s, %s)",
                (gun.sirket_id, gun.tarih, liste, beyan, kullanici.id, kullanici.ad_soyad[:200]))
    return True
