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
tanınmayan dosya gömülmez. Ekleri arasında bu çalıştırmada kullanılmayan ek olan e-posta da gömülmez, yerine yalnız kullanılan ekleri
(T-187); karar `_gomme_secimi`de, her dosyanın durumu raporun Dosyalar sayfasında (`dosyalar` sözlüklerinde "gomme", etiketler.GOMME).
Belgelerin sırası (T-189): gömülen belgeler, kanıt paketinin kaynak/ dosyaları ("<no>_" numarası bu sıraya göre) ve raporun Dosyalar
sayfası (`dosyalar`) AYNI sırayla — banka adı → IBAN → dosya numarası (rapor/belge_sirasi.py; bankasız belge — T-Base raporu — önde).
Ekstrenin görünen adı (T-188, rapor/ekstre_adi.py: "GGAAYYYY BANKA SON4 PB" + uzantı) da aynı bilgiden: gömülen belgenin simge adı
(GomulecekBelge.ad), kaynak/ parçasının adı (KaynakDosya.gorunen_ad) ve Dosyalar sayfasının "Görünen ad" sütunu (`dosyalar`
sözlüklerinde "gorunenAd"); yüklenen ad veritabanında, icindekiler.json'da ve Dosyalar sayfasının "Dosya" sütununda olduğu gibi durur.
Sıra ve ad için her dosyanın ekstreleri (IBAN, tarih, hesabın para birimi, hesap listesindeki bankası) `_ekstre_bilgileri` ile okunur.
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
from .belge_sirasi import EkstreBilgisi, sirala
from .ekstre_adi import gorunen_ad
from .talimat_belgesi import KULLANILAN_TALIMAT, resmi_konan_talimatlar

if TYPE_CHECKING:  # standart.py ve paket.py bu dosyadan RaporVerisi alır; döngü olmasın diye türler burada, içe aktarma fonksiyonun içinde
    from .paket import KaynakDosya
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
    gomme = _gomme_secimi(bag, calisma)[1]  # T-187: Dosyalar sayfasının "Standart Excel'de" sütunu, çalıştırmanın kendi satırlarından
    if islem_mutabakati:  # T-217: satıra bağlanan talimat standart Excel'de sayfa resmi (Investment / FX; işlem sayfaları yalnız bayrak açıkken)
        gomme.update(resmi_konan_talimatlar(bag, calisma))
    if anlik is not None:
        return RaporVerisi(gun.tarih, ozet, sonuc_satirlari(bag, calisma, dil), onay_durumu(bag, calisma), anlik["oklar"],  # type: ignore[arg-type]
                           True, _dosyalari_sirala(bag, anlik["dosyalar"], gomme), anlik["secimler"], gun.sirket_kodu, sirket_adi, islemler)  # type: ignore[arg-type]
    return RaporVerisi(gun.tarih, ozet, sonuc_satirlari(bag, calisma, dil), onay_durumu(bag, calisma), gecerli_oklar(bag, gun),
                       gun_kapali_mi(bag, gun), _dosyalari_sirala(bag, gun_dosyalari(bag, gun), gomme), secimler(bag, gun), gun.sirket_kodu,
                       sirket_adi, islemler)


def _ekstre_bilgileri(bag: psycopg.Connection, dosya_idleri: list[int]) -> dict[int, list[EkstreBilgisi]]:
    """Dosya → içindeki ekstreler (IBAN, kendi tarihi, hesap listesindeki hesabın para birimi — listede yoksa ekstreninki —, hesap
    listesindeki bankasının kodu ve adı; listede olmayan hesapta ikisi boş). Sıra (belge_sirasi) ve görünen ad (ekstre_adi) bunlardan
    kurulur; ekstresi olmayan dosya (T-Base raporu, tanınmayan) sözlükte yoktur. Banka ve para birimi canlı hesap listesinden gelir:
    liste yeniden yüklenip banka adı ya da hesabın bankası değişirse kapanmış günün sırası ve görünen adları da değişir (paket.py
    başındaki bilinen açık — T-57 keşfi — buraya da uzanır)."""
    bilgiler: dict[int, list[EkstreBilgisi]] = defaultdict(list)
    for dosya_id, iban, tarih, pb, kod, ad in bag.execute(
            "SELECT e.dosya_id, e.iban, e.tarih, COALESCE(h.para_birimi, e.para_birimi), COALESCE(b.kod, ''), COALESCE(b.ad, '') "
            "FROM ekstre e LEFT JOIN hesap h ON h.iban = e.iban LEFT JOIN banka b ON b.id = h.banka_id WHERE e.dosya_id = ANY(%s) "
            "ORDER BY e.dosya_id, e.sira", (list(dosya_idleri),)).fetchall():
        bilgiler[int(dosya_id)].append(EkstreBilgisi(str(iban), tarih, str(pb), str(kod), str(ad)))
    return dict(bilgiler)


def _dosyalari_sirala(bag: psycopg.Connection, dosyalar: list[dict[str, object]], gomme: dict[int, str]) -> list[dict[str, object]]:
    """Günün dosya listesi (raporun Dosyalar sayfası, icindekiler.json) banka → IBAN → dosya numarası sırasıyla (T-189); her dosyaya
    görünen adı (T-188, "gorunenAd" — ekstresiz ya da bankası bilinmeyen dosyada yüklenen adın aynısı) ve standart Excel'e nasıl girdiği
    (T-187, "gomme": `_gomme_secimi`nin durumu; çalıştırmanın kullanmadığı dosyada "gomulmedi") eklenir. Sözlükler yeniden kurulur: eski
    kapanışın görüntüsü (T-106 anlık) yerinde değişmez."""
    bilgiler = _ekstre_bilgileri(bag, [int(d["id"]) for d in dosyalar])  # type: ignore[arg-type]
    sirali = sirala(dosyalar, lambda d: bilgiler.get(int(d["id"]), []), lambda d: int(d["id"]))  # type: ignore[arg-type]
    return [{**d, "gorunenAd": gorunen_ad(str(d["ad"]), bilgiler.get(int(d["id"]), [])), "gomme": gomme.get(int(d["id"]), "gomulmedi")}  # type: ignore[arg-type]
            for d in sirali]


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
# T-217 (ürün sahibi 22.11: "asılları da paketine girsin"): çalıştırmanın bir T-Base satırına bağladığı talimat — kural talimat_belgesi'nde.
_PAKETE_GIRER = (
    "(d.tur IN ('tbase_raporu', 'investment') OR EXISTS (SELECT 1 FROM ekstre e WHERE e.dosya_id = d.id AND e.iban IN "
    f"(SELECT h.iban FROM mutabakat m JOIN hesap h ON h.id = m.hesap_id WHERE m.calisma_id = %s)) OR d.id IN ({KULLANILAN_TALIMAT}))")


def kaynak_dosyalar(bag: psycopg.Connection, gun: Gun, calisma: int, dosya_idleri: list[int] | None = None) -> list[KaynakDosya]:
    """Kanıt paketinin kaynak dosyaları içerikleriyle, banka → IBAN → dosya numarası sırasında (T-189; numara 1'den bu sırayla) ve
    görünen adıyla (T-188; paketteki parça adı, yüklenen ad icindekiler.json'da) —
    günün dosyalarından yalnız T-Base raporu, vadeli listesi ve `calisma`nın sonuç satırlarındaki hesapların ekstreleri (okunmuş ama
    yanlış gün, mükerrer ya da seçilmeyen kopya da: denetçi sorunlu satırın belgesini görsün) ve T-217'den beri çalıştırmanın bir T-Base
    satırına bağladığı hazine talimatlarının asılları (satırsız ve okunamayan talimat girmez; talimat_belgesi.py). 🔴 T-184 (Tuğçe 10.10.2026): paket günün
    BÜTÜN dosyalarını koyuyordu; sabah tek tuşun ortak posta kutusundan getirdiği başka şirketin ekstreleri, listede olmayan hesaplar ve
    tanınmayan dosyalar da kanıta giriyordu. Bunlar raporun Dosyalar sayfasında adıyla ve icindekiler.json'da kalır, yalnız kaynak/'a
    konmaz. `dosya_idleri` (T-106 eski kapanış): o çalıştırmanın kullandığı dosyalar — dosya yalnız eklenir, içeriği değişmez; günden
    sonradan çıkarılmış olsa da burada durur. Kural çalıştırmanın kendi satırlarından kurulur: aynı çalıştırma → aynı dosyalar
    (T-176'daki gibi eski kapanış da yeni kuralla iner)."""
    from .paket import KaynakDosya

    if dosya_idleri is not None:
        satirlar = bag.execute(f"SELECT d.id, d.ad, d.icerik FROM dosya d WHERE d.id = ANY(%s) AND {_PAKETE_GIRER} ORDER BY d.id",
                               (list(dosya_idleri), calisma, calisma)).fetchall()
    else:
        satirlar = bag.execute(
            f"SELECT d.id, d.ad, d.icerik FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id WHERE g.sirket_id = %s AND g.tarih = %s "
            f"AND {_PAKETE_GIRER} ORDER BY d.id", (gun.sirket_id, gun.tarih, calisma, calisma)).fetchall()
    bilgiler = _ekstre_bilgileri(bag, [int(k) for k, _, _ in satirlar])
    sirali = sirala(satirlar, lambda s: bilgiler.get(int(s[0]), []), lambda s: int(s[0]))
    return [KaynakDosya(no, str(ad), gorunen_ad(str(ad), bilgiler.get(int(k), [])), int(k), bytes(icerik))
            for no, (k, ad, icerik) in enumerate(sirali, start=1)]


# T-187: e-postanın gövde belgesinin ad eki — eposta_alma.epostayi_isle gövdeden çıkan belgeyi "<konu> (gövde).txt" adıyla kaydeder
# (Garanti'nin gövdedeki ekstresi, Denizbank'ın eksiz cevabı). Gövde belgesi e-postanın kendisidir, "ek" değil; veritabanında ayrı bir
# işareti yok, ad eki tek izi.
_GOVDE_EKI = " (gövde).txt"


def _gomme_secimi(bag: psycopg.Connection, calisma: int) -> tuple[dict[int, list[int]], dict[int, str]]:
    """Standart Excel'e gömülecek belgelerin seçimi (kural `gomulecek_dosyalar` başında): (gömülecek dosya numarası → adını ve sırasını
    veren, karşılaştırmada kullanılan ekstre dosyaları; kullanılan her ekstre dosyasının durumu — etiketler.GOMME kodu: "kendisi" tek
    başına gömülen ekstre, "epostasiyla" e-postasının içinde gömülen ek ya da gövde, "eposta_yerine" e-posta yerine tek başına gömülen
    ek). Çalıştırmanın kullanmadığı dosya durum sözlüğünde yoktur (Dosyalar sayfasında "gomulmedi")."""
    kullanilan: dict[int, list[int]] = defaultdict(list)  # üst belge (e-posta ya da ekstre dosyasının kendisi) → kullanılan ekstre dosyaları
    turler: dict[int, str] = {}
    for b_id, tur, d_id in bag.execute(
            "SELECT b.id, b.tur, d.id FROM mutabakat m JOIN ekstre e ON e.id = m.ekstre_id JOIN dosya d ON d.id = e.dosya_id "
            "JOIN dosya b ON b.id = COALESCE(d.ust_dosya_id, d.id) WHERE m.calisma_id = %s AND b.tur IN ('ekstre', 'eposta') "
            "ORDER BY b.id, d.id", (calisma,)).fetchall():
        turler[int(b_id)] = str(tur)
        if int(d_id) not in kullanilan[int(b_id)]:
            kullanilan[int(b_id)].append(int(d_id))
    parcalar: dict[int, set[int]] = defaultdict(set)  # e-posta → bütün parçaları (ekler + gövde belgesi); gövde belgeleri ayrıca
    govdeler: set[int] = set()
    for ust, d_id, ad in bag.execute("SELECT ust_dosya_id, id, ad FROM dosya WHERE ust_dosya_id = ANY(%s)",
                                     ([b for b, t in turler.items() if t == "eposta"],)).fetchall():
        parcalar[int(ust)].add(int(d_id))
        if str(ad).endswith(_GOVDE_EKI):
            govdeler.add(int(d_id))
    gomulecek: dict[int, list[int]] = {}
    durum: dict[int, str] = {}
    for b, dosyalar in kullanilan.items():
        if turler[b] == "ekstre":
            gomulecek[b], durum[b] = dosyalar, "kendisi"
        elif govdeler & set(dosyalar) or parcalar[b] <= set(dosyalar):  # ekstre gövdede ya da bütün ekleri kullanıldı: e-posta olduğu gibi
            gomulecek[b] = dosyalar
            durum.update(dict.fromkeys(dosyalar, "epostasiyla"))
        else:  # T-187: e-postada bu çalıştırmada kullanılmayan ek var — e-posta değil, yalnız kullanılan ekler, her biri kendi adıyla
            for d in dosyalar:
                gomulecek[d], durum[d] = [d], "eposta_yerine"
    return gomulecek, durum


def gomulecek_dosyalar(bag: psycopg.Connection, calisma: int) -> list[GomulecekBelge]:
    """Standart Excel'e (T-116) gömülecek belgeler, banka → IBAN → dosya numarası sırasıyla (T-189; e-posta içindeki ekstrelerin
    ilk IBAN'ına göre): (görünen ad, içerik). Ad T-188'in görünen adıdır ("GGAAYYYY BANKA SON4 PB" + yüklenen adın uzantısı; e-postada
    içindeki KULLANILAN ekstrelerden, uzantı e-postanın — .eml / .msg); simgenin altında ve nesnenin içinde bu ad görünür.
    YALNIZ çalıştırmanın karşılaştırmada kullandığı ekstreler — hesap sonucunun bağlandığı ekstre
    (mutabakat.ekstre_id) — ve ekstre e-postayla geldiyse o e-posta.
    🔴 T-176 (Tuğçe 06.10.2026, gerçek kullanım): eskiden günün BÜTÜN ekstreleri ve banka e-postaları gömülüyordu; sabah tek tuşla
    ortak posta kutusundan gelen başka şirketin (ör. Philip Morris Tütün Mamulleri) ekstreleri ve seçilmeyen kopyalar da Excel'e
    giriyordu. Şimdi listede olmayan hesabın / başka şirketin ekstresi, belge seçiminde seçilmeyen kopya, hiçbir hesaba bağlanmayan
    dosya, T-Base raporu, vadeli listesi ve tanınmayan dosya gömülmez.
    E-posta güne bağlanmaz, güne yalnız ekleri girer (dosyalar.py / eposta_alma.py; ek: dosya.ust_dosya_id = e-posta). Ek ayrıca
    gömülmez — e-postanın kendisi gömülür (Tuğçe de banka e-postasını gömüyor), ek onun içinde zaten vardır; aynı e-postanın birden
    çok eki kullanıldıysa e-posta bir kez girer. Ekler tek kattır (iletilen e-postanın ekleri okuyucuda düzleşir).
    🔴 T-187 (Tuğçe 10.10.2026, Word 1): e-postanın ekleri arasında bu çalıştırmada KULLANILMAYAN ek varsa (başka şirketin ekstresi,
    listede olmayan hesap, tanınmayan dosya — dosya.ust_dosya_id = e-posta olan ve mutabakat.ekstre_id → ekstre.dosya_id zincirinde
    olmayan ek) e-posta gömülmez: o ek e-postanın içinde Excel'e girerdi (T-176'nın e-posta yoluyla geri gelmesi). Yerine yalnız
    kullanılan ek(ler) gömülür, her biri kendi görünen adıyla. Bütün ekleri kullanılmışsa ya da ekstre e-postanın GÖVDESİNDEYSE (Garanti'nin
    HTML gövdesi, Denizbank'ın eksiz cevabı — gövde belgesi `_GOVDE_EKI` ile tanınır) e-posta olduğu gibi gömülür. Karar `_gomme_secimi`de;
    raporun Dosyalar sayfası her dosyada hangisinin olduğunu yazar (sessiz değil).
    Seçim çalıştırmanın kendi satırlarından kurulur: kapanmış eski bir çalıştırma da (T-106 ?calisma) kendi kullandıklarını gömer;
    gün sonradan değişse de aynı çalıştırma → aynı belgeler."""
    from .standart import GomulecekBelge

    gomulecek, _ = _gomme_secimi(bag, calisma)
    belgeler = {int(k): (str(ad), bytes(icerik)) for k, ad, icerik in bag.execute(
        "SELECT id, ad, icerik FROM dosya WHERE id = ANY(%s)", (list(gomulecek),)).fetchall()}
    bilgiler = _ekstre_bilgileri(bag, sorted({d for idler in gomulecek.values() for d in idler}))

    def ekstreleri(b: int) -> list[EkstreBilgisi]:
        """Belgenin sırasını ve adını belirleyen ekstreler: kendi ekstreleri; e-postada kullanılan eklerinin ekstreleri."""
        return [e for d in gomulecek[b] for e in bilgiler.get(d, [])]

    return [GomulecekBelge(gorunen_ad(belgeler[b][0], ekstreleri(b)), belgeler[b][1]) for b in sirala(gomulecek, ekstreleri, lambda b: b)]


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
        "WHERE eylem NOT IN ('rapor_indirildi', 'kanit_paketi_indirildi', 'eksik_ekstre_taslagi_indirildi', 'yonetici_ozeti_indirildi') " + sinir +
        "AND (nesne IN (%s, %s) OR (ayrinti ->> 'tarih' = %s AND COALESCE(ayrinti ->> 'sirket', %s) = %s) OR nesne = ANY(%s)) ORDER BY id",
        (*ek, gun.etiket, f"gun:{tarih}", tarih, gun.sirket_kodu, gun.sirket_kodu, nesneler)).fetchall()
