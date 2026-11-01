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
from ..para import duz_yaz
from ..talimat.okuma import Talimat
from ..talimat.okuma_doviz import DovizTalimati
from .doviz_adimi import DovizAdimi
from .islem_adimi import TalimatAdimi, VadeliAdimi

BEYAN_LISTELERI = ("kredi", "doviz")


def sakla(bag: psycopg.Connection, calisma_id: int, adim: VadeliAdimi, ekstre_no: dict[int, int]) -> dict[int, int]:
    """Çalıştırmanın vadeli listesini ve satır sonuçlarını yazar; satır no → islem_mutabakati kaydı (talimat eşleşmesi buna bağlanır,
    T-197). `ekstre_no`: id(GunBelgesi) → ekstre kaydı (calistirma.py)."""
    satir_no: dict[int, int] = {}
    hatalar = [{"satir_no": h.satir_no, "kod": h.kod, "neden": h.neden[:500]} for h in (adim.okuma.hatalar if adim.okuma else ())]
    bag.execute(
        "INSERT INTO islem_listesi (calisma_id, liste, durum, dosya_id, dosyalar, hata, hatalar) VALUES (%s, 'vadeli', %s, %s, %s, %s, %s)",
        (calisma_id, adim.durum, adim.dosya_id, Jsonb(list(adim.dosyalar)),
         Jsonb({"kod": adim.hata[0], "neden": adim.hata[1][:500]}) if adim.hata else None, Jsonb(hatalar)))
    for s in adim.sonuc.sonuclar if adim.sonuc else ():
        r = cast(YatirimSatiri, s.satir)  # motor yalnız VadeliSatiri alanlarını okur; kayıt okuyucunun satırının bütün alanlarını yazar
        imlec = bag.execute(
            "INSERT INTO islem_mutabakati (calisma_id, liste, dosya_id, satir_no, hesap_id, hesap_adi, iban, para_birimi, banka_metni, "
            "tur_metni, aktif_metni, islem_tarihi, valor_tarihi, vade_tarihi, anapara, faiz_orani, faiz, stopaj, diger_vergi, fon, "
            "net_kazanc, beklenen, sonuc, banka, fark, ekstre_id, hareket_sira, okuma_notu, sebep, alanlar, ayrinti) VALUES "
            "(%s, 'vadeli', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (calisma_id, adim.dosya_id, r.satir_no, s.hesap.kimlik if s.hesap else None, s.hesap.ad if s.hesap else None, r.iban,
             r.para_birimi, r.banka[:200], r.tur_metni[:200], r.aktif_metni[:50], r.islem_tarihi, r.valor_tarihi, r.vade_tarihi,
             r.anapara, r.faiz_orani, r.faiz, r.stopaj, r.diger_vergi, r.fon, r.net_kazanc, s.beklenen, s.sonuc, s.banka, s.fark,
             ekstre_no[id(s.belge)] if s.belge else None, s.hareket.sira if s.hareket else None, s.okuma_notu,
             metin(s.ayrinti, "tr")[:1000], Jsonb([[baslik, yazi[:200]] for baslik, yazi in r.alanlar]), Jsonb(s.ayrinti)))
        satir_no[r.satir_no] = int(imlec.fetchone()[0])
    return satir_no


def doviz_sakla(bag: psycopg.Connection, calisma_id: int, adim: DovizAdimi) -> dict[int, int]:
    """T-42c: çalıştırmanın döviz listesini (islem_listesi, liste doviz) ve satırlarını (islem_doviz) yazar; satır no → islem_doviz
    kaydı (döviz talimatının eşleşmesi buna bağlanır)."""
    hatalar = [{"satir_no": h.satir_no, "kod": h.kod, "neden": h.neden[:500]} for h in (adim.okuma.hatalar if adim.okuma else ())]
    bag.execute(
        "INSERT INTO islem_listesi (calisma_id, liste, durum, dosya_id, dosyalar, hata, hatalar) VALUES (%s, 'doviz', %s, %s, %s, %s, %s)",
        (calisma_id, adim.durum, adim.dosya_id, Jsonb(list(adim.dosyalar)),
         Jsonb({"kod": adim.hata[0], "neden": adim.hata[1][:500]}) if adim.hata else None, Jsonb(hatalar)))
    satir_no: dict[int, int] = {}
    for s in adim.satirlar():
        imlec = bag.execute(
            "INSERT INTO islem_doviz (calisma_id, dosya_id, satir_no, islem_no, islem_tarihi, valor_tarihi, tur_metni, aciklama, banka_metni, "
            "para_birimi, tutar, kur, karsi_banka_metni, karsi_para_birimi, karsi_tutar, alanlar) VALUES "
            "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (calisma_id, adim.dosya_id, s.satir_no, s.islem_no[:100], s.islem_tarihi, s.valor_tarihi, s.tur_metni[:50], s.aciklama[:200],
             s.banka[:200], s.para_birimi, s.tutar, s.kur, s.karsi_banka[:200], s.karsi_para_birimi, s.karsi_tutar,
             Jsonb([[baslik, yazi[:200]] for baslik, yazi in s.alanlar])))
        satir_no[s.satir_no] = int(imlec.fetchone()[0])
    return satir_no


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


def gunun_talimatlari(bag: psycopg.Connection, gun: Gun) -> list[tuple[int, str, bytes]]:
    """Günün talimat dosyaları (tür "talimat", T-197) içerikleriyle, güne eklenme sırasıyla: (dosya no, ad, içerik)."""
    return [(int(k), str(ad), bytes(icerik)) for k, ad, icerik in bag.execute(
        "SELECT d.id, d.ad, d.icerik FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id "
        "WHERE g.sirket_id = %s AND g.tarih = %s AND d.tur = 'talimat' ORDER BY d.id", (gun.sirket_id, gun.tarih)).fetchall()]


def _talimat_alanlari(t: Talimat | DovizTalimati) -> dict[str, object]:
    if isinstance(t, DovizTalimati):
        return {"tur": "doviz", "banka": t.banka, "yon": t.yon, "dovizIban": t.doviz_iban, "tlIban": t.tl_iban, "paraBirimi": t.para_birimi,
                "tutar": duz_yaz(t.tutar), "kur": f"{t.kur:f}", "valor": t.valor.isoformat(), "tlKarsiligi": duz_yaz(t.tl_karsiligi),
                "islemTarihi": t.islem_tarihi.isoformat() if t.islem_tarihi else None}
    return {"banka": t.banka, "iban": t.iban, "tur": t.tur, "islemTarihi": t.islem_tarihi.isoformat(), "valor": t.valor.isoformat(),
            "vade": t.vade.isoformat(), "faizOrani": f"{t.faiz_orani:f}", "miktar": duz_yaz(t.miktar), "brutFaiz": duz_yaz(t.brut_faiz),
            "yasalKesintiler": duz_yaz(t.yasal_kesintiler), "netFaiz": duz_yaz(t.net_faiz), "paraBirimi": t.para_birimi}


def talimatlari_sakla(bag: psycopg.Connection, calisma_id: int, adim: TalimatAdimi, satir_no: dict[int, int],
                      doviz_satir_no: dict[int, int] | None = None) -> None:
    """T-197: talimat eşleşmeleri (vadeli satırı başına; döviz satırı başına — islem_doviz_id), satırsız ve okunamayan talimatlar
    talimat_eslesme'ye (yalnız eklenir)."""
    ekle = ("INSERT INTO talimat_eslesme (calisma_id, islem_mutabakati_id, islem_doviz_id, dosya_id, durum, tutmayan, alanlar, hata) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)")
    for e in adim.eslesmeler:
        bag.execute(ekle, (calisma_id, satir_no[e.satir_no], None, e.dosya_id, e.durum, Jsonb(list(e.tutmayan)),
                           Jsonb(_talimat_alanlari(e.talimat)) if e.talimat else None, None))
    for e in adim.doviz_eslesmeler:
        bag.execute(ekle, (calisma_id, None, (doviz_satir_no or {})[e.satir_no], e.dosya_id, e.durum, Jsonb(list(e.tutmayan)),
                           Jsonb(_talimat_alanlari(e.talimat)) if e.talimat else None, None))
    for s in adim.satirsizlar:
        bag.execute(ekle, (calisma_id, None, None, s.dosya_id, "satirsiz", Jsonb([]), Jsonb(_talimat_alanlari(s.talimat)), None))
    for dosya_id, _, kod, neden in adim.okunamayan:
        bag.execute(ekle, (calisma_id, None, None, dosya_id, "okunamadi", Jsonb([]), None, Jsonb({"kod": kod, "neden": neden[:500]})))
