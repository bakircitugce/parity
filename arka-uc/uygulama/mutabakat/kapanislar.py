"""
Bir günün kapanışları (T-106, okuma tarafı) — eski kapanışın indirmesi (?calisma=N), önceki kapanışların listesi, aynı ayın sonraki
kapanmış günleri ve gün gövdesinin T-106 alanları. Yazma yolu (günü yeniden açma) yeniden_acma.py'de.

- Kapanmış çalıştırma = zinciri tamamlanmış çalıştırma (son kademe onaylı; tek kademede hazırlayan — kural onaylar.onay_durumu'nda,
  burada yeniden yazılmaz). Bir günün kapanmış çalıştırmaları: geçerli olan (gün kapalıysa) ve yeniden açmayla geçersiz kılınanlar
  (gun_yeniden_acma, göç 0027). Zinciri tamamlanmış başka geçersiz çalıştırma olamaz (kapalı gün değişmez, T-28); olursa indirilmez
  (404 kapanis_yok) ve günlüğe yazılır — eksik veriyle "eski kapanış" diye başka bir şey verilmez.
- Eski kapanışın günü: çalıştırmaya bağlı her şey (sonuç, onaylar, ayarlar, vadeli) çalıştırmanın kendi kaydından; güne bağlı parçalar
  (hazine ve muhasebe teyidi, belge seçimleri, günün dosyaları, kredi / döviz beyanı) yeniden açma anında saklanan görüntüden
  (gun_yeniden_acma.kapanis) — gün kapalıyken bunlar değişemez, o an kapanış anıdır. Geçerli kapanışta gün olduğu gibi okunur.
- Kanıt paketinin denetim satırları (rapor/veri.denetim_satirlari): o çalıştırmanın kapanış kaydına (gun_kapandi) KADAR, o dahil.
  Sonrası — reddedilen yükleme, yeniden açma, geç ekstre, yeni çalıştırma, yeni kapanış — eski paketi değiştirmez.
- Gün gövdesi: ayar açıkken "yenidenAcma" {sonrakiKapaliGunler}; günün önceki kapanışı varsa "oncekiKapanislar" (yeniden eskiye).
  İkisi de yoksa alan HİÇ yok: ayar kapalı ve gün hiç yeniden açılmamışsa gövde bugünküyle birebir aynıdır.
"""

from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass
from datetime import date

import psycopg

from ..hatalar import UygulamaHatasi
from .gun import Gun
from .gun_durumu import gun_kapali_mi
from .onaylar import onay_durumu

gunluk = logging.getLogger("parity.kapanis")


@dataclass(frozen=True)
class Kapanis:
    """İndirilecek kapanış: çalıştırmanın numarası, (yeniden açılmışsa) kapanış anının görüntüsü, denetim satırlarının son numarası."""

    calisma: int
    anlik: dict[str, object] | None  # yeniden açılmış kapanışın gün görüntüsü; geçerli (bugünkü) kapanışta None — gün canlı okunur
    denetim_sonu: int | None  # kapanış kaydının (gun_kapandi) numarası; bulunamazsa None ve günlükte uyarı


def yeniden_acma_acik_mi(bag: psycopg.Connection) -> bool:
    """Ayar: kapanmış gün yeniden açılabilir mi (göç 0027, varsayılan kapalı). Sonucu etkilemez, çalıştırmanın özetine girmez."""
    return bool(bag.execute("SELECT gun_yeniden_acma FROM ayarlar").fetchone()[0])


def zincir_tamam_mi(bag: psycopg.Connection, calisma: int) -> bool:
    """Çalıştırmanın onay zinciri tamamlandı mı (kapanmış mı) — çalıştırmanın kendi kipiyle (onaylar.onay_durumu)."""
    return onay_durumu(bag, calisma)["siradaki"] is None


def kapanis_kaydi(bag: psycopg.Connection, gun: Gun, calisma: int) -> int | None:
    """Çalıştırmanın kapanış denetim kaydının numarası (onaylar.onayla: zincirin son onayıyla "gun_kapandi" {calisma}); yoksa None."""
    satir = bag.execute(
        "SELECT max(id) FROM denetim_kaydi WHERE eylem = 'gun_kapandi' AND nesne IN (%s, %s) AND ayrinti ->> 'calisma' = %s",
        (gun.etiket, f"gun:{gun.tarih.isoformat()}", str(calisma))).fetchone()
    return satir[0] if satir else None


def kapanisi_bul(bag: psycopg.Connection, gun: Gun, calisma: int) -> Kapanis:
    """?calisma=N: N bu günün (aynı şirket) kapanmış çalıştırması değilse 404 kapanis_yok. Yeniden açılmışsa görüntüsüyle döner."""
    satir = bag.execute("SELECT durum FROM mutabakat_calismasi WHERE id = %s AND sirket_id = %s AND tarih = %s",
                        (calisma, gun.sirket_id, gun.tarih)).fetchone()
    if satir is None or not zincir_tamam_mi(bag, calisma):
        raise UygulamaHatasi(404, "kapanis_yok", f"{gun.sirket_kodu} {gun.tarih:%d.%m.%Y} için #{calisma} numaralı kapanmış çalıştırma yok")
    anlik = None
    if satir[0] != "gecerli":
        acma = bag.execute("SELECT kapanis FROM gun_yeniden_acma WHERE calisma_id = %s", (calisma,)).fetchone()
        if acma is None:  # olmamalı: kapanmış çalıştırmayı yalnız yeniden açma geçersiz kılar (T-28 kilidi)
            gunluk.warning("zinciri tamam ama yeniden açma kaydı olmayan geçersiz çalıştırma: #%s (%s)", calisma, gun.etiket)
            raise UygulamaHatasi(404, "kapanis_yok", f"#{calisma} numaralı çalıştırmanın kapanış görüntüsü yok")
        anlik = acma[0]
    son = kapanis_kaydi(bag, gun, calisma)
    if son is None:
        gunluk.warning("kapanış kaydı (gun_kapandi) bulunamadı: #%s (%s); denetim satırları kesilmeden verilir", calisma, gun.etiket)
    return Kapanis(calisma, anlik, son)


def onceki_kapanislar(bag: psycopg.Connection, gun: Gun) -> list[dict[str, object]]:
    """Günün yeniden açılmış kapanışları, yeniden eskiye: çalıştırma, kapanış (zaman, kapatan), yeniden açma (zaman, açan, neden).
    Kişiler kullanıcı adıyla (değişmez) ve gösterim için ad soyadıyla."""
    sonuc: list[dict[str, object]] = []
    for calisma, neden, acildi, acan, acan_ad in bag.execute(
            "SELECT y.calisma_id, y.neden, y.acildi, k.kullanici_adi, k.ad_soyad FROM gun_yeniden_acma y JOIN kullanici k ON k.id = y.acan_id "
            "WHERE y.sirket_id = %s AND y.tarih = %s ORDER BY y.id DESC", (gun.sirket_id, gun.tarih)).fetchall():
        verilen = onay_durumu(bag, calisma)["verilen"]
        son = verilen[-1] if verilen else {}  # type: ignore[index]  # zincirin son kademesi: günü kapatan onay
        sonuc.append({"calisma": calisma, "kapandi": son.get("onaylandi"), "kapatan": son.get("kullaniciAdi"),  # type: ignore[union-attr]
                      "kapatanAdSoyad": son.get("adSoyad") or "", "acildi": acildi.isoformat(), "acan": acan,  # type: ignore[union-attr]
                      "acanAdSoyad": acan_ad or "", "neden": neden})
    return sonuc


def sonraki_kapali_gunler(bag: psycopg.Connection, gun: Gun) -> list[str]:
    """Aynı şirketin aynı ayında bu günden SONRAKİ kapanmış günler (ISO tarih, eskiden yeniye). Süreklilikleri bu günün ekstresine
    bağlı olabilir; Parity onlara dokunmaz (calistirma.sonraki_gunleri_yenile kapanmış günü atlar) — ekran ve denetim kaydı söyler."""
    ay_sonu = date(gun.tarih.year, gun.tarih.month, calendar.monthrange(gun.tarih.year, gun.tarih.month)[1])
    tarihler = [t for (t,) in bag.execute(
        "SELECT tarih FROM mutabakat_calismasi WHERE sirket_id = %s AND durum = 'gecerli' AND tarih > %s AND tarih <= %s ORDER BY tarih",
        (gun.sirket_id, gun.tarih, ay_sonu)).fetchall()]
    return [t.isoformat() for t in tarihler if gun_kapali_mi(bag, Gun(gun.sirket_id, gun.sirket_kodu, t))]


def son_yeniden_acma(bag: psycopg.Connection, gun: Gun) -> dict[str, object] | None:
    """Günün en son yeniden açılması (çalıştırma, zaman, açan, neden) — "bana gelenler"in ve gün listesinin işareti; hiç yoksa None."""
    satir = bag.execute(
        "SELECT y.calisma_id, y.acildi, k.kullanici_adi, k.ad_soyad, y.neden FROM gun_yeniden_acma y JOIN kullanici k ON k.id = y.acan_id "
        "WHERE y.sirket_id = %s AND y.tarih = %s ORDER BY y.id DESC LIMIT 1", (gun.sirket_id, gun.tarih)).fetchone()
    if satir is None:
        return None
    calisma, acildi, acan, acan_ad, neden = satir
    return {"calisma": calisma, "acildi": acildi.isoformat(), "acan": acan, "acanAdSoyad": acan_ad or "", "neden": neden}


def gun_govdesi_alanlari(bag: psycopg.Connection, gun: Gun, kapali: bool) -> dict[str, object]:
    """GET /api/gunler/{tarih} gövdesinin T-106 alanları (modül açıklaması). `kapali`: gövdenin kendi "kapali" değeri (iki kez sorulmasın)."""
    alanlar: dict[str, object] = {}
    if yeniden_acma_acik_mi(bag):
        alanlar["yenidenAcma"] = {"sonrakiKapaliGunler": sonraki_kapali_gunler(bag, gun) if kapali else []}
    onceki = onceki_kapanislar(bag, gun)
    if onceki:
        alanlar["oncekiKapanislar"] = onceki
    return alanlar
