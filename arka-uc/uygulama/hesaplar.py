"""
Beklenen hesap listesi — GET /api/hesaplar (kişinin görebildiği şirketler), POST /api/hesaplar/ice-aktar, GET /api/hesaplar/disa-aktar
ve PUT /api/hesaplar/{iban}/etkin (yalnız yönetici; T-56 Hesaplar ekranı).

- Liste (GET): yönetici bütün şirketleri, rol kullanıcısı yalnız bağlı olduğu şirketlerin hesaplarını görür (T-36 ilkesi).
  🔴 29.09.2026 (T-56 keşfi): her role bütün şirketlerin IBAN listesi gidiyordu.
- İçeri aktarma CSV ya da Excel'dir (xlsx: ilk sayfa, aynı başlıklar; hücre yazısı olduğu gibi alınır). CSV noktalı virgüllü;
  UTF-8 ya da Windows-1254. Başlık:
  kod;sirket_kodu;sirket;banka_kodu;banka;iban;para_birimi;okuyucu;aciklama[;hesap_no]
  `hesap_no` (T-48, isteğe bağlı): bankanın ekstrede yazdığı IBAN dışı hesap kimliği (QNB/HSBC MT940 :25:), birden çok yazım
  "|" ile; hesap_kimligi tablosuna yazılır, IBAN'sız belge bununla hesaba bağlanır (eslesme.py).
- Hepsi ya da hiçbiri: bir satır bile geçersizse (IBAN sağlaması, para birimi, eksik kolon) hiçbir şey yazılmaz;
  hatalı satırlar numaralarıyla döner. Şirket ve banka koduyla, hesap IBAN'la eşleşir: varsa güncellenir, yoksa eklenir.
- Listede olmayan hesap silinmez (geçmiş sonuçlar ona bağlı); kapatmak ayrı iştir. Aktarma denetim kaydına yazılır.
- Liste değişince kapanmamış günler kendiliğinden yeniden hesaplanır (T-16); kapanmış günlere dokunulmaz.
- Dışa aktarma: etkin hesaplar içe aktarma biçiminde CSV (UTF-8 BOM, ';'): Excel'de açılır, düzenlenir, geri yüklenir.
- Kapatma / açma (PUT …/etkin): kapalı hesap listede ve geçmişte kalır ama karşılaştırmaya girmez (motor `etkin` hesaplara bakar);
  listeyi yeniden yüklemek listedeki hesapları açar. Değişince kapanmamış günler yeniden hesaplanır; denetim kaydına yazılır.
"""

from __future__ import annotations

import csv
import io

import psycopg
from fastapi import APIRouter, Body, Depends, Request, Response
from pydantic import BaseModel

from . import denetim, iban
from .dosya_turu import bicim_bul, metin_coz
from .eslesme import normalle
from .hatalar import UygulamaHatasi
from .kullanicilar import Kullanici
from .mutabakat.calistirma import yeniden_hesapla
from .mutabakat.gun_durumu import ayarlari_kilitle
from .okuyucular import tablo
from .oturum import gecerli_kullanici, istemci_adresi, rol_gerekli
from .sirketler import erisilebilir
from .veritabani import baglanti

yonlendirici = APIRouter()
KOLONLAR = ("kod", "sirket_kodu", "sirket", "banka_kodu", "banka", "iban", "para_birimi", "okuyucu", "aciklama")
# İsteğe bağlı kolonlar (herhangi biri, zorunlu kolonlardan sonra): hesap_no — bankanın ekstrede yazdığı IBAN dışı hesap kimliği
# (QNB/HSBC MT940 :25:, T-48); posta_gondericisi — bankanın ekstre gönderen e-posta adresi ya da alan adı (T-33 ek, Tuğçe'nin
# 28.09 listesi): sabah toplama "e-posta bulundu"yu gönderen adresinin içinde küçük harfle arar. Birden çok yazım "|" ile.
SECMELI_KOLONLAR = ("hesap_no", "posta_gondericisi")


class HesapEtkinligi(BaseModel):
    etkin: bool


def _hesaplar(bag: psycopg.Connection, sirket_idleri: list[int], hesap_iban: str | None = None) -> list[dict[str, object]]:
    """Verilen şirketlerin hesapları (şirket kodu, banka adı, sırayla); `hesap_iban` verilirse yalnız o hesap."""
    satirlar = bag.execute(
        "SELECT h.kisa_ad, h.iban, h.para_birimi, s.kod, s.ad, b.kod, b.ad, h.okuyucu, h.aciklama, h.posta_gondericisi, h.etkin, "
        "COALESCE((SELECT string_agg(k.deger, '|' ORDER BY k.deger) FROM hesap_kimligi k WHERE k.hesap_id = h.id AND k.tur = 'hesap_no'), '') "
        "FROM hesap h JOIN sirket s ON s.id = h.sirket_id JOIN banka b ON b.id = h.banka_id "
        "WHERE h.sirket_id = ANY(%s) AND (%s::text IS NULL OR h.iban = %s) ORDER BY s.kod, b.ad, h.id",
        (sirket_idleri, hesap_iban, hesap_iban)).fetchall()
    return [{"kod": ad, "ad": ad or i, "iban": i, "paraBirimi": pb, "sirket": sa, "sirketKodu": sk, "banka": ba, "bankaKodu": bk,
             "okuyucu": ok, "aciklama": ac, "postaGondericisi": pg, "etkin": e, "hesapNo": hn}
            for ad, i, pb, sk, sa, bk, ba, ok, ac, pg, e, hn in satirlar]


def _gorulen_sirketler(bag: psycopg.Connection, kullanici: Kullanici) -> list[int]:
    return [s.id for s in erisilebilir(bag, kullanici)]


@yonlendirici.get("/api/hesaplar")
def hesap_listesi(kullanici: Kullanici = Depends(gecerli_kullanici), bag: psycopg.Connection = Depends(baglanti)) -> list[dict[str, object]]:
    """Kişinin görebildiği şirketlerin hesapları (yönetici: hepsi)."""
    return _hesaplar(bag, _gorulen_sirketler(bag, kullanici))


def _tablodan_csv(icerik: bytes) -> str:
    """Excel (xlsx) hesap listesi → içe aktarma CSV'si: ilk sayfa, aynı başlıklar, hücre yazısı olduğu gibi (sayı hücresi ham
    yazımıyla). Boş satırlar ve satır sonundaki boş hücreler atlanır."""
    try:
        satirlar = tablo.satirlari_oku(icerik, "xlsx")
    except tablo.OkumaHatasi as hata:
        raise UygulamaHatasi(422, "hesap_listesi_gecersiz", f"Excel okunamadı: {hata}") from None
    cikti = io.StringIO()
    yazici = csv.writer(cikti, delimiter=";", lineterminator="\n")
    for satir in satirlar:
        hucreler = [tablo.metin(h) for h in satir]
        while hucreler and not hucreler[-1]:
            hucreler.pop()
        if hucreler:
            yazici.writerow(hucreler)
    return cikti.getvalue()


def _satirlari_denetle(metin: str) -> list[dict[str, str]]:
    okuyucu = csv.DictReader(io.StringIO(metin), delimiter=";")
    basliklar = tuple(k.strip() for k in (okuyucu.fieldnames or []))
    ekler = basliklar[len(KOLONLAR):]
    if basliklar[:len(KOLONLAR)] != KOLONLAR or any(k not in SECMELI_KOLONLAR for k in ekler) or len(set(ekler)) != len(ekler):
        raise UygulamaHatasi(422, "hesap_listesi_gecersiz", "Başlık şu olmalı: " + ";".join(KOLONLAR) + " (isteğe bağlı: ;" + ";".join(SECMELI_KOLONLAR) + ")")
    satirlar, hatalar = [], []
    for sira, satir in enumerate(okuyucu, start=2):
        s = {k.strip(): (v or "").strip() for k, v in satir.items() if k}
        s.setdefault("hesap_no", "")
        s.setdefault("posta_gondericisi", "")
        gondericiler = [g.strip().lower() for g in s["posta_gondericisi"].split("|") if g.strip()]
        if any(" " in g or "." not in g for g in gondericiler):
            hatalar.append(f"satır {sira}: posta göndericisi geçersiz (e-posta adresi ya da alan adı, boşluksuz)")
        s["posta_gondericisi"] = "|".join(gondericiler)
        s["hesap_no_yazimlari"] = sorted({normalle(p) for p in s["hesap_no"].split("|") if p.strip()})  # type: ignore[assignment]
        try:
            s["iban"] = iban.dogrula(s["iban"])
        except iban.IbanHatasi as hata:
            hatalar.append(f"satır {sira}: IBAN geçersiz ({hata.kod})")
        s["para_birimi"] = s["para_birimi"].upper()
        if len(s["para_birimi"]) != 3 or not s["para_birimi"].isascii() or not s["para_birimi"].isalpha():
            hatalar.append(f"satır {sira}: para birimi geçersiz")
        if not (s["sirket_kodu"] and s["sirket"] and s["banka_kodu"] and s["banka"]):
            hatalar.append(f"satır {sira}: şirket ve banka kodu/adı zorunlu")
        satirlar.append(s)
    if len({s["iban"] for s in satirlar}) != len(satirlar):
        hatalar.append("aynı IBAN birden çok kez var")
    if hatalar:
        raise UygulamaHatasi(422, "hesap_listesi_gecersiz", "; ".join(hatalar[:20]))
    return satirlar


@yonlendirici.post("/api/hesaplar/ice-aktar")
def ice_aktar(istek: Request, icerik: bytes | None = Body(default=None, media_type="text/csv"),
              kullanici: Kullanici = Depends(rol_gerekli("yonetici")), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, int]:
    icerik = icerik or b""
    metin = _tablodan_csv(icerik) if bicim_bul(icerik) == "xlsx" else metin_coz(icerik)
    if not metin or not metin.strip():
        raise UygulamaHatasi(422, "hesap_listesi_gecersiz", "Liste boş ya da metin / Excel değil")
    ayarlari_kilitle(bag)  # GPT S6: süren hesaplamalar kaydedilsin, sonra yeni listeyle yenilensin
    eklenen = guncellenen = 0
    for s in _satirlari_denetle(metin):
        sirket = bag.execute("INSERT INTO sirket (kod, ad) VALUES (%s, %s) ON CONFLICT (kod) DO UPDATE SET ad = EXCLUDED.ad, etkin = true RETURNING id",
                             (s["sirket_kodu"].upper(), s["sirket"])).fetchone()[0]
        banka = bag.execute("INSERT INTO banka (kod, ad) VALUES (%s, %s) ON CONFLICT (kod) DO UPDATE SET ad = EXCLUDED.ad RETURNING id",
                            (s["banka_kodu"].upper(), s["banka"])).fetchone()[0]
        yeni = bag.execute(
            "INSERT INTO hesap (sirket_id, banka_id, iban, para_birimi, okuyucu, aciklama, kisa_ad, posta_gondericisi) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (iban) DO UPDATE SET sirket_id = EXCLUDED.sirket_id, banka_id = EXCLUDED.banka_id, para_birimi = EXCLUDED.para_birimi, "
            "okuyucu = EXCLUDED.okuyucu, aciklama = EXCLUDED.aciklama, kisa_ad = EXCLUDED.kisa_ad, posta_gondericisi = EXCLUDED.posta_gondericisi, "
            "etkin = true RETURNING (xmax = 0)",
            (sirket, banka, s["iban"], s["para_birimi"], s["okuyucu"], s["aciklama"][:500], s["kod"][:60], s["posta_gondericisi"][:500])).fetchone()[0]
        eklenen, guncellenen = (eklenen + 1, guncellenen) if yeni else (eklenen, guncellenen + 1)
        # Hesap kimlikleri (T-48): listedeki yazımlar hesabın kimlik satırlarını bütünüyle belirler (eski yazım listeden düşerse silinir)
        hesap_id = bag.execute("SELECT id FROM hesap WHERE iban = %s", (s["iban"],)).fetchone()[0]
        bag.execute("DELETE FROM hesap_kimligi WHERE hesap_id = %s AND tur = 'hesap_no'", (hesap_id,))
        for yazim in s["hesap_no_yazimlari"]:
            bag.execute("INSERT INTO hesap_kimligi (hesap_id, tur, deger) VALUES (%s, 'hesap_no', %s)", (hesap_id, yazim))
    denetim.yaz(bag, "hesap_listesi_aktarildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne="hesap",
                ayrinti={"eklenen": eklenen, "guncellenen": guncellenen}, adres=istemci_adresi(istek))
    yenilenen = yeniden_hesapla(bag, "hesap listesi değişti", kullanici, istemci_adresi(istek))
    bag.commit()
    return {"eklenen": eklenen, "guncellenen": guncellenen, "yenidenHesaplanan": len(yenilenen)}


@yonlendirici.get("/api/hesaplar/disa-aktar")
def disa_aktar(istek: Request, kullanici: Kullanici = Depends(rol_gerekli("yonetici")), bag: psycopg.Connection = Depends(baglanti)) -> Response:
    """Etkin hesapların listesi içe aktarma biçiminde CSV (UTF-8 BOM, ';'): Excel'de açılır, düzenlenip geri yüklenir."""
    cikti = io.StringIO()
    yazici = csv.writer(cikti, delimiter=";", lineterminator="\r\n")
    yazici.writerow([*KOLONLAR, *SECMELI_KOLONLAR])
    hesaplar = [h for h in _hesaplar(bag, _gorulen_sirketler(bag, kullanici)) if h["etkin"]]
    for h in hesaplar:
        yazici.writerow([h["kod"], h["sirketKodu"], h["sirket"], h["bankaKodu"], h["banka"], h["iban"], h["paraBirimi"], h["okuyucu"],
                         h["aciklama"], h["hesapNo"], h["postaGondericisi"]])
    denetim.yaz(bag, "hesap_listesi_indirildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne="hesap",
                ayrinti={"hesap": len(hesaplar)}, adres=istemci_adresi(istek))
    bag.commit()
    return Response(("\ufeff" + cikti.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="hesap_listesi.csv"', "Cache-Control": "no-store"})


@yonlendirici.put("/api/hesaplar/{hesap_iban}/etkin")
def hesap_etkinligi(hesap_iban: str, govde: HesapEtkinligi, istek: Request, kullanici: Kullanici = Depends(rol_gerekli("yonetici")),
                    bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    """Hesabı kapatır (karşılaştırmaya girmez; listede ve geçmişte kalır) ya da açar; kapanmamış günler yeniden hesaplanır."""
    aranan = hesap_iban.strip().upper()
    satir = bag.execute("SELECT id, etkin FROM hesap WHERE iban = %s", (aranan,)).fetchone()
    if satir is None:
        raise UygulamaHatasi(404, "hesap_yok", "Hesap bulunamadı")
    kimlik, mevcut = satir
    yenilenen: list[object] = []
    if mevcut != govde.etkin:
        ayarlari_kilitle(bag)  # süren hesaplamalar kaydedilsin, sonra yeni listeyle yenilensin (GPT S6)
        bag.execute("UPDATE hesap SET etkin = %s WHERE id = %s", (govde.etkin, kimlik))
        denetim.yaz(bag, "hesap_acildi" if govde.etkin else "hesap_kapatildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi,
                    nesne=f"hesap:{kimlik}", ayrinti={"iban": aranan}, adres=istemci_adresi(istek))
        yenilenen = list(yeniden_hesapla(bag, "hesap listesi değişti", kullanici, istemci_adresi(istek)))
        bag.commit()
    return {**_hesaplar(bag, _gorulen_sirketler(bag, kullanici), aranan)[0], "yenidenHesaplanan": len(yenilenen)}
