"""
Sabah tek tuş akışı (T-135) — "Mutabakata başla": gün klasörü → e-postaları çek → göndereni süz → kaydet → güne yükle → karşılaştır.
Adımlar canlı (ilerleme.py, iş "sabah": posta_cekiliyor → posta_kaydediliyor → posta_yukleniyor; karşılaştırma kendi işini açar).

- Kapanmış gün başlatılamaz (409 gun_kapali; mevcut kural, gun_durumu.kapaliysa_dur). Kilit hemen bırakılır: posta beklenirken günün
  öteki işleri durmasın; her yükleme günü yeniden kilitleyip kapanışa yeniden bakar (dosyalar.py) — arada kapanan güne bir şey girmez,
  iş orada durur (409 gun_kapali; o ana kadar yüklenenler kalır, denetim kaydında).
- Posta kaynağı yalnız okunur (kaynak.py); bağlantı kaydetme bitince kapanır, yükleme veritabanı işidir.
- Yükleme MEVCUT yoldandır (dosyalar.dosya_al): e-posta elle yüklenen gibi parçalarına ayrılır (eposta_alma.py); dosyanın kaynağı
  'posta' (Outlook) ya da 'klasor'. Her e-posta kendi işleminde kaydedilir: biri reddedilirse (ör. çok büyük) ötekiler girer, ret
  koduyla sayılır ve günlüğe yazılır.
- Karşılaştırma teyidi beklemez (T-120). Bu turda günün dosyaları değişmediyse (geçerli sonuç duruyorsa) YENİDEN ÇALIŞTIRILMAZ
  ("degismedi"): ikinci basış verilmiş onayları düşürmesin. T-Base raporu yoksa (sabah çoğunlukla henüz yüklenmemiştir) karşılaştırma
  "yapilamadi" olur, kodu ekranda cümle — e-postalar yine yüklenmiştir.
- T-206 (Mehmet 19.11.2026, "tek tuş"): talimat klasörü tanımlıysa (TALIMAT_KLASORU) yüklemeden sonra, karşılaştırmadan önce hazine
  talimatları da klasörden alınır (talimat_adimi.py); alınamazsa sabah durmaz, nedeni cevabın `talimatlar` alanında. Ayar boşken alan yok.
- Sonuç: sayılar, maskeli gönderen alan adları, hata kodları, karşılaştırmanın durumu; aynı özet denetim kaydına (sabah_baslatildi).
  E-posta adresi, konu ve içerik sabahın ne günlük satırına ne denetim kaydına ne cevabına girer (sabah/__init__.py, gizlilik).
  sabah_baslatildi yalnız BAŞARILI çalışmanın sonunda yazılır: ekran o günün düğmesine bundan "E-postaları yeniden kontrol et" der
  (durum_api.py) — kaydın adı ve nesnesi (günün etiketi) o okumanın dayanağıdır.
- Gün klasörünün kökü ekranda seçilen yerdir, seçilmediyse ortam ayarı GUN_KLASORU_KOKU (T-135 eki, kok.py).
- Hangi e-posta bu günün (T-168, Tuğçe'nin yöntemi): arama aralığı önceki mutabakat gününün 00:00'ından şimdiye kadar (pencere.py);
  karar e-postanın İÇİNDEKİ ekstrenin sahibi olan günden (gun_karari.py) — başka günün e-postası alınmaz (baskaGununEkstresi); içinden
  tarih okunamayan e-posta geliş saatiyle eski pencerede ise alınır. Okuma önbelleğine yazılanlar bu turda saklanır (commit).
- "Şimdi" Türkiye saatidir (klasör kaynağı e-postanın zamanını Türkiye saatine çevirir; Outlook bilgisayarın saatini verir — Tuğçe'nin
  bilgisayarı Türkiye saatinde). 🔴 T-168 incelemesi: sunucunun saatiyle (datetime.now) Türkiye dışı saat diliminde aralığın son saatleri
  kayıyordu.
"""

from __future__ import annotations

import hashlib
import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import psycopg

from .. import denetim, ilerleme
from ..ayarlar import Ayarlar
from ..dosya_turu import bicim_bul
from ..dosyalar import dosya_al
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..rapor.veri import gomulecek_dosyalar  # T-188: Excel'deki simgelerle aynı liste ve ad
from ..mutabakat.calistirma import calistir, sonraki_gunleri_yenile
from ..mutabakat.gun import Gun
from ..mutabakat.gun_durumu import GunKapali, gecerli_calisma, kapaliysa_dur
from ..mutabakat.kapsam import KapsamHatasi
from ..mutabakat.saklama import en_eski_ekstre_tarihi
from ..mutabakat.sorgular import calisma_ozeti
from ..okuyucular import eposta
from ..rapor.stil import TURKIYE_SAATI
from . import adli_kopya, gun_karari, gun_klasoru, secim, talimat_adimi
from .kaynak import POSTA_KAYDEDILEMEDI, Pencere, PostaBaglantisi, PostaHatasi, PostaKaynagi, PostaOgesi
from .kok import etkin_kok
from .pencere import arama_penceresi, ayardan

gunluk = logging.getLogger("parity.sabah")
DOSYA_KAYNAGI = {"outlook": "posta", "klasor": "klasor"}  # dosya.kaynak (göç 0004: yukleme · posta · klasor · tbase)


@dataclass
class Sayac:
    bulunan: int = 0  # pencerede, listedeki göndericiden (tekrarsız)
    kaydedilen: int = 0  # bu turda gün klasörüne yeni yazılan
    yuklenen: int = 0  # bu turda yüklenen ve belgesi güne giren
    zaten_yuklu: int = 0  # belgeleri zaten bu günde
    baska_gunde: int = 0  # belgeleri bu şirketin başka bir gününde (önce başlatılan gün aldı)
    baska_gunun: int = 0  # T-168: içindeki ekstrenin sahibi başka gün (ya da tarihsiz ve geliş saati günün penceresinde değil): alınmadı
    belgesiz: int = 0  # güne girecek belgesi yok
    okunamayan: int = 0  # kaynakta ya da yüklemede okunamadı
    atlanan_gonderen: int = 0  # pencerede ama gönderen listede yok
    hatalar: Counter[str] = field(default_factory=Counter)  # tek e-postanın hatası: kod → sayı
    alinan: Counter[str] = field(default_factory=Counter)  # maskeli alan adı → sayı (listedeki göndericiler)
    atlanan: Counter[str] = field(default_factory=Counter)  # maskeli alan adı → sayı (listede olmayanlar)

    def disari(self) -> dict[str, int]:
        return {"bulunan": self.bulunan, "kaydedilen": self.kaydedilen, "yuklenen": self.yuklenen, "zatenYuklu": self.zaten_yuklu,
                "baskaGunde": self.baska_gunde, "baskaGununEkstresi": self.baska_gunun, "belgesiz": self.belgesiz, "okunamayan": self.okunamayan,
                "atlananGonderen": self.atlanan_gonderen, "hatali": sum(self.hatalar.values())}


def _alanlar(sayilar: Counter[str]) -> list[dict[str, object]]:
    return [{"alan": a, "sayi": n} for a, n in sorted(sayilar.items(), key=lambda s: (-s[1], s[0]))]


def sabahi_baslat(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, ayarlar: Ayarlar, kaynak: PostaKaynagi,
                  tatiller: Iterable[date] = (), simdi: datetime | None = None) -> dict[str, object]:
    """Günün sabah akışı; cevap gövdesi (bkz. dosya başı). Kaynağın hatası PostaHatasi olarak, günün reddi UygulamaHatasi olarak çıkar.
    `simdi`: arama aralığının sonu (Türkiye saati, dilimsiz; verilmezse şimdi — denemeler sabitler)."""
    ilerleme.basla(gun, "sabah")
    try:
        return _baslat(bag, gun, kullanici, adres, ayarlar, kaynak, tuple(tatiller),
                       simdi or datetime.now(TURKIYE_SAATI).replace(tzinfo=None, microsecond=0))
    finally:
        ilerleme.bitir(gun)


def _baslat(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, ayarlar: Ayarlar, kaynak: PostaKaynagi,
            tatiller: tuple[date, ...], simdi: datetime) -> dict[str, object]:
    try:
        kapaliysa_dur(bag, gun)
    except GunKapali as hata:
        raise UygulamaHatasi(409, "gun_kapali", str(hata)) from None
    bag.rollback()  # gün kilidi bırakılır (bkz. dosya başı)
    pencere = arama_penceresi(gun.tarih, simdi, tatiller)  # T-168: e-postalar burada aranır; günü içindeki ekstrenin sahibinden
    klasik = ayardan(gun.tarih, ayarlar, tatiller)  # içinden tarih okunamayan e-posta için geliş saati penceresi (eski kural)
    klasor = gun_klasoru.ac(etkin_kok(bag, ayarlar).yol, gun.tarih)  # ekranda seçilen yer, seçilmediyse ortam ayarı (kok.py)
    sayac = Sayac()
    liste = secim.gondericiler(bag, gun)  # boşsa hiçbir e-posta alınmaz: ekran "listede gönderici yok" der (gondericiSayisi 0)
    ilerleme.adim(gun, "posta_cekiliyor")
    with kaynak.baglan() as baglanti:
        yuklenecek = _cek_ve_kaydet(bag, gun, baglanti, pencere, klasik, klasor.ekstreler, liste, sayac, tatiller)
    bag.commit()  # günün verisi değişmedi; okuma önbelleğine yazılanlar kalsın (T-58: yüklemede ve günün okumasında yeniden okunmaz)
    for sira, yol in enumerate(yuklenecek, start=1):
        ilerleme.adim(gun, "posta_yukleniyor", sira=sira, toplam=len(yuklenecek))
        _yukle(bag, gun, kullanici, adres, ayarlar, DOSYA_KAYNAGI[kaynak.tur], yol, sayac)
    # T-206: talimat klasörü tanımlıysa talimatlar da alınır (karşılaştırmadan önce: eklenenler aynı basışta eşleşir); tanımsızsa None
    talimat = talimat_adimi.calistir(bag, gun, kullanici, adres, ayarlar)
    talimat_alani = {} if talimat is None else {"talimatlar": talimat}
    karsilastirma = _karsilastir(bag, gun, kullanici, adres)
    # T-188 klasör yarısı (ayar EKSTRE_ADI_KLASORDE, kapalı başlar): Excel'deki simgelerle AYNI belgeler, aynı görünen adla
    # EKSTRELER/ADLI altına; asıl e-postalar değişmez (adli_kopya.py). Kapalıyken gövdede alan yok.
    kopyalar = ({"adliKopyalar": adli_kopya.yaz(klasor.ekstreler, gomulecek_dosyalar(bag, int(karsilastirma["calisma"]["id"]))).disari()}  # type: ignore[index]
               if ayarlar.ekstre_adi_klasorde and isinstance(karsilastirma["calisma"], dict) else {})
    govde: dict[str, object] = {
        **gun.disari(), "kaynak": kaynak.tur, "gunKlasoru": str(klasor.kok), "gondericiSayisi": len(liste),
        "pencere": {"baslangic": pencere.baslangic.isoformat(timespec="minutes"), "bitis": pencere.bitis.isoformat(timespec="minutes")},
        "epostalar": sayac.disari(), "gondericiler": _alanlar(sayac.alinan), "atlananGondericiler": _alanlar(sayac.atlanan),
        "hatalar": [{"kod": k, "sayi": n} for k, n in sorted(sayac.hatalar.items())], "karsilastirma": karsilastirma, **kopyalar,
        **talimat_alani,
    }
    calisma = karsilastirma["calisma"]
    denetim.yaz(bag, "sabah_baslatildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket, adres=adres,
                ayrinti={**gun.denetim(), "kaynak": kaynak.tur, "pencere": govde["pencere"], "gun_klasoru": klasor.kok.name,
                         "gonderici_sayisi": len(liste),
                         "sayilar": sayac.disari(), "gondericiler": govde["gondericiler"], "atlanan_gondericiler": govde["atlananGondericiler"],
                         "hatalar": dict(sayac.hatalar), **{"adli_kopyalar": v for v in kopyalar.values()},
                         **({} if talimat is None else {"talimatlar": talimat_adimi.denetim_ozeti(talimat)}),
                         "karsilastirma": {"durum": karsilastirma["durum"], "kod": karsilastirma["kod"],
                                                                            "calisma": calisma["id"] if isinstance(calisma, dict) else None}})
    bag.commit()
    gunluk.info("sabah: %s %s — %s, karşılaştırma %s", gun.etiket, kaynak.tur, sayac.disari(), karsilastirma["durum"])
    return govde


def _alinacaklar(toplanan: list[PostaOgesi], liste: tuple[str, ...], sayac: Sayac) -> list[PostaOgesi]:
    """Listedeki göndericiden gelenler, alınma sırasıyla ve tekrarsız; ötekiler maskeli alan adıyla sayılır."""
    secilen: list[PostaOgesi] = []
    gorulen: set[str] = set()
    for oge in sorted(toplanan, key=lambda o: (o.alindi, o.anahtar)):
        if oge.anahtar in gorulen:  # aynı e-posta kaynakta iki kez listelendi
            continue
        gorulen.add(oge.anahtar)
        alan = secim.maskeli_alan(oge.gonderen)
        if secim.eslesir(oge.gonderen, liste):
            sayac.bulunan += 1
            sayac.alinan[alan] += 1
            secilen.append(oge)
        else:
            sayac.atlanan_gonderen += 1
            sayac.atlanan[alan] += 1
    return secilen


def _dosyadaki_kimlik(yol: Path) -> tuple[str, str]:
    """Kaydedilmiş e-postanın kendi ileti kimliği ve dosyanın içerik özeti (SHA-256; kimlik yoksa "daha önce yüklendi mi" ona bakar —
    secim.py). Dosya okunamazsa ikisi de boş; e-posta çözülemezse kimlik boş (yükleme o zaman eposta_okunamadi der, sayılır)."""
    try:
        icerik = yol.read_bytes()
    except OSError as hata:  # karar "yeni"; yükleme de okuyamaz ve sayar (_yukle)
        gunluk.warning("sabah: kaydedilen e-posta okunamadı (%s)", type(hata).__name__)
        return "", ""
    ozet = hashlib.sha256(icerik).hexdigest()
    try:
        return eposta.oku(icerik, bicim_bul(icerik)).mesaj_kimligi, ozet
    except Exception as hata:  # noqa: BLE001 — okunamayan e-posta: içerik özetiyle bakılır, yükleme yolu açık uyarı verir
        gunluk.warning("sabah: kaydedilen e-postanın kimliği okunamadı (%s)", type(hata).__name__)
        return "", ozet


def _cek_ve_kaydet(bag: psycopg.Connection, gun: Gun, baglanti: PostaBaglantisi, pencere: Pencere, klasik: Pencere, ekstreler: Path,
                   liste: tuple[str, ...], sayac: Sayac, tatiller: tuple[date, ...]) -> list[Path]:
    """Arama aralığının e-postaları süzülür, alınacaklar gün klasörüne kaydedilir; yüklenecek dosyaların yolları (alınma sırasıyla).
    Daha önce yüklendi mi kaynağın verdiği ileti kimliğiyle; kaynak vermediyse kaydedilen dosyanın kendi kimliğiyle, o da yoksa dosyanın
    içerik özetiyle (secim.py). Bu güne yüklenmemiş e-postanın günü içindeki ekstreden (T-168, _bu_gunun_mu): başka günün e-postası bu
    günün klasörüne bu turda yazıldıysa geri alınır ve sayılır."""
    toplanan = baglanti.epostalar(pencere)
    sayac.okunamayan += toplanan.okunamayan
    secilen = _alinacaklar(toplanan.ogeler, liste, sayac)
    yuklenecek: list[Path] = []
    for sira, oge in enumerate(secilen, start=1):
        ilerleme.adim(gun, "posta_kaydediliyor", sira=sira, toplam=len(secilen))
        durum = secim.onceki_durum(bag, gun, oge.kimlik) if oge.kimlik else None
        if durum == secim.BASKA_GUNDE:
            sayac.baska_gunde += 1
            continue
        try:
            yol, yeni = gun_klasoru.kaydet(baglanti, oge, ekstreler)
        except PostaHatasi as hata:
            sayac.hatalar[hata.kod] += 1
            gunluk.warning("sabah: %s %s — %s (%s)", gun.etiket, hata.kod, hata.mesaj, secim.maskeli_alan(oge.gonderen))
            continue
        if durum is None:
            durum = secim.onceki_durum(bag, gun, *_dosyadaki_kimlik(yol))
            if durum == secim.BASKA_GUNDE:  # başka günün e-postası: bu günün klasörüne bu turda yazıldıysa geri alınır
                if yeni:
                    gun_klasoru.sil(yol)
                sayac.baska_gunde += 1
                continue
        if durum != secim.BU_GUNDE and not _bu_gunun_mu(bag, gun, yol, oge, klasik, tatiller):
            if yeni:
                gun_klasoru.sil(yol)
            sayac.baska_gunun += 1
            continue
        sayac.kaydedilen += int(yeni)
        sayac.zaten_yuklu += int(durum == secim.BU_GUNDE)
        sayac.belgesiz += int(durum == secim.BELGESIZ)
        if durum in secim.YUKLENECEK:
            yuklenecek.append(yol)
    return yuklenecek


def _bu_gunun_mu(bag: psycopg.Connection, gun: Gun, yol: Path, oge: PostaOgesi, klasik: Pencere, tatiller: tuple[date, ...]) -> bool:
    """T-168: e-posta bu günün mü — içindeki ekstrenin sahibi olan günden; içinden tarih okunamazsa geliş saati eski pencerede mi (gun_karari.py)."""
    try:
        icerik = yol.read_bytes()
    except OSError:  # yükleme de okuyamaz ve sayar (_yukle): karar geliş saatinden
        return klasik.icinde_mi(oge.alindi)
    sonuc = gun_karari.karar(bag, icerik, gun.tarih, tatiller)
    return sonuc == gun_karari.BU_GUN or (sonuc == gun_karari.BILINMIYOR and klasik.icinde_mi(oge.alindi))


def _yukle(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, ayarlar: Ayarlar, dosya_kaynagi: str, yol: Path,
           sayac: Sayac) -> None:
    """Kaydedilmiş e-postayı mevcut yükleme yolundan güne alır (kendi işleminde); sonucu sayar."""
    try:
        icerik = yol.read_bytes()
    except OSError as hata:
        sayac.hatalar[POSTA_KAYDEDILEMEDI] += 1
        gunluk.warning("sabah: %s kaydedilen e-posta okunamadı (%s)", gun.etiket, type(hata).__name__)
        return
    try:
        govde, _ = dosya_al(bag, icerik, yol.name, gun, kullanici, adres, ayarlar.dosya_en_cok_mb, kaynak=dosya_kaynagi)
    except UygulamaHatasi as hata:
        bag.rollback()
        if hata.kod == "gun_kapali":  # gün arada kapandı: sonrakiler de reddedilirdi, iş durur (yüklenenler kalır)
            raise
        sayac.hatalar[hata.kod] += 1
        gunluk.warning("sabah: %s bir e-posta yüklenemedi (%s)", gun.etiket, hata.kod)
        return
    eposta = govde.get("eposta") or {}
    if "eposta_okunamadi" in eposta.get("uyarilar", []):  # type: ignore[union-attr]
        sayac.okunamayan += 1
    elif any(p.get("guneEklendi") for p in eposta.get("parcalar", [])):  # type: ignore[union-attr]
        sayac.yuklenen += 1
    else:
        sayac.belgesiz += 1


def _karsilastir(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str) -> dict[str, object]:
    """Günün dosyaları değiştiyse (geçerli sonuç düştüyse) ya da hiç karşılaştırılmadıysa çalıştırır (bkz. dosya başı)."""
    if gecerli_calisma(bag, gun) is not None:
        return {"durum": "degismedi", "calisma": calisma_ozeti(bag, gun), "kod": None}
    try:
        calistir(bag, gun, kullanici, adres, neden="sabah tek tuşla yeniden çalıştırıldı")
    except KapsamHatasi as hata:
        bag.rollback()
        return {"durum": "yapilamadi", "calisma": None, "kod": hata.kod}
    sonraki_gunleri_yenile(bag, gun, "önceki gün yeniden çalıştırıldı", kullanici, adres, esik=en_eski_ekstre_tarihi(bag, gun=gun))
    bag.commit()
    return {"durum": "yapildi", "calisma": calisma_ozeti(bag, gun), "kod": None}
