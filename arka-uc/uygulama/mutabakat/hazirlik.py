"""
Günün hazırlığı — günün dosyalarını okur (T-Base raporu, ekstreler, T-Base vadeli listesi), ekstreleri doğrular; kapsam için girdileri üretir.

- Her dosyanın türü içerikten bulunur (dosya_turu.py); rapor okuyucusu ya da ekstre okuyucusu seçilir.
- T-Base vadeli listesi (tür "investment", T-42a) yalnız işlem mutabakatı açıkken okunur (`islem_listesi`; çağıran ayarı verir, bu
  dosya saf kalır). Kapalıyken bugünkü gibi: tanınır, okunmaz, uyarı üretmez (T-98). Açıkken okunamayan liste de öteki dosyalar
  gibi hata koduyla `okunamayanlar`a girer (sessizce düşmez).
- Tuğçe'nin çalışma kitabı (tür "calisma_dosyasi") GİRDİ DEĞİLDİR: okunmaz, uyarı da üretmez. Bugün doğrudan yüklenemez (422,
  dosyalar.py); ama T-98'den ÖNCE yüklenip bir güne bağlanmış kitap veritabanında durur ve artık bu türle tanınır — "belge türü
  tanınmadı" diye her çalıştırmada uyarı vermesi, girdi olmayan bir dosyayı insana "okunamadı" diye göstermek olurdu.
- Hiç okunamayan dosya (bozuk, tanınmayan) `okunamayanlar`a hata koduyla ve nedeniyle girer: kapsamda uyarı olur, sessizce düşmez.
  Okuyucu beklenmedik hatayla çökerse neden sade cümledir; istisnanın kendisi yalnız günlüğe yazılır.
- Biçim, tür ve ekstre okuyucusunun sonucu belgeden SAF okumadır (okuma_onbellegi/saf.py; T-58): okuma önbelleğinden gelebilir (`saf`).
  Bu dosyanın öteki işleri — uzantı uyarısı, T-Base raporu ve vadeli listesi (gün ve dosya adı), kendi cümleleri, aşağıdaki gün ve geçmiş
  kuralları — önbelleğe girmez, her okumada yeniden yapılır.
- Çok hesaplı belgede okunamayan hesap (T-122, okuyucular/ekstre.KismiHata) `kismi`de taşınır: okunabilen hesaplar ekstre olarak girer,
  okunamayan hesap kapsamda "hesap_okunamadi" uyarısı olur (dosya, hesap, satır, kod, neden); karşılaştırmada o hesap "ekstre yok".
- Doğrulamadaki "önceki ekstre", ÇALIŞTIRMA ANINDA ELDE OLAN ekstreler arasından seçilir (`gecmis`): aynı IBAN'ın bu
  ekstreden önceki en yeni günü. O günün iki farklı kapanışı varsa hangisi olduğu tahmin edilmez (süreklilik denenmez).
  Sınır: önceki ekstrenin kendi doğrulaması dikkate alınmaz (v1); tutarsız bir önceki belge, ertesi günü de düşürebilir.
  Önceki ekstrenin para birimi de taşınır: bugünkünden farklıysa süreklilik denenmez (GPT S4). Günden çıkarılan dosyanın
  ekstresi geçmişe girmez (GPT S5, saklama.gecmis).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Protocol

from ..dogrulama import OncekiBelirsiz, dogrula
from ..dosya_turu import Tespit, uzanti_uyarilari
from ..okuma_onbellegi.saf import SafOkuma, saf_oku
from ..okuyucular import ekstre as ekstre_okuyucu  # noqa: F401 — testler okuyucuyu bu addan değiştirir (saf.py aynı modülü çağırır)
from ..okuyucular import tbase, tbase_doviz, tbase_yatirim
from ..okuyucular.ekstre import Ekstre, KismiHata
from ..okuyucular.tablo import OkumaHatasi
from ..okuyucular.tbase import RaporOkumasi
from ..okuyucular.tbase_doviz import DovizOkumasi
from ..okuyucular.tbase_yatirim import YatirimOkumasi
from ..takvim import ay_sonu_mu, is_gunu_mu, onceki_mutabakat_gunu
from .kapsam import GunBelgesi, OkunamayanDosya

_logger = logging.getLogger("parity.okuma")


class KapanisBilgisi(Protocol):
    """Geçmişteki bir ekstrenin süreklilik için gereken kısmı (okunmuş Ekstre ya da veritabanındaki kayıt)."""

    iban: str
    tarih: date
    kapanis: Decimal
    para_birimi: str


@dataclass(frozen=True)
class DosyaOkumasi:
    """Bir dosyanın okunması: türü, raporu, ekstreleri ya da vadeli listesi; hiç okunamadıysa nedeni (kod, açıklama)."""

    tespit: Tespit
    rapor: RaporOkumasi | None = None
    ekstreler: tuple[Ekstre, ...] = ()
    hata: tuple[str, str] | None = None  # kod: okuyucunun hata kodu (dosya, baslik, tutar…) ya da tur_taninmadi, okuyucu_hatasi
    islem: YatirimOkumasi | None = None  # T-Base vadeli listesi (yalnız işlem mutabakatı açıkken okunur, T-42a)
    doviz: DovizOkumasi | None = None  # T-Base döviz listesi (yalnız işlem mutabakatı + DOVIZ_LISTESI açıkken okunur, T-42c)
    kismi: tuple[KismiHata, ...] = ()  # T-122: çok hesaplı belgede okunamayan hesaplar (ekstreler okunabilenler)


_COKME = ("okuyucu_hatasi", "okuyucu bu belgeyi okuyamadı; belge insana düşer")


def dosyayi_oku(ad: str, icerik: bytes, gun: date | None = None, *, islem_listesi: bool = False, doviz_listesi: bool = False,
                saf: SafOkuma | None = None) -> DosyaOkumasi:
    """Dosyayı türüne göre rapor, ekstre ya da vadeli listesi okuyucusuyla okur; okunamazsa nedeni döner (sessizce düşmez).
    `gun`: dosyanın yüklendiği gün — tarih kolonu olmayan T-Base dışa aktarımı ve vadeli listesinin günü için (T-30, T-42a).
    `islem_listesi`: işlem mutabakatı açık mı (ayar ISLEM_MUTABAKATI); kapalıyken vadeli listesi okunmaz (bkz. dosya başı).
    `doviz_listesi`: döviz listesi okunsun mu (ayar DOVIZ_LISTESI; işlem mutabakatıyla birlikte, T-42c).
    `saf`: belgenin saf okuması (okuma önbelleğinden, T-58); verilmezse burada okunur."""
    saf = saf_oku(icerik, ad) if saf is None else saf
    tespit = Tespit(saf.bicim, saf.tur, uzanti_uyarilari(ad, saf.bicim))  # uzantı uyarısı dosya adından, her seferinde
    try:
        if tespit.tur == "tbase_raporu":
            return DosyaOkumasi(tespit, rapor=tbase.oku(icerik, tespit.bicim, ad=ad, gun=gun))
        if tespit.tur == "ekstre":
            if saf.cokme:  # çöküş saf okumada günlüğe yazıldı (yığın iziyle)
                return DosyaOkumasi(tespit, hata=_COKME)
            if saf.hata is not None:  # teknik hatanın cümlesi kalıbından bugünkü haliyle (T-102); öteki hata okuyucunun cümlesi
                return DosyaOkumasi(tespit, hata=(saf.hata.kod, saf.hata.cumle()))
            sonuc = saf.ekstre
            assert sonuc is not None  # tür "ekstre": ya sonuç ya hata ya çöküş (saf_oku)
            return DosyaOkumasi(tespit, ekstreler=sonuc.ekstreler, kismi=sonuc.kismi)  # T-122: okunabilen + okunamayan hesaplar
        if tespit.tur == "investment":
            if not islem_listesi:  # bayrak kapalı: T-98'deki gibi tanınır, okunmaz, uyarı da üretmez
                return DosyaOkumasi(tespit)
            return DosyaOkumasi(tespit, islem=tbase_yatirim.oku(icerik, tespit.bicim, ad=ad, gun=gun))
        if tespit.tur == "doviz_listesi":  # T-42c: iki bayrak da açıkken okunur; kapalıyken tanınır, okunmaz, uyarı üretmez
            if not (islem_listesi and doviz_listesi):
                return DosyaOkumasi(tespit)
            return DosyaOkumasi(tespit, doviz=tbase_doviz.oku(icerik, tespit.bicim, ad=ad, gun=gun))
        if tespit.tur in ("calisma_dosyasi", "talimat"):  # girdi değil / günlük okumada okunmaz, uyarı üretmez (talimat T-197: çalıştırmada islem_adimi okur)
            return DosyaOkumasi(tespit)
        return DosyaOkumasi(tespit, hata=("tur_taninmadi", f"belge türü tanınmadı ({tespit.bicim})"))
    except OkumaHatasi as hata:
        return DosyaOkumasi(tespit, hata=(hata.kod, str(hata)))
    except Exception:  # noqa: BLE001 — okuyucu beklenmedik hatayla çöktü (gerçek Akbank belgesi, T-52): belge insana düşer, sunucu 500 vermez
        _logger.exception("okuyucu çöktü: %s (%s)", ad, tespit.tur)  # teknik ayrıntı (istisna ve yığın izi) yalnız günlükte
        # 🔴 T-96 denetimi (30.09): uyarıya Python'un istisna metni giriyordu ("KeyError: …"); ekranda ve raporda insana sade cümle.
        return DosyaOkumasi(tespit, hata=_COKME)


def dosyalari_oku(dosyalar: Iterable[tuple[str, bytes]], gun: date | None = None) -> tuple[
        list[tuple[str, RaporOkumasi]], list[tuple[str, Ekstre]], list[OkunamayanDosya], list[tuple[str, KismiHata]]]:
    """(raporlar, ekstreler, okunamayanlar, kısmi hatalar) — her biri dosya adıyla; okunamayan hata koduyla ve nedeniyle; kısmi hata
    (T-122) çok hesaplı belgede okunamayan hesap — kapsam_kur'un `kismi` girdisi."""
    raporlar: list[tuple[str, RaporOkumasi]] = []
    ekstreler: list[tuple[str, Ekstre]] = []
    okunamayanlar: list[OkunamayanDosya] = []
    kismi: list[tuple[str, KismiHata]] = []
    for ad, icerik in dosyalar:
        okuma = dosyayi_oku(ad, icerik, gun)
        if okuma.rapor is not None:
            raporlar.append((ad, okuma.rapor))
        ekstreler += [(ad, e) for e in okuma.ekstreler]
        if okuma.hata is not None:
            okunamayanlar.append(OkunamayanDosya(ad, *okuma.hata))
        kismi += [(ad, k) for k in okuma.kismi]
    return raporlar, ekstreler, okunamayanlar, kismi


def gune_cek(e: Ekstre, gun: date, tatiller: Iterable[date] = ()) -> Ekstre:
    """Dönem ekstresi (ay sonu, T-115) dönem içindeki güne, anlık günlük belge yüklendiği önceki güne çekilir; hafta sonuna / tatile düşen
    ay sonu gününe önceki günün ekstresi yazılır — dört kural (3. kural dönemsiz belge için: _anlik_belgeyi_cek; 4. kural günden ÖNCEKİ
    tarihli belge için: _ay_sonu_gunune_cek):
    1. Hareketlerin hepsinin işlem tarihi biliniyorsa (T-117, Tuğçe 02.10: "ilgili gün için mutlaka bakiye var: ya geçmiş günün aynısı ya
       da 0"): günün kapanışı = dönem kapanışı − günden SONRAKİ hareketler; hareketler güne kadar olanlar; açılış dönem başı. Bankanın
       toplamları artık belgeyle tutmaz, silinir. 🔴 Gerçek VakıfBank taraması 25.05–01.06 (26.05 klasöründe) ve Akbank "hesap
       hareketleri" dökümü: dönem sonu bakiyesi 01.06'nındı, 26.05 "başka gün" oluyordu. Günden sonra hareket yoksa yalnız tarih değişir.
    2. Tarihi bilinmeyen hareket varsa eski kural: dönem günün ötesine YALNIZ iş günü olmayan günlerle uzanıyorsa güne yazılır: 🔴 Ziraat'in
       30.04 belgesi "30.04.2026 - 02.05.2026" (1 Mayıs tatil + Cumartesi); arada iş günü varsa dokunulmaz (o günde hareket olmuş olabilir).
    Dönem günü kapsamıyorsa (gün dönemden önce ya da sonra) dokunulmaz: belge gerçekten başka güne aittir — 4. kural dışında.
    5. (P1, inceleme 31.10; Mehmet 01.11.2026 "sessiz yanlış OK kapansın") Kendi gününe tarihli SABAH cetveli ("22/09 08:00 itibari ile"
       22.09 klasöründe) günün kapanışı değil başlangıcıdır — bankanın günü sabah biter: bir önceki mutabakat gününün kapanışıdır
       (sabah/gun_karari.sahip_gunu ile aynı karar). Önceki güne tarihlenir: bu günde "yanlış gün" (insana düşer), önceki günün klasöründe
       kural 3 ile o günün kapanışı. 🔴 Olduğu gibi karşılaştırılınca günün hareketleri görünmeden OK çıkıyordu (Yapı Kredi TL, elle
       yüklenen aynı sabahın cetveli). Gün içi cetveli (16:46) kendi gününde kalır (Tuğçe 01.11: gelen ekstre yeter) ama karşılaştırma
       OK'ı notlar: "bakiye saat 16:46 itibarıyla" (karsilastirma.ok_anlik; ekstre.gun_ici_saati)."""
    if e.tarih == gun and e.bakiye_ani == "gun_basi":
        return replace(e, tarih=onceki_mutabakat_gunu(gun, tatiller))
    if e.tarih < gun:
        return _ay_sonu_gunune_cek(e, gun, tatiller)
    if e.donem_basi is None:
        return _anlik_belgeyi_cek(e, gun, tatiller)
    if not (e.donem_basi <= gun < e.tarih):
        return e
    # Kural 1 yalnız hareket listesi güvenilirse: tarihli hareketler var; ya da hiç hareket yok VE açılış = kapanış (dönem boyunca
    # değişmemiş). Hareket listelemeyen okuyucunun kapanışı aradaki güne taşınmaz (o günün bakiyesi başka olabilir; fail-closed).
    tarihli = bool(e.hareketler) and all(h.islem_tarihi is not None for h in e.hareketler)
    hareketsiz = not e.hareketler and e.acilis is not None and e.acilis == e.kapanis
    if tarihli or hareketsiz:
        sonraki = [h for h in e.hareketler if h.islem_tarihi > gun]  # type: ignore[operator]
        if not sonraki:
            return replace(e, tarih=gun)
        kapanis = e.kapanis - sum((h.tutar for h in sonraki), Decimal(0))
        return replace(e, tarih=gun, kapanis=kapanis, hareketler=tuple(h for h in e.hareketler if h.islem_tarihi <= gun),  # type: ignore[operator]
                       banka_borc_toplami=None, banka_alacak_toplami=None)
    kume = set(tatiller)
    aradakiler = (gun + timedelta(days=k) for k in range(1, (e.tarih - gun).days + 1))
    if all(not is_gunu_mu(t, kume) for t in aradakiler):
        return replace(e, tarih=gun)
    return e


def _ay_sonu_gunune_cek(e: Ekstre, gun: date, tatiller: Iterable[date]) -> Ekstre:
    """Kural 4 (T-158; ürün sahibi 05.10.2026 "evet") — ay sonu günü hafta sonuna ya da tatile denk gelince (31.01.2026 ve 28.02.2026
    Cumartesi) günden ÖNCEKİ bir günün ekstresi ay sonu gününe yazılır, arada iş günü yoksa: iş günü olmayan gün bakiyeyi değiştirmez
    (değiştirdiyse T-Base / SAP ile fark olarak görünür, sessiz kalmaz). Anlık belge (sabah ya da gün içi cetveli, bakiye_ani) çekilmez:
    o anın bakiyesidir, günün kapanışı değil. Dönem başı ekstrenin kendi başı ya da günü olur: süreklilik ekstrenin kendi önceki gününe göre
    denetlenir (aynı belge Cuma'nın gününde de durabilir). 🔴 B5 (04.10 gece): 28.02'de Citibank TL ile Yapı Kredi USD ve EUR Cuma
    ekstresiyle "yanlış gün" oluyordu; bakiyeleri T-Base ve SAP'a eşitti (Tuğçe'nin ay sonu klasörü). Sabah tek tuş e-postayı yine Cuma'ya
    alır (sabah/gun_karari.sahip_gunu: tek sahip); ay sonu gününe gerekirse aynı belge elle de yüklenir.
    Çekilmez: günden SONRA tarihli hareketi olan belge (İş Bankası "30.01 08:00 – 01.02 07:59": Pazar sabahının hareketi kapanışta;
    takvim gününe göre düşmek bankanın gün sınırını bilmez — eskisi gibi "yanlış gün", insana düşer). Hesabın o güne düşen başka bir
    belgesi varsa çekilen belge kullanılmaz (okuma.gunu_oku, hesaba bağlandıktan sonra karar verir: mükerrer belge çıkmasın)."""
    kume = set(tatiller)
    if is_gunu_mu(gun, kume) or not ay_sonu_mu(gun) or e.bakiye_ani:
        return e
    if any(h.islem_tarihi is not None and h.islem_tarihi > gun for h in e.hareketler):
        return e
    if any(is_gunu_mu(e.tarih + timedelta(days=k), kume) for k in range(1, (gun - e.tarih).days)):
        return e
    return replace(e, tarih=gun, donem_basi=e.donem_basi or e.tarih)


def _anlik_belgeyi_cek(e: Ekstre, gun: date, tatiller: Iterable[date]) -> Ekstre:
    """Kural 3 (04.10.2026) — anlık günlük belge (`e.bakiye_ani`; Yapı Kredi günlük cetveli "22/09/2026 tarih 08:00 itibari ile", hareketler
    bir önceki günlük gönderimden beri) günden SONRAKİ bir ana aitse, günün sonu ile o an arasında bakiyenin değişmediği belgeden ve
    takvimden biliniyorsa günün kapanışıdır: bankanın günü sabah biter (İş Bankası 08:00–07:59 kararı, donem_gunu), iş günü olmayan gün
    bakiye değiştirmez (kural 2). Şartların hepsi:
    a. belge hareket görmemiş — hareket yok ve açılış = kapanış ("bir önceki gönderinizden itibaren hareket görmemiştir");
    b. gün ile belgenin günü ARASINDAKİ günlerin hepsi iş günü değil (arada iş günü varsa o günün hareketi bu belgeden bilinmez);
    c. belgenin günü iş günüyse an sabah gönderimi ("gun_basi": o günün işi başlamamış). Gün içi an (16:46) çekilmez: aynı gün daha
       önce gönderim olmuş olabilir (26.06: 13:45 ve 16:46), o sabahın hareketi bu belgeden bilinmez.
    Biri tutmazsa (hareketli belge, arada iş günü, iş gününde gün içi an, anı bilinmeyen belge) dokunulmaz: bugünkü gibi "yanlış gün", insana
    düşer. 🔴 Eylül 2026 toplu koşusu: Tuğçe 21.09'dan itibaren günün klasörüne ertesi sabahın cetvelini (22/09 08:00 → 21.09), 04.09
    (Cuma) klasörüne Pazar 16:46'nın döviz cetvellerini koyuyor; 17 hesap-gün "yanlış gün" oluyordu. Eylül'de hesaplar hareketsiz (T-Base /
    SAP kıyası günü ayırt etmiyor); Haziran'da TL hesabı 17.06'da hareket gördü ve 18.06 klasöründeki 19/06 08:01 cetvelinin kapanışı
    18.06'nın T-Base / SAP kapanışına eşit, 16.06'nınkinden farklı çıktı (kıyas yalnız bellekte; değer yazılmadı)."""
    if not e.bakiye_ani or not gun < e.tarih or e.hareketler or e.acilis is None or e.acilis != e.kapanis:
        return e
    kume = set(tatiller)
    if any(is_gunu_mu(gun + timedelta(days=k), kume) for k in range(1, (e.tarih - gun).days)):
        return e
    if is_gunu_mu(e.tarih, kume) and e.bakiye_ani != "gun_basi":
        return e
    return replace(e, tarih=gun)


def onceki_kapanis(e: Ekstre, gecmis: Iterable[KapanisBilgisi]) -> tuple[date, Decimal, str] | OncekiBelirsiz | None:
    """Aynı IBAN'ın bu ekstreden önceki en yeni günü, o günün kapanışı ve para birimi. Önceki ekstre hiç yoksa None (ilk gün);
    o günün kapanışları farklıysa (mükerrer belge) OncekiBelirsiz — ilk günden ayrı tutulur, tahmin edilmez (T-65).
    Dönem ekstresinde (ay sonu, T-115) "önceki" dönem BAŞINDAN önceki gündür: 01–30.06 ekstresinin açılışı 31.05'in kapanışıyla
    karşılaştırılır, ay içindeki bir günle değil."""
    kesim = e.donem_basi or e.tarih
    onceler = [o for o in gecmis if o.iban == e.iban and o.tarih < kesim]
    if not onceler:
        return None
    en_yeni = max(o.tarih for o in onceler)
    kapanislar = {(o.kapanis, o.para_birimi) for o in onceler if o.tarih == en_yeni}
    if len(kapanislar) != 1:
        return OncekiBelirsiz(en_yeni)
    [(kapanis, para_birimi)] = kapanislar
    return en_yeni, kapanis, para_birimi


def hareketsiz_bakiye(e: Ekstre, gecmis: Iterable[KapanisBilgisi]) -> Ekstre:
    """Hareketsiz, bakiyesiz belgenin (bakiye_kaynagi "hareketsiz_belge", T-118) bakiyesi — Tuğçe 02.10: "ilgili gün için mutlaka bakiye
    var: ya geçmiş günün aynısı ya da 0"; ürün sahibi 02.10: "dünkü bakiye, yoksa 0". Aynı hesabın önceki günkü kapanışı (hareket yoksa bakiye
    değişmemiştir) → "onceki_gun" (tarihi yanında); önceki ekstre hiç yoksa 0 → "sifir". Açılış = kapanış: hareket ve süreklilik denetimi
    olağan yoldan tutar. Çözülmez (belge çözülmemiş kalır → doğrulamada OKUNAMADI, tahmin yok): hesap bağlanmamış (IBAN yok), önceki gün
    belirsiz (mükerrer belge) ya da para birimi farklı. Görünürlük: sonuç nedeninde "hareketsiz gün kuralı" (karsilastirma._sonuc)."""
    if e.bakiye_kaynagi != "hareketsiz_belge" or not e.iban:
        return e
    onceki = onceki_kapanis(e, gecmis)
    if onceki is None:
        # 🔴 Gerçek 31.08 (kutu, 02.10 gece): Decimal(0) iki ondalıksız kaydediliyor, veritabanının `tutar` alanı (scale = 2) reddediyor, çalıştırma 500 veriyordu
        return replace(e, acilis=Decimal("0.00"), kapanis=Decimal("0.00"), bakiye_kaynagi="sifir")
    if isinstance(onceki, OncekiBelirsiz) or onceki[2] != e.para_birimi:
        return e
    return replace(e, acilis=onceki[1], kapanis=onceki[1], bakiye_kaynagi="onceki_gun", bakiye_kaynagi_tarihi=onceki[0])


def dogrulanmis(ekstreler: list[tuple[str, Ekstre]], gecmis: Iterable[KapanisBilgisi], tatiller: Iterable[date] = ()) -> list[GunBelgesi]:
    """Günün ekstrelerini, çalıştırma anında elde olan geçmişe göre doğrular (`tatiller`: süreklilikte boşluk sayılmayan günler, T-38)."""
    gecmis = list(gecmis)
    ekstreler = [(ad, hareketsiz_bakiye(e, gecmis)) for ad, e in ekstreler]  # T-118: önce bakiye çözülür, sonra doğrulanır
    return [GunBelgesi(ad, e, dogrula(e, onceki_kapanis(e, gecmis), tatiller)) for ad, e in ekstreler]
