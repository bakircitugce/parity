"""
Üç kademe onay (T-16) — hazırlayan → kontrol eden → onaylayan; her kademeyi o rolden BİR kişi onaylar.

- Sıra zorunludur: sıradaki kademe hangisiyse yalnız o rolün kullanıcısı onaylayabilir; yönetici onaylayamaz
  (sistem yöneticisi finansal onay vermez — görevler ayrılığı).
- Aynı kişi iki kademeyi onaylayamaz (veritabanında da tekil).
- Onay çalıştırmaya bağlıdır (sonuç + dosya özetleri + ayarlar). Çalıştırma geçersiz olursa onayları da geçersizdir.
- Onay, kişinin EKRANDA GÖRDÜĞÜ çalıştırmaya verilir: istek gördüğü çalıştırmanın numarasını taşır; kilit altında günün
  geçerli çalıştırmasıyla karşılaştırılır, değiştiyse 409 sonuc_degisti (yeni sonuç incelenmeden onay yazılmaz).
  🔴 GPT incelemesi (27.09.2026, S2): eski sekmedeki onay, arada yeniden hesaplanmış görülmemiş sonuca yazılıyordu.
- Son kademe (onaylayan) verilince gün KAPANIR (gun_durumu.py). Her onay denetim kaydına yazılır.
- Tek kademe (T-62, ürün sahibi 29.09 video / v1): ayar `onay_kademesi = 'tek'` iken zincir yalnız hazırlayandır; hazırlayanın onayı günü
  kapatır. Kip ÇALIŞTIRMANIN ayar özetinde durur (calistirma.py): her çalıştırma kendi kipine göre kapanır; ayar sonradan değişse
  de kapanmış gün ve eski çalıştırma değişmez (kip değişince kapanmamış günler yeniden hesaplanır, ayar_api.py). Yönetici yine
  onaylamaz; kontrol eden ve onaylayanın tek kademede sırası gelmez (403).
- Ay sonu kuralı (T-87): ay sonu gününde zincirin SON onayı, bütün hesaplar denk değilse verilmez (409 ay_sonu_acik_hesap;
  ay_sonu.py). Denetim kilitten, "görülen çalıştırma"dan, rol ve aynı-kişi denetiminden SONRA gelir: sayı ekranda görülen
  çalıştırmaya aittir, yetkisiz kişi 409 değil 403 görür. Ara kademeler engellenmez; ret denetim kaydına yazılmaz.
- Ay sonunda işlem mutabakatı (T-107, Tuğçe 30.09 "her zaman, talimat ve T-Base tutmalı"): bakiye kuralından hemen SONRA, aynı yerde,
  işlem mutabakatı açıkken vadeli OK olmayan satır (409 ay_sonu_acik_islem) ya da kontrol edilmemiş vadeli / kredi / döviz
  (409 ay_sonu_islem_kontrol_edilmedi) son onayı durdurur — ay_sonu_islem.py; tek 409 döner, ilk tutan.
- Hazine ve muhasebe teyidi (T-120, ürün sahibi 03.10): zincirin İLK onayı (tek kademede "Günü kapat") teyit yoksa verilmez (409
  teyit_eksik; teyit.py). Denetim rol ve aynı-kişi denetiminden SONRA (yetkisiz kişi 403 görür), ay sonu kuralından ÖNCE gelir
  (tek kademede ilk adım son adımdır: önce teyit sorulur). Sonraki kademeler ilk adımdan sonra gelir, ayrıca denetlenmez: teyit
  geri alınırsa gün bozulur (geçerli sonuç onaylarıyla düşer — teyit.teyit_geri_al). Ret denetim kaydına yazılmaz.
"""

from __future__ import annotations

import psycopg

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from .ay_sonu import ay_sonu_kapanisini_denetle
from .ay_sonu_islem import ay_sonu_islem_kapanisini_denetle
from .gun import Gun
from .gun_durumu import gecerli_calisma, gunu_kilitle
from .teyit import teyidi_denetle

KADEMELER = ("hazirlayan", "kontrol", "onaylayan")
TEK_KADEME = ("hazirlayan",)


def calismanin_kademeleri(bag: psycopg.Connection, calisma: int) -> tuple[str, ...]:
    """Çalıştırmanın onay zinciri: ayar özetindeki kip 'tek' ise yalnız hazırlayan (T-62), değilse üç kademe (özeti kipsiz eski
    çalıştırma da üç). Kip çalıştırmayla kaydedildiğinden ayar değişse de bu zincir değişmez."""
    satir = bag.execute("SELECT ayarlar ->> 'onay_kademesi' FROM mutabakat_calismasi WHERE id = %s", (calisma,)).fetchone()
    return TEK_KADEME if satir is not None and satir[0] == "tek" else KADEMELER


def onay_durumu(bag: psycopg.Connection, calisma: int) -> dict[str, object]:
    """Verilen onaylar (sırasıyla) ve sıradaki kademe (hepsi verildiyse None). Kişi: "kullaniciAdi" kimlik, "adSoyad" profilin bugünkü
    adı (ekran), "onaylayanAdSoyad" onay anında kayda yazılan ad (T-89; boş: eski kayıt ya da adı yoktu — rapor bunu kullanır)."""
    satirlar = bag.execute(
        "SELECT o.kademe, k.kullanici_adi, k.ad_soyad, o.onaylandi, o.aciklama, o.onaylayan_ad_soyad FROM onay o "
        "JOIN kullanici k ON k.id = o.onaylayan_id WHERE o.calisma_id = %s", (calisma,)).fetchall()
    verilen = {kademe: {"kademe": kademe, "kullaniciAdi": ad, "adSoyad": tam_ad, "onaylandi": zaman.isoformat(), "aciklama": aciklama,
                        "onaylayanAdSoyad": anlik_ad} for kademe, ad, tam_ad, zaman, aciklama, anlik_ad in satirlar}
    kademeler = calismanin_kademeleri(bag, calisma)
    siradaki = next((k for k in kademeler if k not in verilen), None)
    return {"kademeler": list(kademeler), "verilen": [verilen[k] for k in kademeler if k in verilen], "siradaki": siradaki}


def gorulen_mi(calisma: int, gorulen: int) -> None:
    """Kişinin gördüğü çalıştırma günün geçerli çalıştırması değilse dur (yeni sonuç incelenmeden işlem yapılmaz)."""
    if gorulen != calisma:
        raise UygulamaHatasi(409, "sonuc_degisti", "Sonuç siz bakarken değişti; yeni sonucu inceleyip yeniden karar verin")


def onayla(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, aciklama: str, adres: str = "", *,
           gorulen_calisma: int) -> dict[str, object]:
    """Günün geçerli çalıştırmasını (kişinin gördüğü çalıştırmaysa) sıradaki kademede onaylar; güncel onay durumunu döner."""
    gunu_kilitle(bag, gun)  # T-28: sıra denetimi ile onay arasına geri gönderme ya da yeniden çalıştırma giremesin
    calisma = gecerli_calisma(bag, gun)
    if calisma is None:
        raise UygulamaHatasi(404, "calisma_yok", "Bu gün için onaylanacak bir sonuç yok")
    gorulen_mi(calisma, gorulen_calisma)
    durum = onay_durumu(bag, calisma)
    siradaki = durum["siradaki"]
    if siradaki is None:
        raise UygulamaHatasi(409, "onay_tamam", "Bu gün son onayla kapandı")
    if kullanici.rol != siradaki:
        raise UygulamaHatasi(403, "yetki_yok", f"Sıradaki onay '{siradaki}' rolündedir")
    if any(v["kullaniciAdi"] == kullanici.kullanici_adi for v in durum["verilen"]):  # type: ignore[union-attr]
        raise UygulamaHatasi(409, "ayni_kisi", "Aynı kişi iki kademeyi onaylayamaz")
    if siradaki == durum["kademeler"][0]:  # type: ignore[index]  # T-120: zincirin ilk adımı (tek kademede "Günü kapat") teyit ister
        teyidi_denetle(bag, gun)
    if siradaki == durum["kademeler"][-1]:  # type: ignore[index]  # T-87: günü kapatacak onay ay sonu kuralına bağlı
        ay_sonu_kapanisini_denetle(bag, gun)
        ay_sonu_islem_kapanisini_denetle(bag, gun)  # T-107: önce bakiye, sonra işlem; ilk tutan 409 döner
    bag.execute("INSERT INTO onay (calisma_id, kademe, onaylayan_id, aciklama, onaylayan_ad_soyad) VALUES (%s, %s, %s, %s, %s)",
                (calisma, siradaki, kullanici.id, aciklama.strip()[:1000], kullanici.ad_soyad[:200]))  # T-89: o anki ad soyad kayda
    denetim.yaz(bag, "onay_verildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"calisma:{calisma}",
                ayrinti={**gun.denetim(), "kademe": siradaki}, adres=adres)
    if siradaki == durum["kademeler"][-1]:  # type: ignore[index]  # zincirin sonu: tek kademede hazırlayan, üçte onaylayan
        denetim.yaz(bag, "gun_kapandi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                    ayrinti={**gun.denetim(), "calisma": calisma}, adres=adres)
    return onay_durumu(bag, calisma)
