"""
Raporun bilgisi — günün geçerli çalıştırması, sonuçları, onayları, OK'leri, dosyaları, seçimleri ve ilgili denetim kaydı.

Sonuçlar ekranla aynı sorgudan (mutabakat/sorgular.py) gelir. Denetim kaydından o güne ait olanlar alınır (gün, günün
çalıştırmaları ve dosyaları); rapor/paket indirme olayları pakete girmez (paket her indirmede aynı kalsın).
Gün = şirket + tarih (T-36): rapor tek şirketin günüdür; şirketin kodu ve adı raporda ve pakette yazılır.
Günün raporunda kişiler KULLANICI ADIYLA yazılır (çalıştıran, onaylayan, OK'yi kaydeden, dosyayı yükleyen). 🔴 T-57 denetimi (29.09):
ad soyad her indirmede canlı tablodan okunuyordu; kişi profilinden adını değiştirince kapanmış günün raporu ve kanıt paketi başka
baytlarla iniyor, denetim kaydındaki SHA-256 ile tutmuyordu ("aynı çalıştırma → aynı kanıt" bozuluyordu). Kullanıcı adı değişmez.
Ad soyadın raporda görünmesi, onun işlem anında saklanmasını ister (yeni göç) — ürün sahibinin kararı.
İşlem mutabakatı (T-42; ISLEM_MUTABAKATI, varsayılan kapalı): açıkken `islemler` ekranın sonuç gövdesindeki "islemler" ile AYNI
sorgudan dolar (mutabakat/islem_sorgular.gun_islemleri — vadeli / kredi / döviz; yapı o dosyada ve ortak sözleşmede); kapalıyken None ve
rapor bugünküyle bayt bayt aynıdır (rapor/islem_sayfalari.py hiçbir sayfa eklemez).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

import psycopg

from ..mutabakat.gun import Gun
from ..mutabakat.gun_durumu import gecerli_oklar, gun_kapali_mi
from ..mutabakat.onaylar import onay_durumu
from ..mutabakat.sorgular import calisma_ozeti, gun_dosyalari, secimler, sonuc_satirlari


@dataclass(frozen=True)
class RaporVerisi:
    tarih: date
    calisma: dict[str, object]
    sonuclar: list[dict[str, object]]
    onay: dict[str, object]
    oklar: dict[str, dict[str, object]]
    kapali: bool
    dosyalar: list[dict[str, object]]
    secimler: list[dict[str, object]]
    sirket_kodu: str = ""
    sirket_adi: str = ""
    islemler: dict[str, object] | None = None  # T-42: {"vadeli", "kredi", "doviz"} — yalnız işlem mutabakatı açıkken

    @property
    def zaman(self) -> datetime:
        """Çalıştırmanın zamanı: paketteki sabit zaman damgası."""
        return datetime.fromisoformat(str(self.calisma["baslatildi"]))

    @property
    def gun(self) -> Gun:
        return Gun(0, self.sirket_kodu, self.tarih)


def topla(bag: psycopg.Connection, gun: Gun, dil: str = "tr", islem_mutabakati: bool = False) -> RaporVerisi | None:
    """Günün geçerli çalıştırması yoksa None. Sonuçların nedeni ve kaynak hücresi `dil`de. `islem_mutabakati` (ayar
    ISLEM_MUTABAKATI): açıkken işlem mutabakatı (vadeli, kredi, döviz) aynı çalıştırmanın sonuçlarıyla eklenir."""
    ozet = calisma_ozeti(bag, gun)
    if ozet is None:
        return None
    calisma = int(ozet["id"])  # type: ignore[arg-type]
    sirket_adi = bag.execute("SELECT ad FROM sirket WHERE id = %s", (gun.sirket_id,)).fetchone()[0]
    islemler = None
    if islem_mutabakati:
        # İçeride içe aktarılır: bayrak kapalıyken işlem mutabakatının hiçbir parçası yüklenmez (rapor bugünkü yoldan çıkar)
        from ..mutabakat.islem_sorgular import gun_islemleri

        islemler = gun_islemleri(bag, gun, calisma, dil)
    return RaporVerisi(gun.tarih, ozet, sonuc_satirlari(bag, calisma, dil), onay_durumu(bag, calisma), gecerli_oklar(bag, gun),
                       gun_kapali_mi(bag, gun), gun_dosyalari(bag, gun), secimler(bag, gun), gun.sirket_kodu, sirket_adi, islemler)


def donem_onaylari(bag: psycopg.Connection, sirket_idleri: list[int], bas: date, son: date) -> dict[str, dict[str, str]]:
    """Dönemdeki geçerli çalıştırmaların onay zinciri (T-69 Günler sayfası): tarih → kademe → kişi. Aynı günde birden çok
    şirket varsa kişiler virgülle yan yana (tekrar yazılmaz). Ad soyad yoksa kullanıcı adı."""
    kisiler: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for tarih, kademe, ad_soyad, kullanici_adi in bag.execute(
        "SELECT c.tarih, o.kademe, k.ad_soyad, k.kullanici_adi FROM onay o JOIN mutabakat_calismasi c ON c.id = o.calisma_id "
        "JOIN kullanici k ON k.id = o.onaylayan_id WHERE c.durum = 'gecerli' AND c.tarih BETWEEN %s AND %s AND c.sirket_id = ANY(%s) "
        "ORDER BY c.tarih, c.sirket_id, o.onaylandi", (bas, son, sirket_idleri)).fetchall():
        kisi = ad_soyad or kullanici_adi
        if kisi not in kisiler[tarih.isoformat()][kademe]:
            kisiler[tarih.isoformat()][kademe].append(kisi)
    return {tarih: {kademe: ", ".join(adlar) for kademe, adlar in kademeler.items()} for tarih, kademeler in kisiler.items()}


def donem_tek_kademe_mi(bag: psycopg.Connection, sirket_idleri: list[int], bas: date, son: date) -> bool:
    """Dönemin bütün geçerli çalıştırmaları tek kademe onayla mı (T-62; kip çalıştırmanın ayar özetinde, güncel ayarda değil)?
    Öyleyse Günler'de "Kontrol eden" / "Onaylayan" sütunları hep boş kalır ve gizlenir (T-57 denetimi). Kipi yazılmamış eski
    çalıştırma üç kademe sayılır; çalıştırma yoksa hayır."""
    kipler = {kip for (kip,) in bag.execute(
        "SELECT DISTINCT COALESCE(ayarlar ->> 'onay_kademesi', 'uc') FROM mutabakat_calismasi WHERE durum = 'gecerli' "
        "AND tarih BETWEEN %s AND %s AND sirket_id = ANY(%s)", (bas, son, sirket_idleri)).fetchall()}
    return kipler == {"tek"}


def kaynak_dosyalar(bag: psycopg.Connection, gun: Gun) -> list[tuple[int, str, bytes]]:
    """Günün dosyaları içerikleriyle: (numara, ad, içerik)."""
    return [(k, ad, bytes(icerik)) for k, ad, icerik in bag.execute(
        "SELECT d.id, d.ad, d.icerik FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id WHERE g.sirket_id = %s AND g.tarih = %s ORDER BY d.id",
        (gun.sirket_id, gun.tarih)).fetchall()]


def denetim_satirlari(bag: psycopg.Connection, gun: Gun, veri: RaporVerisi) -> list[tuple[object, ...]]:
    """O güne ait denetim kaydı: (zaman, kullanıcı, eylem, nesne, ayrıntı, adres). Günün nesnesi hem yeni ("gun:KOD:tarih")
    hem göç 0014 öncesi ("gun:tarih") biçimiyle aranır; ayrıntıdaki tarih şirketle birlikte süzülür (şirketsiz eski kayıt da girer)."""
    calismalar = [f"calisma:{k}" for (k,) in bag.execute("SELECT id FROM mutabakat_calismasi WHERE sirket_id = %s AND tarih = %s",
                                                        (gun.sirket_id, gun.tarih)).fetchall()]
    nesneler = calismalar + [f"dosya:{d['id']}" for d in veri.dosyalar]
    tarih = gun.tarih.isoformat()
    return bag.execute(
        "SELECT zaman, kullanici_adi, eylem, nesne, ayrinti, adres FROM denetim_kaydi "
        "WHERE eylem NOT IN ('rapor_indirildi', 'kanit_paketi_indirildi') "
        "AND (nesne IN (%s, %s) OR (ayrinti ->> 'tarih' = %s AND COALESCE(ayrinti ->> 'sirket', %s) = %s) OR nesne = ANY(%s)) ORDER BY id",
        (gun.etiket, f"gun:{tarih}", tarih, gun.sirket_kodu, gun.sirket_kodu, nesneler)).fetchall()
