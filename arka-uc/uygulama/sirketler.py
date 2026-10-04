"""
Şirket boyutu (T-36) — kullanıcının şirketleri, isteğin şirketi, günün anahtarı, belgenin şirketi.

- Kullanıcı bir ya da birkaç şirkete bağlıdır (kullanici_sirket); yönetici hepsini görür. Yetki SUNUCUDA uygulanır: adres
  ya da kimlik değiştirerek başka şirketin günü okunamaz (403), o şirket adına yüklenemez, onaylanamaz.
- İsteğin şirketi `?sirket=KOD` (indirme bağlantıları) ya da `X-Sirket: KOD` başlığından gelir. Verilmezse kullanıcının TEK
  erişilebilir şirketi kullanılır; birden çoksa açık hata (sirket_secilmedi) — tahmin edilmez. Şirket yoksa: yöneticiye
  "hesap listesini yükleyin" (sirket_tanimsiz), ötekilere "şirket atanmamış" (sirket_atanmamis).
- Belgenin şirketi içeriğinden bulunur: IBAN'ları hesap listesinde hangi şirkete kayıtlıysa o. Bir şirketin gününe başka
  şirketin belgesi eklenmez (409 dosya_baska_sirketin); listede olmayan IBAN'lı belge eklenir, çalıştırmada uyarı olur.
  İşlem mutabakatı açıkken (T-42a) T-Base vadeli listesinin IBAN'ları da sayılır: başka şirketin vadeli listesi bu şirketin gününe
  girmez (bayrak kapalıyken liste okunmaz; bugünkü gibi şirketsiz sayılır).
- GET /api/sirketler: kullanıcının görebildiği ETKİN şirketler (ekran seçicisi bununla dolar).
- Şirket yönetimi (T-56 parça 2 eki, ürün sahibi 29.09 "PMTM ve PMYH seçicide görünsün", "örnek şirket kalkacak"): yalnız yönetici —
  GET /api/sirketler/hepsi (gizliler dahil, hesap sayısıyla), POST /api/sirketler (hesap listesi gelmeden şirket tanımlanır),
  PUT /api/sirketler/{kod}/etkin (gizle / göster: gizlenen şirket seçicilerde ve erişimde yoktur; günleri, hesapları silinmez;
  hesap listesi yüklenince yeniden görünür). Her değişiklik denetim kaydına yazılır.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import denetim, islem_ayari, takvim
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .mutabakat.gun import Gun
from .mutabakat.hazirlik import dosyayi_oku
from .okuma_onbellegi import onbellek as okuma_onbellegi
from .oturum import gecerli_kullanici, istemci_adresi, rol_gerekli
from .veritabani import baglanti

yonlendirici = APIRouter()
BASLIK = "x-sirket"
SORGU = "sirket"
KOD_DESENI = re.compile(r"^[A-Z0-9_-]{1,30}$")  # veritabanındaki kisa_kod alanıyla aynı kural


@dataclass(frozen=True)
class Sirket:
    id: int
    kod: str
    ad: str

    def disari(self) -> dict[str, str]:
        return {"kod": self.kod, "ad": self.ad}


def erisilebilir(bag: psycopg.Connection, kullanici: Kullanici) -> list[Sirket]:
    """Kullanıcının çalışabildiği şirketler, kod sırasıyla; yönetici için hepsi."""
    if kullanici.rol == "yonetici":
        satirlar = bag.execute("SELECT id, kod, ad FROM sirket WHERE etkin ORDER BY kod").fetchall()
    else:
        satirlar = bag.execute("SELECT s.id, s.kod, s.ad FROM sirket s JOIN kullanici_sirket ks ON ks.sirket_id = s.id "
                               "WHERE ks.kullanici_id = %s AND s.etkin ORDER BY s.kod", (kullanici.id,)).fetchall()
    return [Sirket(*s) for s in satirlar]


def istenen_kod(istek: Request) -> str:
    """İstekte söylenen şirket kodu (sorgu dizgisi önce, sonra başlık); yoksa boş."""
    return (istek.query_params.get(SORGU) or istek.headers.get(BASLIK, "")).strip().upper()


def sec(bag: psycopg.Connection, kullanici: Kullanici, kod: str) -> Sirket:
    """İsteğin şirketi. Kod verildiyse erişilebilir olmalı; verilmediyse tek erişilebilir şirket; ötesi açık hata."""
    izinli = erisilebilir(bag, kullanici)
    if kod:
        for s in izinli:
            if s.kod == kod:
                return s
        if bag.execute("SELECT 1 FROM sirket WHERE kod = %s", (kod,)).fetchone() is None:
            raise UygulamaHatasi(404, "sirket_yok", f"Şirket bulunamadı: {kod}")
        raise UygulamaHatasi(403, "sirket_yetkisi_yok", f"Bu şirket için yetkiniz yok: {kod}")
    if len(izinli) == 1:
        return izinli[0]
    if not izinli:
        if kullanici.rol == "yonetici":
            raise UygulamaHatasi(409, "sirket_tanimsiz", "Henüz şirket tanımlı değil; önce hesap listesini yükleyin")
        raise UygulamaHatasi(403, "sirket_atanmamis", "Size henüz bir şirket atanmadı; yöneticiye başvurun")
    raise UygulamaHatasi(422, "sirket_secilmedi", "Birden çok şirketiniz var; şirket seçin (X-Sirket başlığı ya da ?sirket=KOD)")


def secili_sirket(istek: Request, kullanici: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> Sirket:
    """Bağımlılık: isteğin şirketi (yetki denetimiyle). Günü değiştiren ve gün okuyan bütün adresler bunu kullanır."""
    return sec(bag, kullanici, istenen_kod(istek))


def gorunen_sirketler(istek: Request, kullanici: Kullanici = Depends(gecerli_kullanici),
                      bag: psycopg.Connection = Depends(baglanti)) -> list[Sirket]:
    """Bağımlılık (liste adresleri: son günler, pano, bana gelenler): şirket söylendiyse yalnız o; söylenmediyse kullanıcının
    görebildiği bütün şirketler (yönetici: hepsi). Hiç şirket yoksa gün adresleriyle aynı açık hata."""
    kod = istenen_kod(istek)
    if kod:
        return [sec(bag, kullanici, kod)]
    izinli = erisilebilir(bag, kullanici)
    if not izinli:
        sec(bag, kullanici, "")  # aynı hatayı üretir (sirket_tanimsiz / sirket_atanmamis)
    return izinli


def gunu_coz(tarih: date, sirket: Sirket = Depends(secili_sirket), bag: psycopg.Connection = Depends(baglanti)) -> Gun:
    """Bağımlılık: /api/gunler/{tarih}/… adreslerinde günün anahtarı (şirket + tarih). İş günü olmayan tarihe gün yoktur (T-38)."""
    return gun_kur(sirket, tarih, takvim.tatiller(bag))


def gun_kur(sirket: Sirket, tarih: date, tatiller: Iterable[date] = ()) -> Gun:
    takvim.is_gunu_degilse_dur(tarih, tatiller)
    return Gun(sirket.id, sirket.kod, tarih)


def sirket_bul(bag: psycopg.Connection, sirket_id: int) -> Sirket:
    satir = bag.execute("SELECT id, kod, ad FROM sirket WHERE id = %s", (sirket_id,)).fetchone()
    if satir is None:
        raise UygulamaHatasi(404, "sirket_yok", f"Şirket bulunamadı: #{sirket_id}")
    return Sirket(*satir)


def belgenin_sirketleri(bag: psycopg.Connection, ad: str, icerik: bytes, tarih: date | None = None) -> dict[int, str]:
    """Belgedeki IBAN'ların hesap listesinde kayıtlı olduğu şirketler: {şirket no: kod}. Okunamayan ya da listede IBAN'ı
    olmayan belge için boş (şirketi bilinmez; hedef güne eklenir, çalıştırma uyarır)."""
    saf = okuma_onbellegi.hazirla(bag, [icerik]).oku(icerik, ad)  # T-58: yüklemede okunan belge günün okumasına hazır kalır
    okuma = dosyayi_oku(ad, icerik, tarih, islem_listesi=islem_ayari.acik_mi(), saf=saf)
    ibanlar = {s.iban for s in (okuma.rapor.satirlar if okuma.rapor is not None else ())} | {e.iban for e in okuma.ekstreler}
    ibanlar |= {s.iban for s in (okuma.islem.satirlar if okuma.islem is not None else ())}  # T-42a vadeli listesi
    if not ibanlar:
        return {}
    return dict(bag.execute("SELECT DISTINCT s.id, s.kod FROM hesap h JOIN sirket s ON s.id = h.sirket_id WHERE h.iban = ANY(%s)",
                            (sorted(ibanlar),)).fetchall())


def baska_sirketinse_dur(bag: psycopg.Connection, gun: Gun, ad: str, icerik: bytes) -> None:
    """Belge yalnız başka şirket(ler)in hesaplarına aitse 409 dosya_baska_sirketin: yanlış şirketin gününe sessizce girmez."""
    sirketler = belgenin_sirketleri(bag, ad, icerik, gun.tarih)
    if sirketler and gun.sirket_id not in sirketler:
        raise UygulamaHatasi(409, "dosya_baska_sirketin",
                             f"Belge {', '.join(sorted(sirketler.values()))} şirketinin hesaplarına ait; {gun.sirket_kodu} gününe eklenmez")


@yonlendirici.get("/api/sirketler")
def sirket_listesi(kullanici: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> list[dict[str, str]]:
    """Kullanıcının görebildiği şirketler (yönetici: hepsi)."""
    return [s.disari() for s in erisilebilir(bag, kullanici)]


class YeniSirket(BaseModel):
    kod: str = Field(min_length=1, max_length=60)
    ad: str = Field(min_length=1, max_length=200)


class SirketEtkinligi(BaseModel):
    etkin: bool


def sirketleri_hepsi(bag: psycopg.Connection) -> list[dict[str, object]]:
    """Bütün şirketler (gizliler dahil) etkin hesap sayısıyla; yönetim ekranı için."""
    return [{"kod": kod, "ad": ad, "etkin": etkin, "hesap": hesap} for kod, ad, etkin, hesap in bag.execute(
        "SELECT s.kod, s.ad, s.etkin, (SELECT count(*) FROM hesap h WHERE h.sirket_id = s.id AND h.etkin) FROM sirket s ORDER BY s.kod").fetchall()]


@yonlendirici.get("/api/sirketler/hepsi")
def sirket_yonetim_listesi(_: Kullanici = Depends(rol_gerekli("yonetici")), bag: psycopg.Connection = Depends(baglanti)) -> list[dict[str, object]]:
    return sirketleri_hepsi(bag)


@yonlendirici.post("/api/sirketler", status_code=201)
def sirket_ekle(govde: YeniSirket, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Hesap listesi gelmeden şirket tanımlar (seçicide görünsün). Kod hesap listesindeki sirket_kodu ile aynı olmalı ki liste gelince eşleşsin."""
    kod, ad = govde.kod.strip().upper(), govde.ad.strip()
    if not KOD_DESENI.fullmatch(kod) or not ad:
        raise UygulamaHatasi(422, "sirket_gecersiz", "Şirket kodu 1–30 karakter (harf, rakam, tire, alt çizgi); ad boş olamaz")
    if bag.execute("SELECT 1 FROM sirket WHERE kod = %s", (kod,)).fetchone():
        raise UygulamaHatasi(409, "sirket_var", "Bu şirket kodu zaten var")
    bag.execute("INSERT INTO sirket (kod, ad) VALUES (%s, %s)", (kod, ad))
    denetim.yaz(bag, "sirket_olusturuldu", kullanici_id=yonetici.id, kullanici_adi=yonetici.kullanici_adi, nesne=f"sirket:{kod}",
                ayrinti={"kod": kod, "ad": ad}, adres=istemci_adresi(istek))
    bag.commit()
    return {"kod": kod, "ad": ad, "etkin": True, "hesap": 0}


@yonlendirici.put("/api/sirketler/{kod}/etkin")
def sirket_etkinligi(kod: str, govde: SirketEtkinligi, istek: Request, yonetici: Kullanici = Depends(rol_gerekli("yonetici")),
                     bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Gizler (seçicilerde ve erişimde yok; günleri ve hesapları kalır) ya da yeniden gösterir."""
    kod = kod.strip().upper()
    satir = bag.execute("SELECT etkin FROM sirket WHERE kod = %s", (kod,)).fetchone()
    if satir is None:
        raise UygulamaHatasi(404, "sirket_yok", f"Şirket bulunamadı: {kod}")
    if satir[0] != govde.etkin:
        bag.execute("UPDATE sirket SET etkin = %s WHERE kod = %s", (govde.etkin, kod))
        denetim.yaz(bag, "sirket_acildi" if govde.etkin else "sirket_kapatildi", kullanici_id=yonetici.id, kullanici_adi=yonetici.kullanici_adi,
                    nesne=f"sirket:{kod}", ayrinti={"kod": kod}, adres=istemci_adresi(istek))
        bag.commit()
    return next(s for s in sirketleri_hepsi(bag) if s["kod"] == kod)
