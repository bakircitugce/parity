"""
Giriş denemesi sayacı — kullanıcı adına göre, hesap var olsun olmasın aynı kural: art arda hatalı denemede ad kilitlenir.

🔴 GPT incelemesi (27.09.2026, R5): kilit yalnız var olan hesaplarda işliyordu; eşikten sonraki "kilitli" cevabı
hesabın varlığını ele veriyordu. Artık olmayan bir ad da aynı sayıda denemeden sonra aynı "kilitli" cevabını alır.
Ad küçük harfe çevrilip SHA-256 özetiyle tutulur: denenen adlar (belki yanlışlıkla yazılmış şifreler) tabloda okunmaz.
Bir günden eski ve kilidi bitmiş kayıtlar her denemede temizlenir.
"""

from __future__ import annotations

import hashlib

import psycopg


def _ozet(kullanici_adi: str) -> str:
    return hashlib.sha256(kullanici_adi.strip().lower().encode("utf-8")).hexdigest()


def kilitli_mi(bag: psycopg.Connection, kullanici_adi: str) -> bool:
    """Ad şu an kilitli mi? (Eski kayıtları temizler; satırı işlem boyunca kilitler.)"""
    # Temizlik başka bir girişin o an kilitlediği satırı beklemez (SKIP LOCKED): eşzamanlı girişler birbirini tıkamaz
    bag.execute(
        "DELETE FROM giris_denemesi WHERE ad_ozeti IN (SELECT ad_ozeti FROM giris_denemesi "
        "WHERE son_deneme < now() - interval '1 day' AND (kilitli_bitis IS NULL OR kilitli_bitis < now()) FOR UPDATE SKIP LOCKED)"
    )
    satir = bag.execute(
        "SELECT kilitli_bitis IS NOT NULL AND kilitli_bitis > now() FROM giris_denemesi WHERE ad_ozeti = %s FOR UPDATE",
        (_ozet(kullanici_adi),),
    ).fetchone()
    return bool(satir and satir[0])


def hatali_isle(bag: psycopg.Connection, kullanici_adi: str, esik: int, kilit_dk: int) -> bool:
    """Hatalı denemeyi sayar; süresi bitmiş kilit varsa sayaç baştan başlar. Eşiğe ulaşıldıysa kilitler ve True döner."""
    ozet = _ozet(kullanici_adi)
    hatali = bag.execute(
        "INSERT INTO giris_denemesi (ad_ozeti, hatali, son_deneme) VALUES (%s, 1, now()) "
        "ON CONFLICT (ad_ozeti) DO UPDATE SET "
        "hatali = CASE WHEN giris_denemesi.kilitli_bitis IS NOT NULL AND giris_denemesi.kilitli_bitis <= now() "
        "THEN 1 ELSE giris_denemesi.hatali + 1 END, "
        "kilitli_bitis = CASE WHEN giris_denemesi.kilitli_bitis IS NOT NULL AND giris_denemesi.kilitli_bitis <= now() "
        "THEN NULL ELSE giris_denemesi.kilitli_bitis END, "
        "son_deneme = now() RETURNING hatali",
        (ozet,),
    ).fetchone()[0]
    if hatali >= esik:
        bag.execute("UPDATE giris_denemesi SET kilitli_bitis = now() + make_interval(mins => %s) WHERE ad_ozeti = %s", (kilit_dk, ozet))
        return True
    return False


def basarili_isle(bag: psycopg.Connection, kullanici_adi: str) -> None:
    """Başarılı girişte adın sayacı silinir."""
    bag.execute("DELETE FROM giris_denemesi WHERE ad_ozeti = %s", (_ozet(kullanici_adi),))
