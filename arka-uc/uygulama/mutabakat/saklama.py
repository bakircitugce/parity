"""
Mutabakatın veritabanı tarafı — beklenen hesaplar, günün dosyaları, okunanların saklanması, çalıştırmanın kaydı.

- Okunan her dosyanın satırları BİR KEZ saklanır (tbase_rapor_satiri, ekstre, ekstre_hareket); sonuç satırları
  kaynaklarına bağlanır: "bu kapanış hangi dosyanın hangi hücresinden geldi?" sorusunun cevabı veritabanında durur.
  Ekstrenin doğrulama durumu her çalıştırmada güncellenir (o anki geçmişe göre).
- Geçmiş (süreklilik denetimi için): saklanmış ekstrelerin IBAN, tarih, kapanış ve para birimi — yalnız dosyası hâlâ bir
  güne bağlı olanlar. Bir günün çalıştırması hiç yapılmadıysa o günün ekstreleri geçmişte yoktur; ertesi gün süreklilik
  denenemez ve DOĞRULANAMADI olur (yanlış OK değil). 🔴 GPT incelemesi (27.09.2026, S5): günden çıkarılan (geri çekilen)
  dosyanın ekstresi geçmişte kalıyor, doğrusu yüklense de ertesi günü bozuyordu; arşivde durur, hesaba girmez.
- Çalıştırma kaydı: günün önceki geçerli çalıştırması "geçersiz" olur, yenisi ve sonuçları yazılır (tek işlemde).
  Hesabın o anki adı sonuç satırına yazılır (hesap_adi, göç 0010): ana liste sonradan değişse de rapor ve kanıt paketi
  aynı kalır (GPT S7).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import psycopg
from psycopg.types.json import Jsonb

from ..okuyucular.ekstre import Ekstre
from ..okuyucular.tbase import RaporOkumasi
from .gun import Gun
from .kapsam import BeklenenHesap, GunBelgesi
from .karsilastirma import GunSonucu


@dataclass(frozen=True)
class GecmisEkstre:
    iban: str
    tarih: date
    kapanis: Decimal
    para_birimi: str  # GPT S4: önceki ekstre başka para birimindeyse süreklilik denenmez


def beklenen_hesaplar(bag: psycopg.Connection, sirket_id: int) -> list[BeklenenHesap]:
    """Şirketin beklenen (etkin) hesapları — günün listesi yalnız kendi şirketinin hesaplarıdır (T-36)."""
    satirlar = bag.execute("SELECT id, kisa_ad, iban, para_birimi FROM hesap WHERE etkin AND sirket_id = %s ORDER BY id", (sirket_id,)).fetchall()
    return [BeklenenHesap(kimlik, ad or iban, iban, pb) for kimlik, ad, iban, pb in satirlar]


def baska_sirketlerin_hesaplari(bag: psycopg.Connection, sirket_id: int) -> dict[str, str]:
    """Öteki şirketlerin hesapları: IBAN → şirket kodu. Günün dosyalarında görülürse "listede olmayan hesap" değil,
    "başka şirketin hesabı" uyarısı olur (T-36)."""
    return dict(bag.execute("SELECT h.iban, s.kod FROM hesap h JOIN sirket s ON s.id = h.sirket_id WHERE h.sirket_id <> %s", (sirket_id,)).fetchall())


def gun_dosyalari(bag: psycopg.Connection, gun: Gun) -> list[tuple[int, str, str, bytes]]:
    """(dosya no, ad, özet, içerik) — güne eklenme sırasıyla."""
    return [(k, ad, ozet, bytes(icerik)) for k, ad, ozet, icerik in bag.execute(
        "SELECT d.id, d.ad, d.ozet, d.icerik FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id WHERE g.sirket_id = %s AND g.tarih = %s "
        "ORDER BY g.eklendi, d.id", (gun.sirket_id, gun.tarih)).fetchall()]


def gecmis(bag: psycopg.Connection) -> list[GecmisEkstre]:
    """Saklanmış ekstrelerden dosyası hâlâ bir güne bağlı olanlar (günden çıkarılan dosya geçmişte değildir — GPT S5);
    çatışmada insanın seçmediği belge dışarıda (ertesi günün sürekliliği seçilene göre)."""
    return [GecmisEkstre(i, t, k, pb) for i, t, k, pb in bag.execute(
        "SELECT e.iban, e.tarih, e.kapanis, e.para_birimi FROM ekstre e "
        "WHERE EXISTS (SELECT 1 FROM gun_dosyasi g WHERE g.dosya_id = e.dosya_id) "
        "AND NOT EXISTS (SELECT 1 FROM gun_secimi s WHERE s.tarih = e.tarih AND s.iban = e.iban AND s.dosya_id <> e.dosya_id)").fetchall()]
    # Geçmiş şirketle süzülmez: bir IBAN tek şirketindir; öteki şirketin ekstresi bu şirketin hesabıyla zaten eşleşmez.


def en_eski_ekstre_tarihi(bag: psycopg.Connection, *, gun: Gun | None = None, dosya_id: int | None = None) -> date | None:
    """Saklanmış ekstrelerin en eski tarihi — günün dosyalarındakiler ya da bir dosyadakiler; hiç saklanmadıysa None.
    Bağımlı günleri bulmak için (GPT Y2): 23 tarihli ekstre 25'e yüklenmişse 24 etkilenir."""
    if dosya_id is not None:
        return bag.execute("SELECT min(tarih) FROM ekstre WHERE dosya_id = %s", (dosya_id,)).fetchone()[0]
    assert gun is not None
    return bag.execute("SELECT min(e.tarih) FROM ekstre e JOIN gun_dosyasi g ON g.dosya_id = e.dosya_id WHERE g.sirket_id = %s AND g.tarih = %s",
                       (gun.sirket_id, gun.tarih)).fetchone()[0]


def raporu_sakla(bag: psycopg.Connection, dosya_id: int, okuma: RaporOkumasi, hesap_no: dict[str, int]) -> dict[int, int]:
    """Rapor satırlarını (bir kez) saklar; satır numarası → kayıt numarası."""
    var = dict(bag.execute("SELECT satir_no, id FROM tbase_rapor_satiri WHERE dosya_id = %s", (dosya_id,)).fetchall())
    if var:
        return var
    for s in okuma.satirlar:
        var[s.satir_no] = bag.execute(
            "INSERT INTO tbase_rapor_satiri (dosya_id, satir_no, sirket_metni, banka_metni, sube_metni, sap_hesap_no, iban, tarih, "
            "para_birimi, sap_kapanis, tbase_kapanis, hesap_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (dosya_id, s.satir_no, s.sirket[:200], s.banka[:200], s.sube[:200], s.sap_hesap_no[:50], s.iban, s.tarih, s.para_birimi,
             s.sap, s.tbase, hesap_no.get(s.iban)),
        ).fetchone()[0]
    return var


def ekstreyi_sakla(bag: psycopg.Connection, dosya_id: int, sira: int, belge: GunBelgesi, hesap_no: dict[str, int]) -> int:
    """Ekstreyi (bir kez) saklar, doğrulamasını günceller; kayıt numarasını döner."""
    e: Ekstre = belge.ekstre
    notu = belge.dogrulama.ozet()[:1000]
    var = bag.execute("SELECT id FROM ekstre WHERE dosya_id = %s AND sira = %s", (dosya_id, sira)).fetchone()
    if var:
        bag.execute("UPDATE ekstre SET dogrulama = %s, dogrulama_notu = %s WHERE id = %s", (belge.dogrulama.sonuc, notu, var[0]))
        return var[0]
    kaynak = Jsonb({ad: [k.satir, k.sutun] for ad, k in e.kaynaklar.items()})
    kimlik = bag.execute(
        "INSERT INTO ekstre (dosya_id, sira, hesap_id, iban, tarih, para_birimi, acilis, kapanis, hareket_sayisi, banka_borc_toplami, "
        "banka_alacak_toplami, okuyucu, dogrulama, dogrulama_notu, kaynak) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "RETURNING id",
        (dosya_id, sira, hesap_no.get(e.iban), e.iban, e.tarih, e.para_birimi, e.acilis, e.kapanis, len(e.hareketler),
         e.banka_borc_toplami, e.banka_alacak_toplami, e.okuyucu, belge.dogrulama.sonuc, notu, kaynak),
    ).fetchone()[0]
    for h in e.hareketler:
        bag.execute(
            "INSERT INTO ekstre_hareket (ekstre_id, sira, islem_tarihi, valor_tarihi, aciklama, referans, tutar, bakiye, kaynak) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (kimlik, h.sira, h.islem_tarihi, h.valor_tarihi, h.aciklama[:500], h.referans[:100], h.tutar, h.bakiye,
             Jsonb([h.kaynak.satir, h.kaynak.sutun])),
        )
    return kimlik


def calismayi_kaydet(bag: psycopg.Connection, gun: Gun, sonuc: GunSonucu, ayar: dict[str, object], dosya_ozetleri: list[str],
                     kullanici_id: int, rapor_satiri_no: dict[int, int], ekstre_no: dict[int, int], neden: str = "yeniden çalıştırıldı") -> int:
    """Günün önceki geçerli çalıştırmasını geçersiz kılar, yenisini ve sonuçlarını yazar; çalıştırma numarasını döner.
    `rapor_satiri_no`: rapor satır numarası → kayıt; `ekstre_no`: id(GunBelgesi) → ekstre kaydı."""
    assert sonuc.tarih == gun.tarih
    bag.execute("UPDATE mutabakat_calismasi SET durum = 'gecersiz', gecersiz_nedeni = %s WHERE sirket_id = %s AND tarih = %s AND durum = 'gecerli'",
                (neden[:200], gun.sirket_id, gun.tarih))
    uyarilar = Jsonb([u.kayit() for u in sonuc.uyarilar])  # okunamayan dosyada dosya adı ve hata kodu da (T-96, kapsam.Uyari)
    calisma = bag.execute(
        "INSERT INTO mutabakat_calismasi (sirket_id, tarih, ayarlar, dosya_ozetleri, baslatan_id, uyarilar, rapor_dosyasi) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (gun.sirket_id, gun.tarih, Jsonb(ayar), Jsonb(dosya_ozetleri), kullanici_id, uyarilar, sonuc.rapor_dosyasi),
    ).fetchone()[0]
    for s in sonuc.sonuclar:
        bag.execute(
            "INSERT INTO mutabakat (calisma_id, hesap_id, hesap_adi, para_birimi, sap_kapanis, tbase_kapanis, banka_kapanis, sonuc, "
            "fark_banka_sap, fark_banka_tbase, fark_tbase_sap, tutmayan, sebep, ayrinti, tbase_satiri_id, ekstre_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (calisma, s.hesap.kimlik, s.hesap.ad, s.hesap.para_birimi, s.sap, s.tbase, s.banka, s.sonuc, s.fark_banka_sap,
             s.fark_banka_tbase, s.fark_tbase_sap, s.tutmayan, s.sebep[:1000], Jsonb(s.ayrinti),
             rapor_satiri_no.get(s.rapor_satiri.satir_no) if s.rapor_satiri else None, ekstre_no.get(id(s.belge)) if s.belge else None),
        )
    return calisma
