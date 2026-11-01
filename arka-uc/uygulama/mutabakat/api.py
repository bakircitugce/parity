"""
Mutabakat adresleri (T-15) — günün dosyaları, çalıştırma, sonuç. Gün = şirket + tarih (T-36): şirket `X-Sirket` başlığı ya da
`?sirket=KOD` ile söylenir; kullanıcının tek şirketi varsa söylenmeyebilir (sirketler.py).

  GET    /api/gunler/{tarih}                     günün dosyaları ve son geçerli çalıştırmanın özeti
  POST   /api/gunler/{tarih}/dosyalar/{dosya}    yüklenmiş bir dosyayı güne ekler (hazırlayan, yönetici)
  DELETE /api/gunler/{tarih}/dosyalar/{dosya}    güne yanlış eklenen dosyayı çıkarır (hazırlayan, yönetici)
  POST   /api/gunler/{tarih}/sifirla             günü baştan alır: bütün dosyaları çıkarır; cevap GET ile aynı gövde (hazırlayan, yönetici)
  POST   /api/gunler/{tarih}/calistir            günün mutabakatını çalıştırır (hazırlayan, yönetici)
  GET    /api/gunler/{tarih}/sonuc?dil=tr|en     son geçerli çalıştırmanın sonuçları, uyarıları, sayıları
  GET    /api/gunler/{tarih}/ilerleme            sunucu bu gün için şu an hangi adımda (okuma / çalıştırma; T-59 canlı ilerleme)

Tutarlar düz metin döner ("1234.56"; arayüz dile göre biçimler), boş olan null. Gün başlatılamazsa 409 ve nedenin kodu
(rapor_yok · birden_cok_rapor · hesap_listesi_bos). Her yazma denetim kaydında. Sonucun nedeni `dil`de (varsayılan tr).
Başka şirketin belgesi güne eklenmez (409 dosya_baska_sirketin); başka şirketin günü okunamaz (403 sirket_yetkisi_yok).

Günü sıfırlama: günün bütün dosyaları TEK DOSYA ÇIKARMA ile aynı yoldan çıkar (_dosyayi_cikar; her dosya için aynı denetim
kaydı), OK'ler düşer, geçerli sonuç onaylarıyla geçersiz olur; gün "Başlamadı"ya döner, özet "gun_sifirlandi" kaydına yazılır.
Dosyaların kendisi ve okunmuş ekstreleri silinmez (kanıt; arşivde durur, süreklilik geçmişine girmez). Kapanmış gün
sıfırlanmaz (409 gun_kapali; kapanan gün bu yoldan açılmaz — bilinçli; tek yol nedenli yeniden açmadır, T-106). Boş gün 200 döner
ve iz bırakmaz (çift tıklama zararsız).
Gün gövdesi ay sonunu da söyler (T-87): aySonu ve aySonuAcikHesap (ay_sonu.py); ekran onay adımında uyarır, kural sunucuda.
İşlem mutabakatı açıkken ay sonunun işlem denkliği de (T-107): aySonuAcikIslem ve aySonuIslemKontrol (ay_sonu_islem.py); kapalıyken yok.
İşlem mutabakatı (T-42a) açıkken gün gövdesinde "islemMutabakati": true, sonuç ve çalıştırma gövdelerinde "islemler" (vadeli, kredi,
döviz — islem_api.py, islem_sorgular.py); kapalıyken ikisi de HİÇ yok, gövdeler bugünküyle birebir aynı.
Eksik ekstre taslakları (T-134, ayar EKSIK_EKSTRE_TASLAGI) açıkken gün gövdesinde "eksikEkstreTaslagi": true (ekran sabah toplamada ve
Sonuç adımında taslak düğmelerini çizer; eksik_ekstre_ayari.py); kapalıyken alan HİÇ yok.
Gün gövdesi "genisExcelYalnizYonetici" (T-116 2. adım, göç 0025) bayrağını da taşır: açıkken ekran yönetici olmayana rapor adımındaki
"Mutabakat raporu" kartını göstermez (sunucu da 403 verir — rapor/api.py); her zaman vardır (false = bugünkü davranış).
Gün gövdesi hazine ve muhasebe teyidini de taşır (T-120, teyit.py): "teyit" (nereden, kim, ne zaman; yoksa null) ve "teyitDustu"
(günün dosyaları değiştiği için düştü mü — ekran "yeniden işaretleyin" der). "oklar" eski biçimiyle yerinde (ekip → kayıt).
Günü yeniden açma (T-106, kapanislar.py): ayar açıkken "yenidenAcma" {sonrakiKapaliGunler}; gün daha önce yeniden açıldıysa
"oncekiKapanislar". İkisi de yoksa alan hiç yok — ayar kapalı ve gün hiç açılmamışsa gövde bugünküyle birebir aynı. Kapanmış gün bu
dosyanın yollarıyla hâlâ değiştirilemez (409 gun_kapali); yeniden açma ayrı adrestir (yeniden_acma_api.py) ve bu gövdeyi döner.
Rakamın yeri (T-132, ayar KAYNAK_GOSTERIMI) açıkken sonuç ve çalıştırma gövdelerinin her satırında "kaynakYeri", farkın izinin
hareketlerinde "hareket" (rakam_yeri/govde.py); kapalıyken ikisi de HİÇ yok.
Tekrar eden fark (T-133, ayar TEKRAR_EDEN_FARK) açıkken sonuç ve çalıştırma gövdelerinin FARK satırlarında "tekrarEdenFark" (kaç
karşılaştırma günüdür, yön, ilk ve bugünkü fark, cümle — tekrar_fark_govde.py); kapalıyken alan HİÇ yok.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Request, Response

from .. import denetim, ilerleme
from ..eksik_ekstre_ayari import gun_govdesine_ekle as taslak_alanini_ekle
from ..yonetici_ozeti_ayari import gun_govdesine_ekle as yonetici_alanini_ekle
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..oturum import istemci_adresi, rol_gerekli
from ..rakam_yeri.govde import sonuca_ekle as rakam_yerlerini_ekle  # T-132: ayar KAYNAK_GOSTERIMI açıkken "kaynakYeri" alanları
from ..sirketler import baska_sirketinse_dur, gunu_coz
from ..veritabani import baglanti
from .ay_sonu import ay_sonu_alanlari
from .ay_sonu_islem import ay_sonu_islem_alanlari
from .calistirma import calistir, sonraki_gunleri_yenile
from .gun import Gun
from .gun_durumu import DOSYA_DEGISTI, GunKapali, gecerli_oklar, gun_kapali_mi, gunu_boz, kapaliysa_dur
from .is_akisi import son_geri_gonderme
from .islem_api import gun_govdesine_ekle, sonuc_govdesine_ekle
from .kapanislar import gun_govdesi_alanlari
from .kapsam import KapsamHatasi
from .onaylar import onay_durumu
from .saklama import en_eski_ekstre_tarihi
from .sorgular import calisma_ozeti, genis_excel_yalniz_yonetici, gun_dosyalari, secimler, sonuc_satirlari
from .tekrar_fark_govde import sonuca_ekle as tekrar_farklarini_ekle  # T-133: ayar TEKRAR_EDEN_FARK açıkken "tekrarEdenFark"
from .teyit import teyit_alanlari

yonlendirici = APIRouter()
YAZAN = rol_gerekli("hazirlayan", "yonetici")


def _kapaliysa_409(bag: psycopg.Connection, gun: Gun) -> None:
    try:
        kapaliysa_dur(bag, gun)
    except GunKapali as hata:
        raise UygulamaHatasi(409, "gun_kapali", str(hata)) from None


def _gun_govdesi(bag: psycopg.Connection, gun: Gun) -> dict[str, object]:
    """GET /api/gunler/{tarih} gövdesi. Günü sıfırlama ve günü yeniden açma (T-106, yeniden_acma_api.py) da bunu döner: ekran cevabı
    doğrudan günün durumu yapar; gövdeler ayrı ayrı kurulup zamanla ayrışmaz. Adı sabit: sıfırlamanın bütünlük testi buradan yamalar."""
    ozet, oklar, kapali = calisma_ozeti(bag, gun), gecerli_oklar(bag, gun), gun_kapali_mi(bag, gun)
    return yonetici_alanini_ekle(taslak_alanini_ekle(gun_govdesine_ekle({  # T-134 "eksikEkstreTaslagi", T-194 "yoneticiOzeti": ayar açıkken
        **gun.disari(), "calisma": ozet, "oklar": oklar, **teyit_alanlari(bag, gun, oklar), "kapali": kapali,
        "onay": onay_durumu(bag, int(ozet["id"])) if ozet else None,  # type: ignore[arg-type]
        "secimler": secimler(bag, gun), "geriGonderme": son_geri_gonderme(bag, gun),
        "dosyalar": [{k: d[k] for k in ("id", "ad", "bicim", "tur", "boyut", "eklendi")} for d in gun_dosyalari(bag, gun)],
        **ay_sonu_alanlari(bag, gun),  # T-87 ay sonu; T-42a işlem mutabakatı bayrağı
        **ay_sonu_islem_alanlari(bag, gun),  # T-107 ay sonunda işlem denkliği (yalnız işlem mutabakatı açıkken)
        "genisExcelYalnizYonetici": genis_excel_yalniz_yonetici(bag),  # T-116: ekran yönetici olmayana "Mutabakat raporu" kartını gizler
        **gun_govdesi_alanlari(bag, gun, kapali)})))  # T-106: ayar açıkken / gün yeniden açıldıysa; yoksa alan yok


def _dosyayi_cikar(bag: psycopg.Connection, gun: Gun, dosya_id: int, kullanici: Kullanici, adres: str) -> bool:
    """Dosyanın bu günle bağını ve seçimini kaldırır, denetim kaydına yazar; dosya bu güne bağlı değilse False (hiçbir şey yazılmaz).
    Tek dosya çıkarma ve günü sıfırlama AYNI yoldan geçer. Kilit ve kapalı gün kapısı (_kapaliysa_409) çağıranın işidir, bundan
    ÖNCE. Dosyanın kendisi ve okunmuş ekstreleri silinmez: arşivde durur, süreklilik geçmişine girmez (GPT S5).
    Ayrıntıdaki tarih + şirket, kaydı günün kanıt paketine taşır (dosya artık günün dosyası değil)."""
    if bag.execute("DELETE FROM gun_dosyasi WHERE sirket_id = %s AND tarih = %s AND dosya_id = %s RETURNING 1",
                   (gun.sirket_id, gun.tarih, dosya_id)).fetchone() is None:
        return False
    bag.execute("DELETE FROM gun_secimi WHERE sirket_id = %s AND tarih = %s AND dosya_id = %s",
                (gun.sirket_id, gun.tarih, dosya_id))  # çıkan dosyanın seçimi de kalkar
    denetim.yaz(bag, "gunden_dosya_cikarildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                nesne=f"dosya:{dosya_id}", ayrinti=gun.denetim(), adres=adres)
    return True


@yonlendirici.get("/api/gunler/{tarih}")
def gun(gun: Gun = Depends(gunu_coz), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    return _gun_govdesi(bag, gun)


@yonlendirici.post("/api/gunler/{tarih}/dosyalar/{dosya_id}")
def gune_ekle(dosya_id: int, istek: Request, cevap: Response, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
              bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    dosya = bag.execute("SELECT ad, icerik FROM dosya WHERE id = %s", (dosya_id,)).fetchone()
    if dosya is None:
        raise UygulamaHatasi(404, "dosya_yok", "Dosya bulunamadı")
    baska_sirketinse_dur(bag, gun, dosya[0], bytes(dosya[1]))
    _kapaliysa_409(bag, gun)
    eklendi = bag.execute("INSERT INTO gun_dosyasi (sirket_id, tarih, dosya_id, ekleyen_id) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING 1",
                          (gun.sirket_id, gun.tarih, dosya_id, kullanici.id)).fetchone() is not None
    if eklendi:
        denetim.yaz(bag, "gune_dosya_eklendi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                    nesne=f"dosya:{dosya_id}", ayrinti=gun.denetim(), adres=istemci_adresi(istek))
        gunu_boz(bag, gun, DOSYA_DEGISTI, kullanici, istemci_adresi(istek))
        sonraki_gunleri_yenile(bag, gun, "önceki günün dosyaları değişti", kullanici, istemci_adresi(istek),
                               esik=en_eski_ekstre_tarihi(bag, dosya_id=dosya_id))
        cevap.status_code = 201
    bag.commit()
    return {**gun.disari(), "dosyaId": dosya_id, "eklendi": eklendi}


@yonlendirici.delete("/api/gunler/{tarih}/dosyalar/{dosya_id}", status_code=204)
def gunden_cikar(dosya_id: int, istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                 bag: psycopg.Connection = Depends(baglanti)) -> None:
    _kapaliysa_409(bag, gun)
    adres = istemci_adresi(istek)
    if not _dosyayi_cikar(bag, gun, dosya_id, kullanici, adres):
        raise UygulamaHatasi(404, "dosya_yok", "Bu gün için böyle bir dosya yok")
    gunu_boz(bag, gun, DOSYA_DEGISTI, kullanici, adres)
    sonraki_gunleri_yenile(bag, gun, "önceki günün dosyaları değişti", kullanici, adres,
                           esik=en_eski_ekstre_tarihi(bag, dosya_id=dosya_id))  # çıkan dosyanın ekstreleri saklı kalır: tarihi bilinir
    bag.commit()


@yonlendirici.post("/api/gunler/{tarih}/sifirla")
def gunu_sifirla(istek: Request, gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                 bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Günü baştan alır (modül açıklaması: "Günü sıfırlama"). Yetki ve hata kodları tek dosya çıkarmayla aynı; yeni kod yok.
    Hepsi tek işlemde, cevabın kurulması dahil: bir adım hata verirse hiçbir dosya çıkmaz, hiçbir kayıt kalmaz."""
    _kapaliysa_409(bag, gun)  # kilit ve kapanış denetimi her yazmadan ÖNCE (T-28): son onayla yarışan sıfırlama kapanmış günü bozamaz
    adres = istemci_adresi(istek)
    # Bağımlı günlerin eşiği silmeden ÖNCE: gun= yolu ekstreleri günün dosya bağlarından bulur; bağlar gidince None döner ve
    # sıfırlanan günün eski tarihli belgesine dayanan önceki gün (GPT Y2) eski sonucuyla kalırdı
    esik = en_eski_ekstre_tarihi(bag, gun=gun)
    dosyalar = [d for (d,) in bag.execute("SELECT dosya_id FROM gun_dosyasi WHERE sirket_id = %s AND tarih = %s ORDER BY eklendi, dosya_id",
                                          (gun.sirket_id, gun.tarih)).fetchall()]
    silinen = sum(1 for dosya_id in dosyalar if _dosyayi_cikar(bag, gun, dosya_id, kullanici, adres))
    dusen_oklar, gecersiz_calisma = gunu_boz(bag, gun, "gün sıfırlandı", kullanici, adres)
    if silinen or dusen_oklar or gecersiz_calisma is not None:  # boş günde değişen bir şey yok: kayıt da yok
        denetim.yaz(bag, "gun_sifirlandi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                    ayrinti={**gun.denetim(), "silinen_dosya": silinen, "dusen_ok": len(dusen_oklar),
                             "calisma_vardi": gecersiz_calisma is not None}, adres=adres)
    if silinen:  # dosya çıkmadıysa başka günlerin dayanağı değişmedi: onları yeniden hesaplamak yalnız onaylarını düşürürdü
        sonraki_gunleri_yenile(bag, gun, "bağlı olduğu gün sıfırlandı", kullanici, adres, esik=esik)
    # Cevap commit'ten ÖNCE, gün kilitliyken kurulur. commit kilidi bırakır: araya giren bir yazma (dosya, OK, çalıştırma)
    # cevabı sıfırlanmış günden başka bir güne çevirirdi. commit'ten sonraki okuma hata verseydi de 500 dönüp kaydedilmiş
    # sıfırlamayı gizlerdi (kullanıcı "olmadı" sanır, gün boşalmıştır); şimdi o hata da işlemi geri alır.
    govde = _gun_govdesi(bag, gun)
    bag.commit()
    return govde


@yonlendirici.post("/api/gunler/{tarih}/calistir", status_code=201)
def gunu_calistir(istek: Request, dil: str = "tr", gun: Gun = Depends(gunu_coz), kullanici: Kullanici = Depends(YAZAN),
                  bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    try:
        calisma, _ = calistir(bag, gun, kullanici, istemci_adresi(istek))
    except KapsamHatasi as hata:
        raise UygulamaHatasi(409, hata.kod, str(hata)) from None
    sonraki_gunleri_yenile(bag, gun, "önceki gün yeniden çalıştırıldı", kullanici, istemci_adresi(istek),
                           esik=en_eski_ekstre_tarihi(bag, gun=gun))
    bag.commit()
    govde = sonuc_govdesine_ekle(bag, gun, calisma, dil, {"calisma": calisma_ozeti(bag, gun), "sonuclar": sonuc_satirlari(bag, calisma, dil)})
    return tekrar_farklarini_ekle(bag, gun, calisma, rakam_yerlerini_ekle(bag, calisma, govde, istek), istek, dil)


@yonlendirici.get("/api/gunler/{tarih}/ilerleme")
def gunun_ilerlemesi(gun: Gun = Depends(gunu_coz)) -> dict[str, object]:
    """Ekranın yoklaması (T-59): süren ya da az önce biten işin adımı; kayıt yoksa is=null. Yalnız gösterim, karar buna dayanmaz."""
    return ilerleme.oku(gun) or {"is": None}


@yonlendirici.get("/api/gunler/{tarih}/sonuc")
def gunun_sonucu(istek: Request, dil: str = "tr", gun: Gun = Depends(gunu_coz), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    ozet = calisma_ozeti(bag, gun)
    if ozet is None:
        raise UygulamaHatasi(404, "calisma_yok", "Bu gün için henüz mutabakat çalıştırılmadı")
    calisma = int(ozet["id"])  # type: ignore[arg-type]
    govde = sonuc_govdesine_ekle(bag, gun, calisma, dil, {"calisma": ozet, "sonuclar": sonuc_satirlari(bag, calisma, dil)})
    govde = rakam_yerlerini_ekle(bag, calisma, govde, istek)  # T-132: ayar kapalıyken gövde aynen
    return tekrar_farklarini_ekle(bag, gun, calisma, govde, istek, dil)  # T-133: ayar kapalıyken gövde aynen
