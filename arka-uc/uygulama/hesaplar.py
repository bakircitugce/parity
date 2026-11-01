"""
Beklenen hesap listesi — GET /api/hesaplar (kişinin görebildiği şirketler), POST /api/hesaplar/ice-aktar, GET /api/hesaplar/disa-aktar
ve PUT /api/hesaplar/{iban}/etkin (yalnız yönetici; T-56 Hesaplar ekranı).

- Liste (GET): yönetici bütün şirketleri, rol kullanıcısı yalnız bağlı olduğu şirketlerin hesaplarını görür (T-36 ilkesi).
  🔴 29.09.2026 (T-56 keşfi): her role bütün şirketlerin IBAN listesi gidiyordu.
- İçeri aktarma CSV ya da Excel'dir (xlsx: ilk sayfa, aynı başlıklar; hücre yazısı olduğu gibi alınır). CSV noktalı virgüllü;
  UTF-8 ya da Windows-1254. Başlık:
  kod;sirket_kodu;sirket;banka_kodu;banka;iban;para_birimi;okuyucu;aciklama[;hesap_no][;posta_gondericisi][;ay_sonu_istisnasi][;standart_banka_yazisi]
  `hesap_no` (T-48, isteğe bağlı): bankanın ekstrede yazdığı IBAN dışı hesap kimliği (QNB/HSBC MT940 :25:), birden çok yazım
  "|" ile; hesap_kimligi tablosuna yazılır, IBAN'sız belge bununla hesaba bağlanır (eslesme.py). `ay_sonu_istisnasi` (T-114):
  "evet" yazılan hesap ay sonu kapanışını engellemez (payroll gibi) — T-174 / T-175: ekstresi gelmeyen işaretli hesabın T-Base ile
  SAP'ı tutmuyorsa (farklı ya da biri boş) engeller; kolon yoksa var olan işaretler korunur.
  `standart_banka_yazisi` (T-116, göç 0026): standart Excel'in "Banka" sütununa bu hesap için hep yazılan metin (Tuğçe'nin yazdığı
  gibi; içinde ';' varsa CSV'de tırnaklı — csv modülü okur); boşsa rapor ekstrenin kaynağını yazar; kolon yoksa var olan yazı korunur.
  Ay sonu istisnası (payroll) hesapta Banka hücresi bu yazı olsa da HEP boş kalır (T-129: Tuğçe'nin 17 dosyasında 64 payroll satırının
  hepsi boş, ekstresi gelen günler dahil).
  İsteğe bağlı DÖRT kolon için tek kural (T-186 K4, 01.11.2026): kolon başlıkta YOKSA var olan değer korunur; VARSA hücre ne diyorsa
  o yazılır — boş hücre hesap_no kimliklerini siler, posta_gondericisi'ni boşaltır, standart_banka_yazisi'ni temizler, ay sonu
  işaretini kaldırır. 🔴 Eski 9 kolonlu liste yeniden yüklenince hesap numaraları ve gönderen adresleri sessizce siliniyordu (inceleme
  31.10): IBAN'sız ekstre hesaba bağlanmaz, sabah toplama "e-posta bulundu" diyemezdi. Denetim kaydının ayrıntısı dosyadaki kolon
  adlarını da yazar (`kolonlar`): destekte hangi kolonların geldiği, hangilerinin korunduğu görülsün.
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
# İkisi de kolon YOKSA korunur, VARSA yazılır (boş hücre siler / boşaltır) — T-186 K4: aşağıdaki ay_sonu_istisnasi deseniyle aynı.
# ay_sonu_istisnasi — "evet" yazılan hesap (payroll gibi ekstresi gelmeyen) ay sonu kapanışını engellemez (T-114, Tuğçe 30.09) —
# T-174 / T-175: T-Base ile SAP'ı tutmuyorsa (farklı ya da biri boş) engeller;
# boş ya da "hayır" olağan hesap. Kolon başlıkta YOKSA var olan işaretler korunur (kullanıcı alıştığı kolonsuz listeyi yeniden
# yükleyince payroll işaretleri sessizce silinmesin — denetim 02.10).
# standart_banka_yazisi — standart Excel'in "Banka" (U) sütununa bu hesap için hep yazılan metin (T-116; ürün sahibi 03.10: Tuğçe'nin
# yazdığı gibi sabit). En çok 500 karakter (göç 0026); '=' ile başlayamaz (Excel'de formül olurdu). Kolon YOKSA var olan yazı korunur,
# varsa yazılır (boş hücre temizler) — ay_sonu_istisnasi deseni.
SECMELI_KOLONLAR = ("hesap_no", "posta_gondericisi", "ay_sonu_istisnasi", "standart_banka_yazisi")
YAZI_SINIRI = 500
_EVET, _HAYIR = {"evet", "e", "1", "true", "x"}, {"", "hayir", "hayır", "h", "0", "false"}


class HesapEtkinligi(BaseModel):
    etkin: bool


def _hesaplar(bag: psycopg.Connection, sirket_idleri: list[int], hesap_iban: str | None = None) -> list[dict[str, object]]:
    """Verilen şirketlerin hesapları (şirket kodu, banka adı, sırayla); `hesap_iban` verilirse yalnız o hesap."""
    satirlar = bag.execute(
        "SELECT h.kisa_ad, h.iban, h.para_birimi, s.kod, s.ad, b.kod, b.ad, h.okuyucu, h.aciklama, h.posta_gondericisi, h.etkin, "
        "COALESCE((SELECT string_agg(k.deger, '|' ORDER BY k.deger) FROM hesap_kimligi k WHERE k.hesap_id = h.id AND k.tur = 'hesap_no'), ''), "
        "h.ay_sonu_istisnasi, h.standart_banka_yazisi "
        "FROM hesap h JOIN sirket s ON s.id = h.sirket_id JOIN banka b ON b.id = h.banka_id "
        "WHERE h.sirket_id = ANY(%s) AND (%s::text IS NULL OR h.iban = %s) ORDER BY s.kod, b.ad, h.id",
        (sirket_idleri, hesap_iban, hesap_iban)).fetchall()
    return [{"kod": ad, "ad": ad or i, "iban": i, "paraBirimi": pb, "sirket": sa, "sirketKodu": sk, "banka": ba, "bankaKodu": bk,
             "okuyucu": ok, "aciklama": ac, "postaGondericisi": pg, "etkin": e, "hesapNo": hn, "aySonuIstisnasi": ist,
             "standartBankaYazisi": sby}
            for ad, i, pb, sk, sa, bk, ba, ok, ac, pg, e, hn, ist, sby in satirlar]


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


def _basliklar(metin: str) -> tuple[str, ...]:
    """Başlık satırı (kırpılmış): zorunlu kolonlar sırasıyla başta, ardından isteğe bağlı kolonlar (her biri en çok bir kez); değilse
    422. Denetim kaydı da bunu yazar: destekte "hangi kolonlar geldi, hangileri korundu" görülsün (T-186 K4)."""
    basliklar = tuple(k.strip() for k in (next(csv.reader(io.StringIO(metin), delimiter=";"), None) or []))
    ekler = basliklar[len(KOLONLAR):]
    if basliklar[:len(KOLONLAR)] != KOLONLAR or any(k not in SECMELI_KOLONLAR for k in ekler) or len(set(ekler)) != len(ekler):
        raise UygulamaHatasi(422, "hesap_listesi_gecersiz", "Başlık şu olmalı: " + ";".join(KOLONLAR) + " (isteğe bağlı: ;" + ";".join(SECMELI_KOLONLAR) + ")")
    return basliklar


def _satirlari_denetle(metin: str) -> list[dict[str, str]]:
    """Satırları okur ve denetler (hepsi ya da hiçbiri). İsteğe bağlı kolon başlıkta YOKSA satırda değeri None'dır (hesap_no için
    `hesap_no_yazimlari` None): ice_aktar var olanı korur. VARSA hücre ne diyorsa o; boş hücre siler / boşaltır (T-186 K4)."""
    basliklar = _basliklar(metin)
    okuyucu = csv.DictReader(io.StringIO(metin), delimiter=";")
    satirlar, hatalar = [], []
    for sira, satir in enumerate(okuyucu, start=2):
        s = {k.strip(): (v or "").strip() for k, v in satir.items() if k}
        s.setdefault("hesap_no", "")
        s.setdefault("posta_gondericisi", "")
        if any(h.strip() for h in satir.get(None) or []):  # başlığı olmayan fazla hücre: DictReader None anahtarına koyar; sessizce yutulmasın
            hatalar.append(f"satır {sira}: başlık satırında adı olmayan fazla hücre var")
        if "ay_sonu_istisnasi" in basliklar:
            istisna = s.get("ay_sonu_istisnasi", "").strip().lower()
            if istisna not in _EVET | _HAYIR:
                hatalar.append(f"satır {sira}: ay_sonu_istisnasi 'evet' ya da 'hayır' olmalı")
            s["ay_sonu_istisnasi"] = istisna in _EVET  # type: ignore[assignment]
        else:
            s["ay_sonu_istisnasi"] = None  # type: ignore[assignment]  # kolon yok: var olan işaret korunur (COALESCE, ice_aktar)
        if "standart_banka_yazisi" in basliklar:  # T-116: Tuğçe'nin "Banka" yazısı olduğu gibi (kırpılmaz; sınırı aşan açık hata)
            if len(s["standart_banka_yazisi"]) > YAZI_SINIRI:
                hatalar.append(f"satır {sira}: standart_banka_yazisi {YAZI_SINIRI} karakteri aşıyor")
            if s["standart_banka_yazisi"].startswith("="):
                hatalar.append(f"satır {sira}: standart_banka_yazisi '=' ile başlayamaz (Excel'de formül olur)")
        else:
            s["standart_banka_yazisi"] = None  # type: ignore[assignment]  # kolon yok: var olan yazı korunur (COALESCE, ice_aktar)
        if "posta_gondericisi" in basliklar:
            gondericiler = [g.strip().lower() for g in s["posta_gondericisi"].split("|") if g.strip()]
            if any(" " in g or "." not in g for g in gondericiler):
                hatalar.append(f"satır {sira}: posta göndericisi geçersiz (e-posta adresi ya da alan adı, boşluksuz)")
            s["posta_gondericisi"] = "|".join(gondericiler)
        else:
            s["posta_gondericisi"] = None  # type: ignore[assignment]  # kolon yok: var olan gönderici korunur (COALESCE, ice_aktar)
        # hesap_no (T-48): kolon VARSA listedeki yazımlar kimlik satırlarını bütünüyle belirler (boş hücre siler); YOKSA None → dokunulmaz
        s["hesap_no_yazimlari"] = (sorted({normalle(p) for p in s["hesap_no"].split("|") if p.strip()})  # type: ignore[assignment]
                                   if "hesap_no" in basliklar else None)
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
        gonderici = None if s["posta_gondericisi"] is None else s["posta_gondericisi"][:500]  # None = kolon yok: koru (T-186 K4)
        yeni = bag.execute(
            "INSERT INTO hesap (sirket_id, banka_id, iban, para_birimi, okuyucu, aciklama, kisa_ad, posta_gondericisi, ay_sonu_istisnasi, "
            "standart_banka_yazisi) VALUES (%s, %s, %s, %s, %s, %s, %s, COALESCE(%s::text, ''), COALESCE(%s::boolean, false), COALESCE(%s::text, '')) "
            "ON CONFLICT (iban) DO UPDATE SET sirket_id = EXCLUDED.sirket_id, banka_id = EXCLUDED.banka_id, para_birimi = EXCLUDED.para_birimi, "
            "okuyucu = EXCLUDED.okuyucu, aciklama = EXCLUDED.aciklama, kisa_ad = EXCLUDED.kisa_ad, "
            "posta_gondericisi = COALESCE(%s::text, hesap.posta_gondericisi), "  # NULL = kolon yok: koru (T-186 K4)
            "ay_sonu_istisnasi = COALESCE(%s::boolean, hesap.ay_sonu_istisnasi), "  # NULL = kolon yok: koru
            "standart_banka_yazisi = COALESCE(%s::text, hesap.standart_banka_yazisi), etkin = true RETURNING (xmax = 0)",
            (sirket, banka, s["iban"], s["para_birimi"], s["okuyucu"], s["aciklama"][:500], s["kod"][:60], gonderici,
             s["ay_sonu_istisnasi"], s["standart_banka_yazisi"], gonderici, s["ay_sonu_istisnasi"], s["standart_banka_yazisi"])).fetchone()[0]
        eklenen, guncellenen = (eklenen + 1, guncellenen) if yeni else (eklenen, guncellenen + 1)
        # Hesap kimlikleri (T-48): kolon VARSA listedeki yazımlar hesabın kimlik satırlarını bütünüyle belirler (eski yazım listeden
        # düşerse silinir); kolon YOKSA (None) var olan kimliklere dokunulmaz (T-186 K4)
        if s["hesap_no_yazimlari"] is not None:
            hesap_id = bag.execute("SELECT id FROM hesap WHERE iban = %s", (s["iban"],)).fetchone()[0]
            bag.execute("DELETE FROM hesap_kimligi WHERE hesap_id = %s AND tur = 'hesap_no'", (hesap_id,))
            for yazim in s["hesap_no_yazimlari"]:
                bag.execute("INSERT INTO hesap_kimligi (hesap_id, tur, deger) VALUES (%s, 'hesap_no', %s)", (hesap_id, yazim))
    denetim.yaz(bag, "hesap_listesi_aktarildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne="hesap",
                ayrinti={"eklenen": eklenen, "guncellenen": guncellenen, "kolonlar": list(_basliklar(metin))}, adres=istemci_adresi(istek))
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
                         h["aciklama"], h["hesapNo"], h["postaGondericisi"], "evet" if h["aySonuIstisnasi"] else "",
                         h["standartBankaYazisi"]])  # içinde ';' varsa csv modülü tırnaklar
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
