"""
Dosya alma (T-10) — POST /api/dosyalar: günün T-Base raporu ve ekstreleri tek tek yüklenir; GET /api/dosyalar: kişinin görebildiği
şirketlerin son yüklenenleri.

- Gövde ham bayttır (Content-Type: application/octet-stream); dosyanın adı `X-Dosya-Adi` başlığında, yüzde kodlu
  (Türkçe harfler bozulmasın). Bir istek = bir dosya; arayüz birden çok dosyayı sırayla gönderir.
- İçeriğin SHA-256 özeti hesaplanır. Aynı içerik daha önce geldiyse yeni kayıt açılmaz: var olan kayıt `tekrar: true`
  ile döner (arayüz "bu dosya zaten yüklenmiş" der). Eşzamanlı iki yükleme de tek kayıt bırakır (özet tekil).
- Biçim ve belge türü içerikten bulunur (dosya_turu.py); adla uyuşmazlık uyarı olarak döner, dosya yine saklanır (kanıt).
- Boş ve sınırı aşan dosya reddedilir; ad yoldan ve denetim karakterlerinden arındırılır.
- Yalnız hazırlayan ve yönetici yükler. Her yükleme (tekrarı da) denetim kaydına yazılır.
- İsteğe bağlı `X-Gun: 2026-09-25` başlığı dosyayı o günün mutabakatına da ekler (tekrar gelen dosya da eklenir). Gün =
  şirket + tarih (T-36): şirket `X-Sirket` başlığıyla söylenir (tek şirketli kullanıcıda gerekmez). Belge başka şirketin
  hesaplarına aitse güne eklenmez (409 dosya_baska_sirketin); dosya yine saklanır (kanıt).
- Outlook e-postası (.msg) yüklenince e-postanın kendisi kaynak olarak saklanır, güne bağlanmaz; ekleri ve okunabilir
  gövdesi ayrı belgeler olarak güne bağlanır (eposta_alma.py, T-31). Cevaptaki `eposta` alanı parçaları listeler.
- Tuğçe'nin kendi çalışma kitabı (tür `calisma_dosyasi`, içerikten tanınır) GİRDİ DEĞİLDİR: saklanmaz, güne girmez, denetim
  kaydına da yazılmaz (hiçbir şey değişmedi); cevap 422 `calisma_dosyasi`. Ekran bunu hata değil nötr not olarak gösterir
  ("çalışma dosyanız — girdi değil, atlandı"). Neden (T-98): Tuğçe günün klasörünü olduğu gibi bırakır; kitabı saklamak onu
  günün dosyalarına sokar, ilk sayfası "Daily Transactions" olan kitap ise ikinci T-Base raporu sanılıyordu.
- T-Base Investment dökümü (tür `investment`) olağan dosya gibi saklanır ve güne girer; işlem mutabakatı açıkken okunur ve
  karşılaştırılır (T-42a, ayar ISLEM_MUTABAKATI; hazirlik.py) — o zaman IBAN'ları da belgenin şirketini belirler (sirketler.py).
- Sabah tek tuş (T-135) posta kutusundan çektiği e-postaları `dosya_al` ile bu yoldan alır (kaynak 'posta' ya da 'klasor').
- Liste (GET) şirket boyutuna öteki liste adresleri gibi uyar (T-36 ilkesi; T-186 K1, 01.11.2026; sirketler.gorunen_sirketler):
  `?sirket=KOD` ya da `X-Sirket` söylendiyse yalnız o şirket (yetki denetimiyle), söylenmediyse kişinin görebildiği bütün şirketler
  (yönetici: etkin hepsi); şirketi olmayan kişiye açık hata (403 sirket_atanmamis; şirket tanımlanmamışsa yöneticiye 409
  sirket_tanimsiz). Dosya, o şirketlerden birinin gününe bağlıysa görünür (bir dosya birden çok güne / şirkete bağlı olabilir, biri
  yeter). E-postanın kendisi güne bağlanmaz, parçaları bağlanır (ust_dosya_id): parçalarından biri görünen bir güne bağlıysa e-posta da
  görünür — 🔴 ilk düzeltme e-postayı rol kullanıcısından gizliyordu (inceleme 01.11). Hiçbir güne (parçasıyla da) bağlı olmayan dosya
  (günsüz yükleme, parçası güne girmemiş e-posta) yalnız yöneticiye ve yalnız şirket söylenmemişken. 🔴 Bütün şirketlerin dosya adı /
  özeti / boyutu her role gidiyordu (inceleme 31.10). Cevap biçimi değişmedi; ekran bu adresi kullanmıyor.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from urllib.parse import unquote

import psycopg
from fastapi import APIRouter, Body, Depends, Request, Response

from . import denetim, sirketler, takvim
from .eposta_alma import epostayi_isle
from .mutabakat.calistirma import sonraki_gunleri_yenile
from .mutabakat.gun import Gun
from .mutabakat.saklama import en_eski_ekstre_tarihi
from .mutabakat.gun_durumu import DOSYA_DEGISTI, GunKapali, gunu_boz, kapaliysa_dur
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .okuma_onbellegi import onbellek as okuma_onbellegi
from .oturum import gecerli_kullanici, istemci_adresi, rol_gerekli
from .veritabani import baglanti

yonlendirici = APIRouter()

EN_COK_AD = 255
_DENETIM_KARAKTERI = re.compile(r"[\x00-\x1f\x7f]")
_ALANLAR = "id, ad, ozet, boyut, bicim, tur, kaynak, yuklendi"


def _ad(istek: Request) -> str:
    """Başlıktaki adı çözer ve yoldan arındırır ("../../x/rapor.xlsx" → "rapor.xlsx")."""
    try:
        ad = unquote(istek.headers.get("x-dosya-adi", ""), errors="strict").replace("\\", "/").rsplit("/", 1)[-1].strip()
    except UnicodeDecodeError:
        ad = ""
    if not ad or ad in (".", "..") or _DENETIM_KARAKTERI.search(ad) or len(ad) > EN_COK_AD:
        raise UygulamaHatasi(422, "dosya_adi_gecersiz", "Dosya adı eksik ya da geçersiz")
    return ad


def _gun(istek: Request, kullanici: Kullanici, bag: psycopg.Connection) -> Gun | None:
    """X-Gun başlığı varsa günün anahtarı (şirket X-Sirket'ten ya da kullanıcının tek şirketi); yoksa None."""
    ham = istek.headers.get("x-gun", "").strip()
    if not ham:
        return None
    try:
        tarih = date.fromisoformat(ham)
    except ValueError:
        raise UygulamaHatasi(422, "gun_gecersiz", "Gün YYYY-AA-GG biçiminde olmalı") from None
    return sirketler.gun_kur(sirketler.sec(bag, kullanici, sirketler.istenen_kod(istek)), tarih, takvim.tatiller(bag))  # T-38: iş günü kapısı


def _gune_ekle(bag: psycopg.Connection, gun: Gun | None, dosya_id: int, kullanici: Kullanici, adres: str) -> None:
    if gun is None:
        return
    try:
        kapaliysa_dur(bag, gun)
    except GunKapali as hata:
        raise UygulamaHatasi(409, "gun_kapali", str(hata)) from None
    if bag.execute("INSERT INTO gun_dosyasi (sirket_id, tarih, dosya_id, ekleyen_id) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING 1",
                   (gun.sirket_id, gun.tarih, dosya_id, kullanici.id)).fetchone():
        denetim.yaz(bag, "gune_dosya_eklendi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                    nesne=f"dosya:{dosya_id}", ayrinti=gun.denetim(), adres=adres)
        gunu_boz(bag, gun, DOSYA_DEGISTI, kullanici, adres)  # teyit düşer; ekran "dosyalar değişti" der (teyit.teyit_dustu_mu)
        sonraki_gunleri_yenile(bag, gun, "önceki günün dosyaları değişti", kullanici, adres,
                               esik=en_eski_ekstre_tarihi(bag, dosya_id=dosya_id))


def _disari(satir: tuple, tekrar: bool, uyarilar: tuple[str, ...] = (), eposta: dict[str, object] | None = None) -> dict[str, object]:
    kimlik, ad, ozet, boyut, bicim, tur, kaynak, yuklendi = satir
    cevap: dict[str, object] = {"id": kimlik, "ad": ad, "ozet": ozet, "boyut": boyut, "bicim": bicim, "tur": tur, "kaynak": kaynak,
                                "yuklendi": yuklendi.isoformat(), "tekrar": tekrar, "uyarilar": list(uyarilar)}
    if eposta is not None:
        cevap["eposta"] = eposta
    return cevap


def _gune_ya_da_parcalara(bag: psycopg.Connection, satir: tuple, icerik: bytes, tespit_bicimi: str, gun: Gun | None,
                          kullanici: Kullanici, adres: str) -> dict[str, object] | None:
    """E-posta ise parçalarına ayrılıp parçalar güne bağlanır (e-postanın kendisi bağlanmaz); değilse dosya güne bağlanır.
    Başka şirketin belgesi güne eklenmez (T-36); dosya saklı kalır, cevap 409."""
    if tespit_bicimi in ("msg", "eml"):
        return epostayi_isle(bag, satir[0], icerik, gun, kullanici, adres, _gune_ekle, tespit_bicimi)
    if gun is not None:
        sirketler.baska_sirketinse_dur(bag, gun, satir[1], icerik)
    _gune_ekle(bag, gun, satir[0], kullanici, adres)
    return None


def _guvenli_bagla(bag: psycopg.Connection, satir: tuple, icerik: bytes, tespit_bicimi: str, gun: Gun | None,
                   kullanici: Kullanici, adres: str) -> dict[str, object] | None:
    """Güne bağlama reddedilirse (başka şirket, kapalı gün) dosya kaydı ve denetim kaydı YİNE kalır: reddin kendisi de kanıttır.
    Bağlamaya kadar yazılanlar kaydedilir, sonra hata yukarı gider (hata işleyici işlemi geri alsa bile kayıt durur)."""
    try:
        return _gune_ya_da_parcalara(bag, satir, icerik, tespit_bicimi, gun, kullanici, adres)
    except UygulamaHatasi as hata:
        denetim.yaz(bag, "gune_ekleme_reddedildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"dosya:{satir[0]}",
                    ayrinti={**(gun.denetim() if gun else {}), "kod": hata.kod, "mesaj": hata.mesaj[:300]}, adres=adres)
        bag.commit()
        raise


@yonlendirici.post("/api/dosyalar")
def dosya_yukle(
    istek: Request,
    cevap: Response,
    icerik: bytes | None = Body(default=None, media_type="application/octet-stream"),
    kullanici: Kullanici = Depends(rol_gerekli("hazirlayan", "yonetici")),
    bag: psycopg.Connection = Depends(baglanti),
) -> dict[str, object]:
    """Tek dosyayı alır: yeni ise 201, aynı içerik daha önce geldiyse 200 ve `tekrar: true`."""
    en_cok_mb = istek.app.state.ayarlar.dosya_en_cok_mb
    boyutu_denetle(icerik, en_cok_mb)
    ad = _ad(istek)
    gun = _gun(istek, kullanici, bag)
    govde, yeni = dosya_al(bag, icerik or b"", ad, gun, kullanici, istemci_adresi(istek), en_cok_mb)
    if yeni:
        cevap.status_code = 201
    return govde


def boyutu_denetle(icerik: bytes | None, en_cok_mb: int) -> None:
    """Boş dosya 422 dosya_bos, sınırı aşan 413 dosya_cok_buyuk."""
    if not icerik:
        raise UygulamaHatasi(422, "dosya_bos", "Dosya boş")
    if len(icerik) > en_cok_mb * 1024 * 1024:
        raise UygulamaHatasi(413, "dosya_cok_buyuk", f"Dosya en çok {en_cok_mb} MB olabilir")


def dosya_al(bag: psycopg.Connection, icerik: bytes, ad: str, gun: Gun | None, kullanici: Kullanici, adres: str, en_cok_mb: int,
             kaynak: str = "yukleme") -> tuple[dict[str, object], bool]:
    """Tek dosyayı saklar, (gün verildiyse) güne bağlar, denetim kaydını yazar ve KAYDEDER (commit); (cevap gövdesi, yeni mi).
    POST /api/dosyalar ve sabah tek tuş (T-135, sabah/akis.py) AYNI yoldan geçer: posta kutusundan çekilen e-posta elle yüklenen
    gibi parçalarına ayrılır, aynı tekrar ve şirket kurallarına uyar. `kaynak` dosyanın nereden geldiği (göç 0004: yukleme · posta ·
    klasor); elle yüklemede 'yukleme' — denetim ayrıntısı o zaman bugünküyle birebir aynıdır."""
    boyutu_denetle(icerik, en_cok_mb)
    ozet = hashlib.sha256(icerik).hexdigest()
    tespit = okuma_onbellegi.tespit(bag, icerik, ad)  # T-58: aynı belge yeniden yüklenince görüntüden yeniden okunmaz
    if tespit.tur == "calisma_dosyasi":  # T-98: girdi değil — saklanmaz, güne girmez (bkz. dosya başı)
        raise UygulamaHatasi(422, "calisma_dosyasi", "Çalışma kitabı (günlük mutabakat şablonu) girdi değil; saklanmadı")
    satir = bag.execute(
        f"INSERT INTO dosya (ozet, ad, tur, bicim, boyut, icerik, kaynak, yukleyen_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
        f"ON CONFLICT (ozet) DO NOTHING RETURNING {_ALANLAR}",
        (ozet, ad, tespit.tur, tespit.bicim, len(icerik), icerik, kaynak, kullanici.id),
    ).fetchone()
    nereden = {} if kaynak == "yukleme" else {"kaynak": kaynak}
    if satir is None:  # aynı içerik daha önce yüklenmiş
        onceki = bag.execute(f"SELECT {_ALANLAR} FROM dosya WHERE ozet = %s", (ozet,)).fetchone()
        denetim.yaz(bag, "dosya_tekrar", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                    nesne=f"dosya:{onceki[0]}", ayrinti={"ad": ad, "ozet": ozet, **nereden}, adres=adres)
        eposta = _guvenli_bagla(bag, onceki, icerik, tespit.bicim, gun, kullanici, adres)
        bag.commit()
        return _disari(onceki, tekrar=True, uyarilar=tuple(eposta["uyarilar"]) if eposta else (), eposta=eposta), False  # type: ignore[arg-type]
    denetim.yaz(bag, "dosya_yuklendi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"dosya:{satir[0]}",
                ayrinti={"ad": ad, "ozet": ozet, "boyut": len(icerik), "bicim": tespit.bicim, "tur": tespit.tur,
                         "uyarilar": list(tespit.uyarilar), **nereden}, adres=adres)
    eposta = _guvenli_bagla(bag, satir, icerik, tespit.bicim, gun, kullanici, adres)
    bag.commit()
    uyarilar = tespit.uyarilar + (tuple(eposta["uyarilar"]) if eposta else ())  # type: ignore[arg-type]
    return _disari(satir, tekrar=False, uyarilar=uyarilar, eposta=eposta), True


_PARCASI_GUNDE = "EXISTS (SELECT 1 FROM dosya p JOIN gun_dosyasi g ON g.dosya_id = p.id WHERE p.ust_dosya_id = d.id{kosul})"  # e-posta: parçası güne bağlı
_KENDISI_GUNDE = "EXISTS (SELECT 1 FROM gun_dosyasi g WHERE g.dosya_id = d.id{kosul})"


@yonlendirici.get("/api/dosyalar")
def dosya_listesi(
    istek: Request, kullanici: Kullanici = Depends(gecerli_kullanici),
    gorunen: list[sirketler.Sirket] = Depends(sirketler.gorunen_sirketler), bag: psycopg.Connection = Depends(baglanti),
) -> list[dict[str, object]]:
    """Kişinin görebildiği son 200 dosya, yeniden eskiye (içerik olmadan). Şirket kapsamı öteki liste adresleriyle aynı yardımcıdan
    (gorunen_sirketler: söylenen şirket ya da görebildiği hepsi). Görünen: o şirketlerden birinin gününe bağlı dosyalar (biri yeter) ve
    parçalarından biri öyle bağlı olan e-postalar; yalnız yöneticiye, yalnız şirket söylenmemişken, ne kendisi ne parçası bir güne bağlı
    olanlar (T-186 K1)."""
    sirket_idleri = [s.id for s in gorunen]
    gunsuz_dahil = kullanici.rol == "yonetici" and not sirketler.istenen_kod(istek)
    satirlar = bag.execute(
        f"SELECT {_ALANLAR} FROM dosya d WHERE {_KENDISI_GUNDE.format(kosul=' AND g.sirket_id = ANY(%s)')} "
        f"OR {_PARCASI_GUNDE.format(kosul=' AND g.sirket_id = ANY(%s)')} "
        f"OR (%s::boolean AND NOT {_KENDISI_GUNDE.format(kosul='')} AND NOT {_PARCASI_GUNDE.format(kosul='')}) "
        "ORDER BY yuklendi DESC, id DESC LIMIT 200",
        (sirket_idleri, sirket_idleri, gunsuz_dahil)).fetchall()
    return [_disari(s, tekrar=False) for s in satirlar]
