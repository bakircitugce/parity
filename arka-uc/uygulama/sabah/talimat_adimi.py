"""
Sabah tek tuşun talimat adımı (T-206; Mehmet 19.11.2026: "Tuğçe sadece bir tuşa basacak ve her şey kendiliğinden akacak") — e-postalar
güne yüklendikten sonra, karşılaştırmadan ÖNCE: hazine talimatları talimat klasöründen alınır (mutabakat/talimat_toplama.topla: "Talimatları
klasörden al" düğmesiyle AYNI iş — aynı seçim, aynı unvan kontrolü, aynı süre sınırı, aynı denetim kaydı). Eklenen talimat günün dosyalarını
değiştirdiği için karşılaştırma aynı basışta yeniden çalışır ve talimatları T-Base satırlarıyla eşleştirir; eklenen yoksa sonuç ve onaylar
yerinde kalır (akis._karsilastir "degismedi").

- Adım yalnız ayar TALIMAT_KLASORU doluyken vardır (o ayar boş başlar; TALIMAT_KONTROLU ister): boşken sabahın gövdesi, adımları ve
  denetim kaydı bugünküyle birebir aynıdır (`calistir` None döner, çağıran alan eklemez).
- Talimat alınamazsa sabah DURMAZ: günün vadeli/döviz listesi henüz yoksa (sabah erken basıldıysa olağan) ya da ağ klasörü açılamazsa
  neden cevapta ve denetimde (talimatlar_toplanamadi) kalır, e-postalar ve karşılaştırma yoluna devam eder. Liste yüklenince düğmeye
  yeniden basmak yeter. Tek istisna gün arada kapandıysa (gun_kapali): yükleme adımındaki gibi iş durur.
- Cevap yalnız sayılardır (dosya adı yok — ayrıntı Yükle adımındaki "Hazine talimatları" kartında): durum alindi | yapilamadi, kod,
  bakilan, aday, yeni, zaten, baskaSirket, baskaGun (T-215: başka günün vadelisinin talimatı — olağan, kendi gününde aranır; "alınamayan"
  uyarısına karışmaz, karışsaydı gecelik vadelide her sabah boş yere uyarı çıkardı), alinamayan (talimat değil / okunamadı / güne
  alınamadı), kalan (süre yetmeyen), sure.
- Canlı ilerleme: talimatlar_aliniyor (sıra / toplam: klasörden okunan dosya); günün okuması da bu adımın içindedir (ilerleme.py).
"""

from __future__ import annotations

import psycopg

from .. import ilerleme
from ..ayarlar import Ayarlar
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..mutabakat import talimat_toplama
from ..mutabakat.gun import Gun


def calistir(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, ayarlar: Ayarlar) -> dict[str, object] | None:
    """Talimat klasörü tanımlıysa talimatları alır ve özetini döner; tanımlı değilse None (adım yok)."""
    if not ayarlar.talimat_klasoru:
        return None
    ilerleme.adim(gun, "talimatlar_aliniyor")
    try:
        sonuc = talimat_toplama.topla(bag, gun, kullanici, adres, ayarlar,
                                      bildir=lambda sira, toplam: ilerleme.adim(gun, "talimatlar_aliniyor", sira=sira, toplam=toplam))
    except UygulamaHatasi as hata:
        bag.rollback()
        if hata.kod == "gun_kapali":  # gün arada kapandı: sabah da durur (akis._yukle ile aynı kural)
            raise
        talimat_toplama.toplanamadi_yaz(bag, gun, kullanici, adres, hata.kod)
        return {"durum": "yapilamadi", "kod": hata.kod}
    alinan: list[dict[str, object]] = sonuc["alinan"]  # type: ignore[assignment]
    atlanan: list[dict[str, object]] = sonuc["atlanan"]  # type: ignore[assignment]
    baska = sum(1 for a in atlanan if a["neden"] == talimat_toplama.BASKA_SIRKET)
    baska_gun = sum(1 for a in atlanan if a["neden"] == talimat_toplama.BASKA_GUN)
    return {"durum": "alindi", "kod": None, "bakilan": sonuc["bakilan"], "aday": sonuc["aday"],
            "yeni": sum(1 for a in alinan if a["yeni"]), "zaten": sum(1 for a in alinan if not a["yeni"]),
            "baskaSirket": baska, "baskaGun": baska_gun, "alinamayan": len(atlanan) - baska - baska_gun,
            "kalan": len(sonuc["kalan"]), "sure": sonuc["sure"]}  # type: ignore[arg-type]


def denetim_ozeti(talimat: dict[str, object]) -> dict[str, object]:
    """sabah_baslatildi kaydına giren özet: durum ve sayılar (süre ve klasör dökümü yok)."""
    if talimat["durum"] != "alindi":
        return {"durum": talimat["durum"], "kod": talimat["kod"]}
    return {"durum": "alindi", "kod": None, "yeni": talimat["yeni"], "zaten": talimat["zaten"], "baska_sirket": talimat["baskaSirket"],
            "baska_gun": talimat["baskaGun"], "alinamayan": talimat["alinamayan"], "kalan": talimat["kalan"]}
