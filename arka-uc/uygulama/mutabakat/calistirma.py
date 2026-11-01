"""
Günün mutabakatını çalıştırma (T-15) — günün dosyaları → okuma → doğrulama → kapsam → karşılaştırma → kayıt. Gün = şirket + tarih.

- Hepsi TEK veritabanı işleminde: okunanlar saklanır, günün önceki çalıştırması geçersiz olur, sonuçlar ve denetim kaydı
  yazılır. Çağıran işlemi kaydeder; hata olursa hiçbir iz kalmaz.
- Rapor yoksa, aynı güne iki rapor varsa ya da beklenen hesap listesi boşsa açık hata (KapsamHatasi); gün başlamaz.
- Karşılaştırma hazine ve muhasebe teyidini BEKLEMEZ (T-120, ürün sahibi 03.10: OK "o taraftan bilgi aldım" teyididir, yalnız günü
  kapatmadan önce şart — onaylar.py, teyit.py); yeniden hesaplama da beklemez. 🔴 Eskiden iki OK olmadan gün başlamıyordu
  (`ok_eksik`): Tuğçe OK'yi önceki günün işi bittikten sonra Teams'ten / e-postayla alıyor, karşılaştırma boşuna bekliyordu.
  Son onayla kapanmış gün yeniden çalıştırılmaz (`gun_kapali`).
- `yeniden_hesapla`: ayar ya da hesap listesi değişince kapanmamış günler (bütün şirketlerin) kendiliğinden yeniden hesaplanır;
  hesaplanamayan günün sonucu geçersiz bırakılır (eski ayarla çıkmış sonuç geçerli görünmesin). Kural değişikliği (yeni sürüm, ör.
  T-171 / T-172) eski açık günleri kendiliğinden yeniden hesaplamaz: gün "Yeniden çalıştır"la yeni kuralı alır (onaylar düşer);
  kapanmış gün hiç değişmez. T-171'in rozeti ve Fark sütunu kayıttaki kapanışlardan kurulduğu için eski günde de görünür
  (sorgular.satir_tbase_sap_farki); neden cümlesinin eki ve T-172'nin hafta sonu notu yalnız yeniden çalıştırınca gelir.
- `sonraki_gunleri_yenile`: bir günün dosyası, belge seçimi değişince ya da gün yeniden çalıştırılınca, o belgelerin en eski
  ekstre tarihinden SONRAKİ öteki açık günler (aynı şirketin, geçerli sonucu olanlar) yeniden hesaplanır — sürekliliği bu
  belgelere dayanan gün, dosyanın bağlandığı günden önce de olabilir (GPT S5, Y2). Kapanmış gün dokunulmaz kalır.
- Sonucu etkileyen ayarlar (tolerans, tarih bazı, kesim saati) ve kullanılan dosyaların özetleri çalıştırmayla birlikte
  saklanır: sonuç hangi ayar ve hangi dosyalarla çıktı, sonradan gösterilebilir.
- Günün dosyaları okuma önizlemesiyle AYNI yoldan okunur (okuma.py); aynı adlı iki dosyanın adına numarası eklenir.
- Çatışan belgede insanın seçimi (T-17, gun_secimi): o hesap-gün için yalnız seçilen dosyanın ekstresi karşılaştırmaya
  girer; ötekiler "seçimle dışarıda" uyarısıyla gösterilir.
- Şirket (T-36): beklenen liste yalnız günün şirketinin hesaplarıdır. Günün dosyalarında ÖTEKİ şirketin hesabına ait ekstre ya
  da rapor satırı varsa (karışık gelen e-posta, bütün şirketleri içeren T-Base dökümü) karşılaştırmaya girmez;
  `baska_sirketin_hesabi` uyarısıyla görünür — "listede olmayan hesap" sanılmaz, sessizce de düşmez.
- İşlem mutabakatı (T-42a; ayar ISLEM_MUTABAKATI, istek boyunca islem_ayari.py): açıkken günlük karşılaştırmadan SONRA günün vadeli
  listesi AYNI GunSonucu'yla karşılaştırılır (islem_adimi.py) ve aynı işlemde yazılır (islem_saklama.py); uyarıları çalıştırmanın
  uyarılarına, sayıları denetim kaydına girer. Liste yoksa, birden çok ya da okunamamışsa gün DURMAZ. Kapalıyken hiçbir şey değişmez.
  Bayrak bir kez okunur ve okumaya da verilir: çalıştırmanın okuduğu liste ile karşılaştırdığı liste aynı kalır.
"""

from __future__ import annotations

import logging
from dataclasses import replace

import psycopg

from .. import denetim, doviz_ayari, en_son_ekstre_ayari, ilerleme, islem_ayari, talimat_ayari
from ..kullanicilar import Kullanici
from . import saklama
from .en_son_ekstre import UYARI_KODU, belge_zamanlari, otomatik_secim
from .gun import Gun
from .gun_durumu import calismayi_bozar, gun_kapali_mi, gunu_kilitle
from .doviz_adimi import doviz_adimi
from .islem_adimi import talimat_adimi, vadeli_adimi
from .islem_saklama import doviz_sakla, gunun_talimatlari, talimatlari_sakla
from .sirket_adi import sirket_adi
from .islem_saklama import sakla as islemleri_sakla
from .kapsam import KapsamHatasi, Uyari, baska_sirketin_satirlari_uyarisi, eslesmeyen_uyarisi, kapsam_kur
from .karsilastirma import GunSonucu, karsilastir
from .okuma import gunu_oku


_logger = logging.getLogger("parity.calistirma")


def calistir(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str = "",
             neden: str = "yeniden çalıştırıldı") -> tuple[int, GunSonucu]:
    """Günün mutabakatı; (çalıştırma numarası, sonuç). Kaydetme (commit) çağıranın işidir."""
    ilerleme.basla(gun, "calistirma")  # T-59: ekran adımları canlı görür; hata olursa da kayıt "tamamlandı"ya çekilir
    try:
        return _calistir(bag, gun, kullanici, adres, neden)
    finally:
        ilerleme.bitir(gun)


def _calistir(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, neden: str) -> tuple[int, GunSonucu]:
    gunu_kilitle(bag, gun)  # T-28: kapanış denetimi ile yeni sonuç arasına son onay giremesin
    if gun_kapali_mi(bag, gun):
        raise KapsamHatasi("gun_kapali", f"{gun.sirket_kodu} {gun.tarih:%d.%m.%Y} son onayla kapandı; yeniden çalıştırılamaz")
    hesaplar = saklama.beklenen_hesaplar(bag, gun.sirket_id)
    if not hesaplar:
        raise KapsamHatasi("hesap_listesi_bos", f"{gun.sirket_kodu} için beklenen hesap listesi boş; önce hesaplar eklenmeli")
    islem = islem_ayari.acik_mi()  # T-42a: bir kez okunur, okumaya da verilir (dosya başı)
    okuma = gunu_oku(bag, gun, islem_listesi=islem)
    raporlar, belgeler = okuma.raporlar(), okuma.belgeler()
    insan = dict(bag.execute("SELECT iban, dosya_id FROM gun_secimi WHERE sirket_id = %s AND tarih = %s", (gun.sirket_id, gun.tarih)).fetchall())
    tarih = gun.tarih
    # T-196 (EN_SON_EKSTRE açıkken): aynı kapanışlı çatışmada en son gönderilen kendiliğinden esas alınır; insanın seçimi önde.
    # Kapalıyken `otomatik` boş: bugünkü yol (en_son_ekstre.py dosya başı).
    otomatik = (otomatik_secim(okuma, tarih, belge_zamanlari(bag, [d for d, _, _ in belgeler]), insan)
                if en_son_ekstre_ayari.acik_mi() else {})
    secim = {**otomatik, **insan}
    disarida = [b for d, _, b in belgeler if b.ekstre.iban in secim and b.ekstre.tarih == tarih and d != secim[b.ekstre.iban]]
    # Öteki şirketlerin hesapları karşılaştırmaya girmez; uyarı olarak görünür (T-36)
    baskasinin = saklama.baska_sirketlerin_hesaplari(bag, gun.sirket_id)
    baska_belgeler = [b for _, _, b in belgeler if b.ekstre.iban in baskasinin and b not in disarida]
    uyarilar = [Uyari(UYARI_KODU if b.ekstre.iban in otomatik else "secimle_disarida", f"{b.dosya} ({b.ekstre.iban})") for b in disarida]
    uyarilar += [Uyari("baska_sirketin_hesabi", f"{b.dosya} ({b.ekstre.iban} → {baskasinin[b.ekstre.iban]})") for b in baska_belgeler]
    # T-48: hesaba bağlanamayan ekstre (hesap no listede yok ya da birden çok hesaba düşüyor) karşılaştırmaya girmez, insana düşer.
    # Bu iki uyarının ayrıntısı kalıp + değerle kurulur: İngilizce ekranda ve raporda Türkçe parça kalmasın (T-96, kapsam.Uyari)
    uyarilar += [eslesmeyen_uyarisi(ad, e.ekstre, e.durum, e.adaylar) for ad, e in okuma.eslesmeyenler()]
    suzulmus_raporlar = []
    for ad, okunan, _ in raporlar:
        baska_satirlar = [s for s in okunan.satirlar if s.iban in baskasinin]
        if baska_satirlar:
            for kod in sorted({baskasinin[s.iban] for s in baska_satirlar}):
                uyarilar.append(baska_sirketin_satirlari_uyarisi(ad, kod, sum(1 for s in baska_satirlar if baskasinin[s.iban] == kod)))
            okunan = replace(okunan, satirlar=tuple(s for s in okunan.satirlar if s.iban not in baskasinin))
        suzulmus_raporlar.append((ad, okunan))
    kapsam = kapsam_kur(tarih, hesaplar, suzulmus_raporlar, [b for _, _, b in belgeler if b not in disarida and b not in baska_belgeler],
                        okuma.okunamayanlar(), okuma.kismi_hatalar())  # T-122: çok hesaplı belgenin okunamayan hesapları uyarı olur
    kapsam = replace(kapsam, uyarilar=kapsam.uyarilar + tuple(uyarilar))
    tolerans, tarih_bazi, kesim_saati, onay_kademesi = bag.execute("SELECT tolerans, tarih_bazi, kesim_saati, onay_kademesi FROM ayarlar").fetchone()
    ilerleme.adim(gun, "karsilastiriliyor", hesap=len(hesaplar))
    sonuc = karsilastir(kapsam, tolerans)
    vadeli = vadeli_adimi(okuma.islem_listeleri(), sonuc, baskasinin) if islem else None  # AYNI GunSonucu (yatirim.py)
    if vadeli is not None:
        sonuc = replace(sonuc, uyarilar=sonuc.uyarilar + vadeli.uyarilar)
    # T-197 (TALIMAT_KONTROLU açıkken; vadeli adımı varken): günün talimatları okunur, vadeli satırlarıyla eşleştirilir; kapalıyken yok
    doviz = doviz_adimi(okuma.doviz_listeleri()) if vadeli is not None and doviz_ayari.acik_mi() else None  # T-42c (DOVIZ_LISTESI açıkken)
    if doviz is not None:
        sonuc = replace(sonuc, uyarilar=sonuc.uyarilar + doviz.uyarilar)
    talimat = (talimat_adimi(gunun_talimatlari(bag, gun), vadeli, doviz, unvan=_sirket_adi(bag, gun))
               if vadeli is not None and talimat_ayari.acik_mi() else None)
    if talimat is not None:
        sonuc = replace(sonuc, uyarilar=sonuc.uyarilar + talimat.uyarilar)
    ilerleme.adim(gun, "kaydediliyor", hesap=len(hesaplar))

    hesap_no = {h.iban: h.kimlik for h in hesaplar if h.kimlik is not None}
    rapor_ad, rapor_okuma, rapor_dosya = next(r for r in raporlar if r[0] == sonuc.rapor_dosyasi)
    rapor_no = saklama.raporu_sakla(bag, rapor_dosya, rapor_okuma, hesap_no)
    ekstre_no = {id(belge): saklama.ekstreyi_sakla(bag, dosya_id, sira, belge, hesap_no) for dosya_id, sira, belge in belgeler}
    ayar = {"tolerans": f"{tolerans:f}", "tarih_bazi": tarih_bazi, "kesim_saati": kesim_saati.strftime("%H:%M"),
            "onay_kademesi": onay_kademesi}  # T-62: çalıştırma kendi onay zincirini taşır
    calisma = saklama.calismayi_kaydet(bag, gun, sonuc, ayar, okuma.ozetler(), kullanici.id, rapor_no, ekstre_no, neden,
                                       baslatan_ad_soyad=kullanici.ad_soyad)  # T-89: rapor çalıştıranı o anki adıyla yazar
    if vadeli is not None:
        satir_no = islemleri_sakla(bag, calisma, vadeli, ekstre_no)
        doviz_no = doviz_sakla(bag, calisma, doviz) if doviz is not None else {}
        if talimat is not None:
            talimatlari_sakla(bag, calisma, talimat, satir_no, doviz_no)
    denetim.yaz(bag, "mutabakat_calistirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"calisma:{calisma}",
                ayrinti={**gun.denetim(), "rapor": rapor_ad, "dosya_sayisi": len(okuma.dosyalar), "sayilar": sonuc.sayilar(), "ayarlar": ayar,
                         **({"islem_sayilari": {"vadeli": vadeli.sayilar(), **({"doviz": doviz.sayilar()} if doviz is not None else {})}}
                            if vadeli is not None else {}),
                         **({"talimat_sayilari": talimat.sayilar()} if talimat is not None else {})},
                adres=adres)
    return calisma, sonuc


_sirket_adi = sirket_adi  # T-197 unvan kontrolünün adı; tek kaynak mutabakat/sirket_adi.py (T-201 klasörden alma da onu kullanır)


def _gecerli_gunler(bag: psycopg.Connection, kosul: str = "", parametreler: tuple = ()) -> list[Gun]:
    """Geçerli sonucu olan günler (şirketleriyle), tarih sırasıyla; `kosul` ek süzgeç (AND ile başlar)."""
    return [Gun(s, k, t) for s, k, t in bag.execute(
        "SELECT c.sirket_id, s.kod, c.tarih FROM mutabakat_calismasi c JOIN sirket s ON s.id = c.sirket_id "
        f"WHERE c.durum = 'gecerli' {kosul} ORDER BY c.tarih, s.kod", parametreler).fetchall()]


def yeniden_hesapla(bag: psycopg.Connection, neden: str, kullanici: Kullanici, adres: str = "") -> list[Gun]:
    """Geçerli sonucu olan ve kapanmamış günleri (bütün şirketler) tarih sırasıyla yeniden hesaplar; hesaplananlar."""
    return [g for g in _gecerli_gunler(bag) if not gun_kapali_mi(bag, g) and gunu_yenile(bag, g, neden, kullanici, adres)]


def sonraki_gunleri_yenile(bag: psycopg.Connection, gun: Gun, neden: str, kullanici: Kullanici, adres: str = "",
                           esik: object = None) -> list[Gun]:
    """Bu günün belgelerine bağlı öteki açık günleri (aynı şirketin) yeniden hesaplar: `esik`ten (belgelerin en eski ekstre
    tarihi; verilmezse bu gün) SONRAKİ, geçerli sonucu olan, kapanmamış günler — bu günün kendisi hariç, tarih sırasıyla.
    🔴 GPT Y2 (27.09.2026): dosyanın bağlandığı gün değil, içindeki ekstrenin tarihi belirleyicidir (23 tarihli ekstre 25'e
    yüklenmişse 24 etkilenir); önceden yalnız 25'ten sonraki günlere bakılıyordu."""
    baslangic = min(esik, gun.tarih) if esik else gun.tarih  # type: ignore[type-var]
    gunler = _gecerli_gunler(bag, "AND c.sirket_id = %s AND c.tarih > %s AND c.tarih <> %s", (gun.sirket_id, baslangic, gun.tarih))
    return [g for g in gunler if gunu_yenile(bag, g, neden, kullanici, adres)]


def gunu_yenile(bag: psycopg.Connection, gun: Gun, neden: str, kullanici: Kullanici, adres: str = "") -> bool:
    """Günü yeniden hesaplar; hesaplanamazsa (rapor yok, hesap listesi boş…) eski sonucu geçersiz bırakır. Hesaplandıysa True.

    🔴 T-28: gün, listeye alındıktan sonra (başka bir işlemde son onayla) kapanmış olabilir. Kilit alınıp yeniden bakılır:
    kapandıysa dokunulmaz — yoksa "hesaplanamadı" diye kapanmış günün sonucu geçersiz kılınırdı.
    """
    gunu_kilitle(bag, gun)
    if gun_kapali_mi(bag, gun):
        return False
    try:
        calistir(bag, gun, kullanici, adres, neden)
        return True
    except KapsamHatasi:
        calismayi_bozar(bag, gun, neden)  # hesaplanamadı: eski girdilerle çıkmış sonuç geçerli kalmasın
        return False
