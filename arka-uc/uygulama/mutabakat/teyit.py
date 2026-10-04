"""
Hazine ve muhasebe teyidi (T-120, T-60'ı da kapatır; ürün sahibi 03.10 gece: "evet böyle yap") — eski "OK" adımının yeni anlamı.

Tuğçe'nin gerçek akışı (03.10): hazine ve muhasebeye Teams'ten soruyor ya da cevap e-postayla geliyor; önceki günü mutabık ettiği
için o ekiplerin işi çoktan bitmiş oluyor. OK adımı bu yüzden "o taraftan bilgi aldım" teyididir:
- Tek tık: yalnız nereden (Teams / E-posta) seçilir; kim ve ne zaman kendiliğinden yazılır. Serbest "bildiren" yazısı istenmez.
- Veri: mevcut gun_ok tablosu (göç 0006; yeni göç yok). Teyit İKİ ekibin satırını TEK işlemde yazar, `bildiren` alanı kaynağın
  kodunu taşır ('teams' | 'eposta'). "İki ekibin satırı da geçerli" kuralı (gun_durumu.gecerli_oklar) değişmez. Eski uç
  (onay_api.py: POST /ok {ekip, bildiren}) çalışmaya devam eder; onun satırında kaynak yoktur (None), serbest yazısı not olarak görünür.
- Karşılaştırma teyidi BEKLEMEZ (calistirma.py); yeniden hesaplama da beklemez. Teyit yalnız günü kapatmadan önce şarttır: onay
  zincirinin İLK adımı (tek kademede "Günü kapat") teyitsiz 409 teyit_eksik (onaylar.py → teyidi_denetle). Sonraki kademeler ilk
  adımdan sonra gelir; teyit geri alınırsa gün bozulur (geçerli sonuç onaylarıyla düşer) — bugünkü OK davranışı korunur.
- Dosya değişince teyit düşer (gun_durumu.gunu_boz, neden DOSYA_DEGISTI); ekran bunu gün gövdesindeki `teyitDustu` ile açıkça söyler
  ("yeniden işaretleyin").
- Geri alma tek tık: iki ekip satırı birden düşer. Kapalı günde teyit verilemez, geri alınamaz (409 gun_kapali). İkisi de denetim
  kaydına yazılır (teyit_verildi, teyit_geri_alindi) — aynı veritabanı işleminde, kural 21.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from .gun import Gun
from .gun_durumu import DOSYA_DEGISTI, EKIPLER, GunKapali, gecerli_oklar, gunu_boz, kapaliysa_dur

KAYNAKLAR = ("teams", "eposta")  # nereden bilgi alındı; ekranda ve raporda adları sözlükte (teyitKaynagi, etiketler.TEYIT_KAYNAGI)
Oklar = Mapping[str, Mapping[str, object]]


def teyit_var_mi(oklar: Oklar) -> bool:
    """İki ekibin (hazine, muhasebe) geçerli satırı da var mı — teyidin tek kuralı (gecerli_oklar'ın çıktısı üzerinde)."""
    return all(ekip in oklar for ekip in EKIPLER)


def teyit_ozeti(oklar: Oklar) -> dict[str, object] | None:
    """Teyit yoksa None. Varsa nereden, kim, ne zaman: iki satırdan SONRA kaydedilenden (teyidi tamamlayan; tek tıkla verilende iki
    satır aynıdır). Eski serbest yazılı OK'de kaynak None, yazısı `not`ta (kullanıcının girdiği veri; çevrilmez)."""
    if not teyit_var_mi(oklar):
        return None
    son = max((oklar[e] for e in EKIPLER), key=lambda ok: datetime.fromisoformat(str(ok["kaydedildi"])))
    bildiren = str(son["bildiren"])
    kaynak = bildiren if bildiren in KAYNAKLAR else None
    return {"kaynak": kaynak, "not": None if kaynak else bildiren, "kaydeden": son["kaydeden"], "kaydedildi": son["kaydedildi"]}


def teyit_dustu_mu(bag: psycopg.Connection, gun: Gun, oklar: Oklar) -> bool:
    """Teyit şu an yok VE günün son OK satırı dosyalar değiştiği için düştü mü (ekran: "dosyalar değişti, teyit düştü — yeniden
    işaretleyin"). Geri alınan ya da gün sıfırlanınca düşen teyit için False: onu kişinin kendisi yaptı."""
    if teyit_var_mi(oklar):
        return False
    son = bag.execute("SELECT durum, dusme_nedeni FROM gun_ok WHERE sirket_id = %s AND tarih = %s ORDER BY id DESC LIMIT 1",
                      (gun.sirket_id, gun.tarih)).fetchone()
    return son is not None and son[0] == "dustu" and son[1] == DOSYA_DEGISTI


def teyit_alanlari(bag: psycopg.Connection, gun: Gun, oklar: Oklar) -> dict[str, object]:
    """Gün gövdesinin teyit alanları (GET /api/gunler/{tarih}, sıfırlama ve teyit cevabı): `teyit` (özet ya da None), `teyitDustu`."""
    return {"teyit": teyit_ozeti(oklar), "teyitDustu": teyit_dustu_mu(bag, gun, oklar)}


def teyidi_denetle(bag: psycopg.Connection, gun: Gun) -> None:
    """Günü kapatan zincirin ilk onayından önce: teyit yoksa 409 teyit_eksik (ret denetim kaydına yazılmaz; onaylar.py)."""
    if not teyit_var_mi(gecerli_oklar(bag, gun)):
        raise UygulamaHatasi(409, "teyit_eksik", "Hazine ve muhasebeden bilgi alındığı işaretlenmeden gün kapatılamaz")


def _kapaliysa_409(bag: psycopg.Connection, gun: Gun) -> None:
    """Önce günü kilitler (işlem sonuna kadar; T-28), kapalıysa 409 gun_kapali — dosya ve OK uçlarıyla aynı kapı."""
    try:
        kapaliysa_dur(bag, gun)
    except GunKapali as hata:
        raise UygulamaHatasi(409, "gun_kapali", str(hata)) from None


def teyit_ver(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, kaynak: str, adres: str = "") -> list[str]:
    """İki ekibin teyidini tek işlemde yazar (yalnız geçerli satırı olmayan ekip; eski uçla yarım kalmış gün tamamlanır); yazılan
    ekipler. Kaydetme (commit) çağıranın işidir. Sıra: kaynak (422) → kilit ve kapalı gün (409) → zaten var (409)."""
    if kaynak not in KAYNAKLAR:
        raise UygulamaHatasi(422, "kaynak_gecersiz", "Nereden: teams ya da eposta olmalı")
    _kapaliysa_409(bag, gun)
    eksik = [e for e in EKIPLER if e not in gecerli_oklar(bag, gun)]
    if not eksik:
        raise UygulamaHatasi(409, "teyit_zaten_var", "Hazine ve muhasebe teyidi zaten kayıtlı; değiştirmek için önce geri alın")
    ozetler = [o for (o,) in bag.execute("SELECT d.ozet FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id WHERE g.sirket_id = %s "
                                          "AND g.tarih = %s ORDER BY d.id", (gun.sirket_id, gun.tarih)).fetchall()]
    for ekip in eksik:  # T-89: kaydedenin o anki ad soyadı kayda (rapor kişiyi bundan yazar)
        bag.execute("INSERT INTO gun_ok (sirket_id, tarih, ekip, bildiren, kaydeden_id, dosya_ozetleri, kaydeden_ad_soyad) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)", (gun.sirket_id, gun.tarih, ekip, kaynak, kullanici.id, Jsonb(ozetler),
                                                         kullanici.ad_soyad[:200]))
    denetim.yaz(bag, "teyit_verildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "kaynak": kaynak, "ekipler": eksik, "dosya_sayisi": len(ozetler)}, adres=adres)
    return eksik


def teyit_geri_al(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str = "") -> list[str]:
    """Teyidi geri alır: iki ekibin geçerli satırı birden düşer; günün geçerli sonucu onaylarıyla geçersiz olur (gunu_boz — bugünkü
    OK geri alma davranışı). Düşen ekipler; hiç geçerli satır yoksa 404 teyit_yok. Kaydetme çağıranın işidir."""
    _kapaliysa_409(bag, gun)
    dusen = sorted(e for (e,) in bag.execute(
        "UPDATE gun_ok SET durum = 'dustu', dusme_nedeni = 'geri alındı' WHERE sirket_id = %s AND tarih = %s AND durum = 'gecerli' "
        "RETURNING ekip", (gun.sirket_id, gun.tarih)).fetchall())
    if not dusen:
        raise UygulamaHatasi(404, "teyit_yok", "Bu gün için geçerli bir hazine ve muhasebe teyidi yok")
    denetim.yaz(bag, "teyit_geri_alindi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "ekipler": dusen}, adres=adres)
    gunu_boz(bag, gun, "teyit geri alındı", kullanici, adres, oklar_da=False)
    return dusen
