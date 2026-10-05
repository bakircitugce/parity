"""
Hangi e-posta alınır (T-135) — gönderen süzgeci, maskeli alan adı ve "bu e-posta daha önce yüklendi mi".

- Gönderen süzgeci: günün şirketinin ETKİN hesaplarının posta_gondericisi kolonu (hesap listesi; birden çok yazım "|"). Kural sabah
  toplamanınkiyle (mutabakat/toplama_api.py) AYNI: gönderen adresinin içinde küçük harfle aranır, alan adı da yeter. İki ayrı kural
  olsaydı panel "e-posta bulundu" derken tek tuş o e-postayı almayabilirdi. Listede hiç gönderici yoksa hiçbir e-posta alınmaz.
- Maskeli alan adı: günlükte, denetim kaydında ve ekranda yalnız "***@alan.adi" — adresin kişi kısmı yazılmaz (gizlilik).
- Daha önce yüklendi mi (İnternet ileti kimliğiyle; eposta.mesaj_kimligi — elle yüklenen e-posta da sayılır):
    yeni         hiç görülmedi → kaydedilir ve yüklenir
    bu_gunde     belgeleri bu güne bağlı (ikinci başlatma ya da elle yüklenmişti) → yüklenmez; gün klasöründe yoksa kaydedilir
    baska_gunde  belgeleri bu şirketin BAŞKA bir gününe bağlı → ne kaydedilir ne yüklenir: e-posta iki güne birden girmez. Hangi
                 günün olduğuna içindeki ekstrenin sahibi karar verir (T-168, gun_karari.py); iki günün ekstresini taşıyan ya da
                 tarihsiz e-postayı önce başlatılan gün alır.
    belgesiz     görüldü ama güne girecek belgesi yok (imza görseli, tanınmayan ek) → yeniden yüklemek bir şey değiştirmez; kaydedilir
    yeniden      belgeleri var ama bu şirketin hiçbir gününe bağlı değil (gün sıfırlandı) → yeniden yüklenir
  İleti kimliği yoksa (kurum içinden gelen bazı e-postalar) e-posta dosyasının içerik özetiyle bakılır: gün klasöründeki dosya ikinci
  başlatmada yeniden yazılmaz, baytları aynıdır — yükleme yolu da aynı içeriği bir kez saklar (dosyalar.py). İkisi de yoksa "yeni".
"""

from __future__ import annotations

import psycopg

from ..mutabakat.gun import Gun

YENI, BU_GUNDE, BASKA_GUNDE, BELGESIZ, YENIDEN = "yeni", "bu_gunde", "baska_gunde", "belgesiz", "yeniden"
YUKLENECEK = (YENI, YENIDEN)
KAYDEDILECEK = (YENI, YENIDEN, BU_GUNDE, BELGESIZ)


def gondericiler(bag: psycopg.Connection, gun: Gun) -> tuple[str, ...]:
    """Günün şirketinin etkin hesaplarındaki gönderici yazımları (küçük harf, tekrarsız, sıralı)."""
    satirlar = bag.execute("SELECT posta_gondericisi FROM hesap WHERE etkin AND sirket_id = %s", (gun.sirket_id,)).fetchall()
    return tuple(sorted({g.strip().lower() for (deger,) in satirlar for g in (deger or "").split("|") if g.strip()}))


def eslesir(adres: str, liste: tuple[str, ...]) -> bool:
    """Gönderen adres listedeki yazımlardan birini içeriyor mu (küçük harfle; sabah toplamanın kuralı)."""
    kucuk = adres.strip().lower()
    return bool(kucuk) and any(g in kucuk for g in liste)


def alan_adi(adres: str) -> str:
    """"Bilgi@Banka.com.tr" → "banka.com.tr"; @ yoksa boş."""
    return adres.rsplit("@", 1)[-1].strip().lower() if "@" in adres else ""


def maskeli_alan(adres: str) -> str:
    """Günlüğe ve ekrana yazılabilen gönderen: "***@banka.com.tr" (alan adı yoksa "***")."""
    alan = alan_adi(adres)
    return f"***@{alan}" if alan else "***"


def onceki_durum(bag: psycopg.Connection, gun: Gun, kimlik: str, ozet: str = "") -> str:
    """E-postanın bu gün için durumu: ileti kimliğiyle, o yoksa e-posta dosyasının içerik özetiyle (SHA-256; bkz. dosya başı)."""
    if kimlik:
        kosul, deger = "e.mesaj_kimligi = %(k)s", kimlik
    elif ozet:
        kosul, deger = "f.ozet = %(k)s", ozet
    else:
        return YENI
    belgeli, bu_gunde, baska_gunde, sayi = bag.execute(
        "SELECT bool_or(p.tur IN ('tbase_raporu', 'ekstre')), bool_or(g.sirket_id = %(s)s AND g.tarih = %(t)s), "
        "bool_or(g.sirket_id = %(s)s AND g.tarih <> %(t)s), count(DISTINCT e.dosya_id) "
        "FROM eposta e JOIN dosya f ON f.id = e.dosya_id LEFT JOIN dosya p ON p.ust_dosya_id = e.dosya_id "
        f"LEFT JOIN gun_dosyasi g ON g.dosya_id = p.id WHERE {kosul}", {"s": gun.sirket_id, "t": gun.tarih, "k": deger}).fetchone()
    if not sayi:
        return YENI
    if bu_gunde:
        return BU_GUNDE
    if baska_gunde:
        return BASKA_GUNDE
    return YENIDEN if belgeli else BELGESIZ
