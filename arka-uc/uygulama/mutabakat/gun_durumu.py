"""
Günün durumu (T-16) — OK'lar, kapanış ve günü bozan değişiklikler. Gün = şirket + tarih (T-36, mutabakat/gun.py).

- OK: Hazine ve Muhasebe'den "bilgi aldım" teyidi (T-120; eskiden "kayıtlarım tamam" bildirimi ve karşılaştırmanın ön şartıydı).
  İki ekibin satırı da geçerliyse teyit vardır (teyit.py). Karşılaştırma teyidi beklemez; günü kapatan onay zincirinin ilk adımı
  ister (onaylar.py → 409 teyit_eksik).
- Kapanış: günün geçerli çalıştırması son kademede (üç kademede onaylayan, tek kademede hazırlayan — T-62) onaylandıysa gün
  KAPALIDIR: dosyası, OK'ları ve sonucu
  değiştirilemez; ayar ya da hesap listesi değişse bile yeniden hesaplanmaz (sonuç o günün ayarlarıyla kayıtlı).
- Günü bozan değişiklik (dosya eklendi/çıkarıldı, OK geri alındı, gün sıfırlandı): günün geçerli OK'ları düşer (dosya
  değiştiyse) ve geçerli çalıştırma "geçersiz" olur — onayları da onunla birlikte geçersizdir. Her düşme denetim kaydına yazılır.
  Dosya değişince düşmenin nedeni DOSYA_DEGISTI'dir: ekran teyidin bu yüzden düştüğünü buradan bilir (teyit.teyit_dustu_mu).
- Gün kilidi (T-28): günü değiştiren her işlem, denetimden (kapalı mı, sıra kimde) ÖNCE günü kilitler; kilit işlem
  (transaction) bitene kadar sürer. Aynı güne aynı anda gelen iki işlem sırayla yürür; ikincisi birincinin sonucunu görür.
  Kilidi alan yollar: kapaliysa_dur (dosya, OK, belge seçimi, günü sıfırlama), calistir, onayla, geri_gonder, gunu_yenile.
- Ayar kilidi (GPT S6): gün kilidini alan her yol önce ayar/hesap listesi kilidini PAYLAŞIMLI alır; ayar ya da hesap
  listesini değiştiren yol aynı kilidi TEKİL alır. Böylece ilk kez hesaplanan ama henüz kaydedilmemiş bir gün, ayar
  değişikliğinin "yenilenecek günler" listesinden kaçamaz: ayar değişikliği hesaplama kaydedilene kadar bekler, sonra
  o günü de yeni ayarla yeniler.
- Zincir kilidi (GPT Y5): günü değiştiren BÜTÜN işlemler, hangi gün olursa olsun, tek bir tekil kilit altında sırayla
  yürür. Bir günün hesabı başka günleri de yenileyebildiği ve iki gün aynı belgeyi paylaşabildiği için gün kilitleri
  tek başına döngüyü önlemiyordu (24 ↔ 25 arasında satır kilidi çevrimi, kilitlenme). Sıra her yolda aynı:
  ayar (paylaşımlı) → zincir (tekil) → gün. Kullanım ölçeği (birkaç kişi, saniyelik işlemler) buna elverir.
- Şirket (T-36): aynı tarihte iki şirketin günü iki ayrı gündür — birinin dosyası, OK'si, onayı ötekini düşürmez; sorgular
  şirketle süzülür, gün kilidi şirket + tarihe alınır.
"""

from __future__ import annotations

import psycopg

from .. import denetim
from ..kullanicilar import Kullanici
from .gun import Gun

EKIPLER = ("hazine", "muhasebe")
# Günün dosyaları değişince (eklendi / çıkarıldı) gunu_boz'un nedeni. Tek yerde: teyit.teyit_dustu_mu düşen satırı bu metinle tanır
# (ekran "dosyalar değişti, teyit düştü" der); çağıran yazıyı kendisi yazarsa iki yer ayrışır ve uyarı sessizce kaybolur.
DOSYA_DEGISTI = "günün dosyaları değişti"
# Danışma kilidinin ad alanı: gün kilitleri başka kilitlerle karışmasın (göç kilidi goc.py'de, tek anahtarlı ayrı alanda)
_GUN_KILIDI = 7301
_AYAR_KILIDI = 7302  # ayar ve hesap listesi: hesaplama paylaşımlı, değişiklik tekil (GPT S6)
_ZINCIR_KILIDI = 7303  # günü değiştiren bütün işlemler tek sırada (GPT Y5)


class GunKapali(ValueError):
    """Gün son onayla kapanmış; değiştirilemez."""


def _gun_anahtari(gun: Gun) -> int:
    """Şirket + tarihi tek int4 anahtara sıkıştırır (şirket no × 10^6 + gün sırası): 2147 şirkete ve 2738 yılına kadar taşar
    (int4 üst sınırı); ölçek bunun çok altında."""
    return gun.sirket_id * 1_000_000 + gun.tarih.toordinal()


def gunu_kilitle(bag: psycopg.Connection, gun: Gun) -> None:
    """Günü bu işlem bitene kadar kilitler (commit ya da geri alma bırakır). Başka bir işlem aynı günü tutuyorsa bekler.

    🔴 27.09.2026 (T-28): kilit yokken "kapalı mı / sıra kimde" denetimi ile değişiklik arasına başka bir işlem girebiliyordu:
    son onay ile geri gönderme aynı anda gelince kapanmış günün sonucu geçersiz kalabiliyordu (kapanan gün yeniden açılıyordu).
    """
    bag.execute("SELECT pg_advisory_xact_lock_shared(%s, %s)", (_AYAR_KILIDI, 0))  # GPT S6: ayar değişikliğiyle sıralanır
    bag.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_ZINCIR_KILIDI, 0))  # GPT Y5: zincirleme hesaplar kilitlenemesin
    bag.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_GUN_KILIDI, _gun_anahtari(gun)))


def ayarlari_kilitle(bag: psycopg.Connection) -> None:
    """Ayar ya da hesap listesini DEĞİŞTİREN yol: süren hesaplamalar kaydedilene kadar bekler, bitene kadar yenisi başlamaz.
    🔴 GPT incelemesi (27.09.2026, S6): ilk hesaplama sürerken ayar değişince "yenilenecek günler" listesinde o gün yoktu;
    hesaplama eski ayarla kaydedilip geçerli kalıyordu."""
    bag.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_AYAR_KILIDI, 0))


def gecerli_calisma(bag: psycopg.Connection, gun: Gun) -> int | None:
    satir = bag.execute("SELECT id FROM mutabakat_calismasi WHERE sirket_id = %s AND tarih = %s AND durum = 'gecerli'",
                        (gun.sirket_id, gun.tarih)).fetchone()
    return satir[0] if satir else None


def gun_kapali_mi(bag: psycopg.Connection, gun: Gun) -> bool:
    """Geçerli çalıştırmanın zinciri tamamlandıysa gün kapalıdır: üç kademede onaylayanın, tek kademede (T-62; çalıştırmanın ayar
    özetinde onay_kademesi = 'tek') hazırlayanın onayı."""
    return bag.execute(
        "SELECT EXISTS (SELECT 1 FROM onay o JOIN mutabakat_calismasi c ON c.id = o.calisma_id "
        "WHERE c.sirket_id = %s AND c.tarih = %s AND c.durum = 'gecerli' "
        "AND o.kademe = CASE WHEN c.ayarlar ->> 'onay_kademesi' = 'tek' THEN 'hazirlayan' ELSE 'onaylayan' END)",
        (gun.sirket_id, gun.tarih)).fetchone()[0]


def kapaliysa_dur(bag: psycopg.Connection, gun: Gun) -> None:
    """Günü DEĞİŞTİREN yolların kapısı: önce günü kilitler (işlem sonuna kadar), sonra kapalıysa durdurur."""
    gunu_kilitle(bag, gun)
    if gun_kapali_mi(bag, gun):
        raise GunKapali(f"{gun.sirket_kodu} {gun.tarih:%d.%m.%Y} son onayla kapandı; değiştirilemez")


def gecerli_oklar(bag: psycopg.Connection, gun: Gun) -> dict[str, dict[str, object]]:
    """Günün geçerli OK'leri (teyit, T-120): ekip → bildiren, kaydedildi, kaydeden (kimlik: kullanıcı adı), kaydedenAdSoyad (T-89:
    kayıt anındaki ad soyad; boş: eski kayıt ya da adı yoktu — rapor kişiyi bundan yazar)."""
    satirlar = bag.execute(
        "SELECT o.ekip, o.bildiren, o.kaydedildi, k.kullanici_adi, o.kaydeden_ad_soyad FROM gun_ok o LEFT JOIN kullanici k ON k.id = o.kaydeden_id "
        "WHERE o.sirket_id = %s AND o.tarih = %s AND o.durum = 'gecerli'", (gun.sirket_id, gun.tarih)).fetchall()
    return {ekip: {"bildiren": b, "kaydedildi": z.isoformat(), "kaydeden": k or "", "kaydedenAdSoyad": a} for ekip, b, z, k, a in satirlar}


def calismayi_bozar(bag: psycopg.Connection, gun: Gun, neden: str) -> int | None:
    """Günün geçerli çalıştırmasını geçersiz kılar (onaylarıyla); geçersiz olan çalıştırmanın numarası."""
    satir = bag.execute("UPDATE mutabakat_calismasi SET durum = 'gecersiz', gecersiz_nedeni = %s WHERE sirket_id = %s AND tarih = %s "
                        "AND durum = 'gecerli' RETURNING id", (neden[:200], gun.sirket_id, gun.tarih)).fetchone()
    return satir[0] if satir else None


def gunu_boz(bag: psycopg.Connection, gun: Gun, neden: str, kullanici: Kullanici, adres: str = "",
             oklar_da: bool = True) -> tuple[list[str], int | None]:
    """Günün OK'larını (istenirse) düşürür ve geçerli çalıştırmasını geçersiz kılar; bir şey düştüyse denetim kaydı yazar.
    Dönen: (düşen OK'lerin ekipleri, geçersiz kılınan çalıştırmanın numarası ya da None). Günü sıfırlamanın denetim kaydı
    sayılarını buradan alır: önceden sayılan değil, gerçekten düşen."""
    dusen_ok = [e for (e,) in bag.execute(
        "UPDATE gun_ok SET durum = 'dustu', dusme_nedeni = %s WHERE sirket_id = %s AND tarih = %s AND durum = 'gecerli' RETURNING ekip",
        (neden[:200], gun.sirket_id, gun.tarih)).fetchall()] if oklar_da else []
    dusen_calisma = calismayi_bozar(bag, gun, neden)
    if dusen_ok or dusen_calisma:
        denetim.yaz(bag, "gun_bozuldu", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                    ayrinti={**gun.denetim(), "neden": neden, "dusen_oklar": dusen_ok, "gecersiz_calisma": dusen_calisma}, adres=adres)
    return dusen_ok, dusen_calisma
