"""
Raporun bilgisi — günün geçerli çalıştırması, sonuçları, onayları, OK'leri (hazine ve muhasebe teyidi, T-120), dosyaları, seçimleri ve
ilgili denetim kaydı.

Sonuçlar ekranla aynı sorgudan (mutabakat/sorgular.py) gelir. Denetim kaydından o güne ait olanlar alınır (gün, günün
çalıştırmaları ve dosyaları); rapor/paket indirme olayları pakete girmez (paket her indirmede aynı kalsın).
Gün = şirket + tarih (T-36): rapor tek şirketin günüdür; şirketin kodu ve adı raporda ve pakette yazılır.
Günün raporunda kişiler İŞLEM ANINDA KAYDA YAZILAN AD SOYADLA yazılır (T-89: çalıştıran, onaylayan, teyidi kaydeden — `kisi`); kayıtta ad
yoksa (eski kayıt ya da o anda ad soyadı olmayan kişi) kullanıcı adıyla — bugünkü gösterim, eski kanıt değişmez. Dosyayı yükleyen ve
belgeyi seçen kullanıcı adıyla. 🔴 T-57 denetimi (29.09): ad soyad her indirmede canlı tablodan okunuyordu; kişi profilinden adını
değiştirince kapanmış günün raporu ve kanıt paketi başka baytlarla iniyor, denetim kaydındaki SHA-256 ile tutmuyordu ("aynı çalıştırma →
aynı kanıt" bozuluyordu). Bu yüzden rapor kullanıcı adına dönmüştü; kayıttaki ad soyad sonradan değişmez, kullanıcı adı da değişmez.
İşlem mutabakatı (T-42; ISLEM_MUTABAKATI, varsayılan kapalı): açıkken `islemler` ekranın sonuç gövdesindeki "islemler" ile AYNI
sorgudan dolar (mutabakat/islem_sorgular.gun_islemleri — vadeli / kredi / döviz; yapı o dosyada ve ortak sözleşmede); kapalıyken None ve
rapor bugünküyle bayt bayt aynıdır (rapor/islem_sayfalari.py hiçbir sayfa eklemez).
Standart Excel'e (T-116) gömülecek belgeler `gomulecek_dosyalar`: çalıştırmanın karşılaştırmada kullandığı ekstreler ve onları getiren
banka e-postaları (T-176; Tuğçe de bunları gömüyor); başka şirketin ekstresi, seçilmeyen kopya, T-Base raporu, vadeli listesi ve
tanınmayan dosya gömülmez.
Eski kapanış (T-106, ?calisma=N; mutabakat/kapanislar.Kapanis): rapor o çalıştırmanın kendi sonuçlarından ve o çalıştırmanın kullandığı
dosyalardan kurulur — bugünkü günün dosyalarından değil. Güne bağlı parçalar (teyit, seçimler, dosyalar, beyanlar) yeniden açılmışsa kapanış
anının görüntüsünden; dosya listesi o dosyaların numaralarıyla, gömülecek belgeler o çalıştırmanın sonuç satırlarından; denetim satırları kapanış kaydına kadar (o dahil).
Verilmezse (kapanis=None) bütün yollar bugünkü gibidir.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING

import psycopg

from ..mutabakat.gun import Gun
from ..mutabakat.gun_durumu import gecerli_oklar, gun_kapali_mi
from ..mutabakat.kapanislar import Kapanis
from ..mutabakat.onaylar import onay_durumu
from ..mutabakat.sorgular import calisma_ozeti, calismanin_ozeti, gun_dosyalari, secimler, sonuc_satirlari

if TYPE_CHECKING:  # standart.py bu dosyadan RaporVerisi alır; döngü olmasın diye tür burada, içe aktarma fonksiyonun içinde
    from .standart import GomulecekBelge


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


def kisi(kayittaki_ad: object, kullanici_adi: object) -> str:
    """Raporda kişi (T-89): işlem anında kayda yazılan ad soyad; yoksa (eski kayıt, adı olmayan kişi, alanı olmayan eski görüntü) kullanıcı
    adı. Profilin bugünkü adı hiç kullanılmaz: ad sonradan değişse de rapor aynı kalır."""
    return str(kayittaki_ad or "").strip() or str(kullanici_adi or "")


def topla(bag: psycopg.Connection, gun: Gun, dil: str = "tr", islem_mutabakati: bool = False,
          kapanis: Kapanis | None = None) -> RaporVerisi | None:
    """Günün geçerli çalıştırması yoksa None. Sonuçların nedeni ve kaynak hücresi `dil`de. `islem_mutabakati` (ayar
    ISLEM_MUTABAKATI): açıkken işlem mutabakatı (vadeli, kredi, döviz) aynı çalıştırmanın sonuçlarıyla eklenir. `kapanis` (T-106):
    o kapanmış çalıştırmanın raporu (dosya başı); kapanislar.kapanisi_bul doğrulamıştır, çalıştırma vardır."""
    ozet = calisma_ozeti(bag, gun) if kapanis is None else calismanin_ozeti(bag, kapanis.calisma)
    if ozet is None:
        return None
    calisma = int(ozet["id"])  # type: ignore[arg-type]
    anlik = kapanis.anlik if kapanis is not None else None  # yeniden açılmış kapanışın gün görüntüsü; yoksa gün canlı okunur
    sirket_adi = bag.execute("SELECT ad FROM sirket WHERE id = %s", (gun.sirket_id,)).fetchone()[0]
    islemler = None
    if islem_mutabakati:
        # İçeride içe aktarılır: bayrak kapalıyken işlem mutabakatının hiçbir parçası yüklenmez (rapor bugünkü yoldan çıkar)
        from ..mutabakat.islem_sorgular import gun_islemleri

        # Bugünkü yolda çağrı bugünkü biçimiyle (beyanlar yok); eski kapanışta beyanlar kapanış anının görüntüsünden (T-106)
        islemler = (gun_islemleri(bag, gun, calisma, dil) if anlik is None
                    else gun_islemleri(bag, gun, calisma, dil, beyanlar=anlik["beyanlar"]))  # type: ignore[arg-type]
    if anlik is not None:
        return RaporVerisi(gun.tarih, ozet, sonuc_satirlari(bag, calisma, dil), onay_durumu(bag, calisma), anlik["oklar"],  # type: ignore[arg-type]
                           True, anlik["dosyalar"], anlik["secimler"], gun.sirket_kodu, sirket_adi, islemler)  # type: ignore[arg-type]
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


# Kanıt paketine giren dosya (T-184): T-Base raporu, vadeli listesi ya da en az bir ekstresi çalıştırmanın sonuç satırlarındaki
# (yani raporun ve standart Excel'in) bir IBAN'a ait olan dosya. Çok hesaplı belge bölünemez: hesaplarından biri raporda ise bütün girer.
_PAKETE_GIRER = (
    "(d.tur IN ('tbase_raporu', 'investment') OR EXISTS (SELECT 1 FROM ekstre e WHERE e.dosya_id = d.id AND e.iban IN "
    "(SELECT h.iban FROM mutabakat m JOIN hesap h ON h.id = m.hesap_id WHERE m.calisma_id = %s)))")


def kaynak_dosyalar(bag: psycopg.Connection, gun: Gun, calisma: int, dosya_idleri: list[int] | None = None) -> list[tuple[int, str, bytes]]:
    """Kanıt paketinin kaynak dosyaları içerikleriyle: (numara, ad, içerik), numara sırasıyla — günün dosyalarından yalnız T-Base
    raporu, vadeli listesi ve `calisma`nın sonuç satırlarındaki hesapların ekstreleri (okunmuş ama yanlış gün, mükerrer ya da seçilmeyen
    kopya da: denetçi sorunlu satırın belgesini görsün). 🔴 T-184 (Tuğçe 10.10.2026): paket günün BÜTÜN dosyalarını koyuyordu; sabah tek
    tuşun ortak posta kutusundan getirdiği başka şirketin ekstreleri, listede olmayan hesaplar ve tanınmayan dosyalar da kanıta giriyordu.
    Bunlar raporun Dosyalar sayfasında adıyla ve icindekiler.json'da kalır, yalnız kaynak/'a konmaz. `dosya_idleri` (T-106 eski kapanış):
    o çalıştırmanın kullandığı dosyalar — dosya yalnız eklenir, içeriği değişmez; günden sonradan çıkarılmış olsa da burada durur.
    Kural çalıştırmanın kendi satırlarından kurulur: aynı çalıştırma → aynı dosyalar (T-176'daki gibi eski kapanış da yeni kuralla iner)."""
    if dosya_idleri is not None:
        return [(k, ad, bytes(icerik)) for k, ad, icerik in bag.execute(
            f"SELECT d.id, d.ad, d.icerik FROM dosya d WHERE d.id = ANY(%s) AND {_PAKETE_GIRER} ORDER BY d.id",
            (list(dosya_idleri), calisma)).fetchall()]
    return [(k, ad, bytes(icerik)) for k, ad, icerik in bag.execute(
        f"SELECT d.id, d.ad, d.icerik FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id WHERE g.sirket_id = %s AND g.tarih = %s "
        f"AND {_PAKETE_GIRER} ORDER BY d.id", (gun.sirket_id, gun.tarih, calisma)).fetchall()]


def gomulecek_dosyalar(bag: psycopg.Connection, calisma: int) -> list[GomulecekBelge]:
    """Standart Excel'e (T-116) gömülecek belgeler, dosya numarasına göre: (ad, içerik). YALNIZ çalıştırmanın karşılaştırmada
    kullandığı ekstreler — hesap sonucunun bağlandığı ekstre (mutabakat.ekstre_id) — ve ekstre e-postayla geldiyse o e-posta.
    🔴 T-176 (Tuğçe 06.10.2026, gerçek kullanım): eskiden günün BÜTÜN ekstreleri ve banka e-postaları gömülüyordu; sabah tek tuşla
    ortak posta kutusundan gelen başka şirketin (ör. Philip Morris Tütün Mamulleri) ekstreleri ve seçilmeyen kopyalar da Excel'e
    giriyordu. Şimdi listede olmayan hesabın / başka şirketin ekstresi, belge seçiminde seçilmeyen kopya, hiçbir hesaba bağlanmayan
    dosya, T-Base raporu, vadeli listesi ve tanınmayan dosya gömülmez.
    E-posta güne bağlanmaz, güne yalnız ekleri girer (dosyalar.py / eposta_alma.py; ek: dosya.ust_dosya_id = e-posta). Ek ayrıca
    gömülmez — e-postanın kendisi gömülür (Tuğçe de banka e-postasını gömüyor), ek onun içinde zaten vardır; aynı e-postanın birden
    çok eki kullanıldıysa e-posta bir kez girer. Ekler tek kattır (iletilen e-postanın ekleri okuyucuda düzleşir).
    Seçim çalıştırmanın kendi satırlarından kurulur: kapanmış eski bir çalıştırma da (T-106 ?calisma) kendi kullandıklarını gömer;
    gün sonradan değişse de aynı çalıştırma → aynı belgeler."""
    from .standart import GomulecekBelge

    return [GomulecekBelge(ad, bytes(icerik)) for _, ad, icerik in bag.execute(
        "SELECT DISTINCT ON (b.id) b.id, b.ad, b.icerik FROM mutabakat m JOIN ekstre e ON e.id = m.ekstre_id "
        "JOIN dosya d ON d.id = e.dosya_id JOIN dosya b ON b.id = COALESCE(d.ust_dosya_id, d.id) "
        "WHERE m.calisma_id = %s AND b.tur IN ('ekstre', 'eposta') ORDER BY b.id", (calisma,)).fetchall()]


def denetim_satirlari(bag: psycopg.Connection, gun: Gun, veri: RaporVerisi, son: int | None = None) -> list[tuple[object, ...]]:
    """O güne ait denetim kaydı: (zaman, kullanıcı, eylem, nesne, ayrıntı, adres). Günün nesnesi hem yeni ("gun:KOD:tarih")
    hem göç 0014 öncesi ("gun:tarih") biçimiyle aranır; ayrıntıdaki tarih şirketle birlikte süzülür (şirketsiz eski kayıt da girer).
    `son` (T-106 eski kapanış): yalnız bu numaraya kadar olan satırlar, o dahil — kapanış kaydı (mutabakat/kapanislar.kapanis_kaydi);
    sonradan yazılanlar (yeniden açma, geç ekstre, yeni çalıştırma) eski paketi değiştirmez. Verilmezse bütün satırlar (bugünkü gibi).
    İndirmeler girmez (rapor, kanıt paketi, T-134 eksik ekstre taslağı): günü değiştirmezler; paket indirmeden indirmeye aynı kalır."""
    calismalar = [f"calisma:{k}" for (k,) in bag.execute("SELECT id FROM mutabakat_calismasi WHERE sirket_id = %s AND tarih = %s",
                                                        (gun.sirket_id, gun.tarih)).fetchall()]
    nesneler = calismalar + [f"dosya:{d['id']}" for d in veri.dosyalar]
    tarih = gun.tarih.isoformat()
    sinir, ek = ("AND id <= %s ", (son,)) if son is not None else ("", ())
    return bag.execute(
        "SELECT zaman, kullanici_adi, eylem, nesne, ayrinti, adres FROM denetim_kaydi "
        "WHERE eylem NOT IN ('rapor_indirildi', 'kanit_paketi_indirildi', 'eksik_ekstre_taslagi_indirildi') " + sinir +
        "AND (nesne IN (%s, %s) OR (ayrinti ->> 'tarih' = %s AND COALESCE(ayrinti ->> 'sirket', %s) = %s) OR nesne = ANY(%s)) ORDER BY id",
        (*ek, gun.etiket, f"gun:{tarih}", tarih, gun.sirket_kodu, gun.sirket_kodu, nesneler)).fetchall()
