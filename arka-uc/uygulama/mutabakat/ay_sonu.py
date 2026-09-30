"""
Ay sonu kuralı (T-87) — Tuğçe (29.09): "ay sonunda bütün hesaplar denk olmalı, açık kalmamalı; geç gelen ekstreler tamamlanır".

Kural: ay sonu gününde zincirin SON onayı (üç kademede onaylayan, tek kademede hazırlayan — T-62), kapanışta bakılan günlerin
geçerli çalıştırmalarında bütün hesaplar denk değilse verilmez: 409 ay_sonu_acik_hesap (onaylar.onayla, 7. adım). Ara kademeler
engellenmez; düzeltme için gün yeniden çalıştırılırsa onlar olağan kuralla düşer. Karar sunucuda: ekran açık hesap sayısını gün
gövdesinden (aySonuAcikHesap) alır, kendisi saymaz ("denk = ok" varsayımı ekrana kopyalanmasın).

Tuğçe'nin 6 cevabı gelmedi; üç varsayım üç ayrı fonksiyonda durur, cevap gelince o fonksiyon değişir:
  1 ay sonu günü = ayın son iş günü                        → takvim.ay_sonu_gunu
  2 denk = motorun sonucu 'ok'; açıklamalı fark denk değil   → denk_mi
  3 önceki günler yalnız görünür; kapanışta bakılmaz         → kapanista_bakilan_gunler (değişirse kart ve ekran tablosu da)
Aynı karar başka yerde ikinci kez yazılmaz: kural, gün gövdesi ve ay sonu kartı (ay_karti.py) bunları çağırır.
Bilerek ayrı: takvimdeki ok / incelenecek sayıları motorun ham sonucudur (sayilar['ok']); "denk" yalnız kartta ve kuralda.
Kural etkin hesaplara bakar (motor yalnız etkin hesapları karşılaştırır): açık hesap kapatılınca gün yeniden hesaplanır ve
kapanabilir — açık soru (önerilen 7. soru), Tuğçe ve ürün sahibi karar verene kadar böyle.
Ay sonu GÜNCEL tatil listesiyle bulunur: liste değişirse ay sonu kayar; kapanmış günler yeniden değerlendirilmez.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import psycopg

from .. import takvim
from ..hatalar import UygulamaHatasi
from .gun import Gun
from .gun_durumu import gecerli_calisma


def denk_mi(sonuc: str) -> bool:
    """Denk = motorun sonucu 'ok' (T-87 varsayım 2) — Tuğçe 29.09 20:06 DOĞRULADI: "açıklamalı fark asla kabul edilmiyor, birebir
    tutmalı". Dikkat: 'ok' çalıştırmanın kendi toleransıyla çıkar (ayar `tolerans`, varsayılan
    0,00 = kuruşu kuruşuna); yönetici toleransı büyütürse küçük fark da 'ok' sayılır. İlk gün notlu OK (T-65) da 'ok'tur.
    Açıklama bilgisi gerekirse imza satıra genişler (fark_incelemesi) ve iki çağıran (ay_sonu_acik_hesaplari, ay_karti) satırı verir.
    Varsayım ekran metinlerine de yazılı ("OK olmadan kapanmaz"): cevap değişirse arayuz/src/i18n/ay.tr.ts başındaki listedeki
    anahtarlar (ve İngilizceleri) de değişir; 409 mesajı (ay_sonu_kapanisini_denetle) da."""
    return sonuc == "ok"


def kapanista_bakilan_gunler(ay_sonu: Gun, tatiller: Iterable[date]) -> list[Gun]:
    """Tuğçe'ye soruldu 29.09 (cevap bekleniyor); varsayım: önceki günlerin geç gelen belgeyle tamamlanması zorunlu değil, yalnız
    görünür (T-87 varsayım 3; soru 4): kapanışta yalnız ay sonu gününe bakılır. (Tuğçe 20:06: ay sonunu kimse onaylamıyor — ayrı ay
    onayı yok; kapanış ay sonu gününün son onayıdır.) `tatiller` bugün kullanılmıyor; cevap "önceki günler de" olursa
    ayın iş günlerini kurmak için gerekli. O gün kart (ay_karti) ve ekran tablosu da genişler; kartın açık sayısı ile gün
    gövdesinin aySonuAcikHesap'ı eşit kalmalı (test_ay_api: tuzak iddiası)."""
    return [ay_sonu]


def ay_sonu_acik_hesaplari(bag: psycopg.Connection, gun: Gun, tatiller: Iterable[date]) -> int | None:
    """Kapanışta bakılan günlerin geçerli çalıştırmalarında denk olmayan hesap sayısı. Günlerden birinin geçerli çalıştırması
    yoksa None: sayı bilinmiyor (çağıran bunu "kapanamaz" sayar, fail-closed)."""
    acik = 0
    for bakilan in kapanista_bakilan_gunler(gun, tatiller):
        calisma = gecerli_calisma(bag, bakilan)
        if calisma is None:
            return None
        sonuclar = bag.execute("SELECT sonuc FROM mutabakat WHERE calisma_id = %s", (calisma,)).fetchall()
        acik += sum(1 for (sonuc,) in sonuclar if not denk_mi(sonuc))
    return acik


def ay_sonu_durumu(acik: int | None, kapali: bool) -> str:
    """Ay sonu kartının durumu. acik: denk olmayan hesap sayısı, None = geçerli çalıştırma yok (henüz gelmemiş ay sonu da).
    Açık hesap varken gün kapalı olabilir (kural gelmeden önce kapanmış ya da tatil değişince ay sonu kaymış): durum yine
    'acik'tır, "tamam" sanılmaz; kart ayrıca "kapanmış" der."""
    if acik is None:
        return "karsilastirilmadi"
    if acik > 0:
        return "acik"
    return "tamam" if kapali else "denk_kapanmadi"


def ay_sonu_alanlari(bag: psycopg.Connection, gun: Gun) -> dict[str, object]:
    """Gün gövdesinin iki alanı (GET /api/gunler/{tarih} ve sıfırlama cevabı): aySonu (bool) ve aySonuAcikHesap (ay sonu
    gününde denk olmayan hesap sayısı; geçerli çalıştırma yoksa ya da gün ay sonu değilse None). Ekran onay adımında uyarır."""
    tatiller = takvim.tatiller(bag)
    ay_sonu = takvim.ay_sonu_mu(gun.tarih, tatiller)
    return {"aySonu": ay_sonu, "aySonuAcikHesap": ay_sonu_acik_hesaplari(bag, gun, tatiller) if ay_sonu else None}


def ay_sonu_kapanisini_denetle(bag: psycopg.Connection, gun: Gun) -> None:
    """Zincirin son onayından önce (onaylar.onayla, kilit ve "görülen çalıştırma" denetiminden SONRA): gün ay sonuysa ve bütün
    hesaplar denk değilse 409 ay_sonu_acik_hesap. Sayı bilinmiyorsa (kapanışta bakılan bir günün karşılaştırması yok) yine 409:
    bilinmeyen durumda gün kapanmaz. Ret INSERT'ten önce olduğu için denetim kaydına yazılmaz (öteki retler gibi)."""
    tatiller = takvim.tatiller(bag)
    if not takvim.ay_sonu_mu(gun.tarih, tatiller):
        return
    acik = ay_sonu_acik_hesaplari(bag, gun, tatiller)
    if acik is None:
        raise UygulamaHatasi(409, "ay_sonu_acik_hesap",
                             f"{gun.tarih:%d.%m.%Y} ay sonu günü: karşılaştırması olmayan gün var; ay sonu günü bütün hesaplar OK olmadan kapanamaz",
                             acikHesap=None, aySonuGunu=gun.tarih.isoformat())
    if acik > 0:
        raise UygulamaHatasi(409, "ay_sonu_acik_hesap",
                             f"{gun.tarih:%d.%m.%Y} ay sonu günü: {acik} hesap OK değil; ay sonu günü bütün hesaplar OK olmadan kapanamaz",
                             acikHesap=acik, aySonuGunu=gun.tarih.isoformat())
