"""
Ziraat Bankası "Müşteri Hesap Ekstresi" PDF okuyucusu (T-152) — internet şubesinin metinli PDF'i (Stimulsoft raporu; hesap başına bir
belge; 31.01.2026 ay sonu setinde iki hesap, ikisi de hareketsiz). Ziraat'ın öteki biçimleri ayrı okuyucularda: görüntü PDF
(ziraat.py, OCR), e-posta eki Excel (ziraat_excel.py).

Satırlar (pypdf düz metin): basım anı, banka adı ("Türkiye Cumhuriyeti Ziraat Bankası Anonim Şirketi", www.ziraatbank.com.tr), "Müşteri
Hesap Ekstresi", "Sayfa No: 1 / 1", adres, "Sayın : …", "Şube Kodu : …", "Müşteri / Hesap No : …", "IBAN : TR…", "Döviz Cinsi : TRY",
"Dönemi: 01.01.2026-31.01.2026", "Bakiye : 0,00 KMH Limit : 0,00 Kullanılabilir Bakiye : 0,00", tablo başlığı (Tarih · Referans · Tutar
· Bakiye · Açıklama), "0,00 0,00 Devir Bakiye", yasal not.
- Kapanış "Bakiye :" değerinden; KMH limiti ve kullanılabilir bakiye okunmaz (mutabakat bakiyeyledir). Para birimi "Döviz Cinsi".
  Tarih dönemden, ortak kural (ekstre.donem_cozumu): çok günlü dönem → son günü, dönem başı ekstrede (güne çekme: hazirlik.gune_cek).
- Açılış "Devir Bakiye" satırının bakiye sütunundan (sütun sırası Tutar · Bakiye).
- Hareketsiz belge (tabloda Devir'den başka satır yok): açılış = kapanış olmalı; değilse OKUNAMADI (belge kendi içinde çelişiyor).
  🔴 Hareketli gerçek örnek görülmedi: tablo düzeni tahmin edilmez, tarihle başlayan tablo satırı olan belge OKUNAMADI (açık neden);
  örnek gelince okuyucu genişler (İş Bankası PDF okuyucusunun T-115 kuralı).
- Kaynak: satır = sayfadaki satır, sütun = sayfa. Banka ipucu ZIRAAT.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Kaynak, donem_cozumu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "ziraat_hesap_ekstresi_pdf", 1
BANKA, BANKA_KODU = "Ziraat Bankası", "ZIRAAT"  # ziraat.py ile aynı (aynı bankanın görüntü belgesi)
_BASLIK = "musteri hesap ekstresi"
_BANKA = "ziraat bankasi"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_PARA = re.compile(r"^doviz cinsi\s*:\s*([a-z]{2,3})$")
_DONEM = re.compile(r"^donemi\s*:\s*(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4})$")
_BAKIYE = re.compile(r"^bakiye\s*:\s*(-?[\d.]+,\d{2})\s+kmh limit\b")
_DEVIR = re.compile(r"^(-?[\d.]+,\d{2})\s+(-?[\d.]+,\d{2})\s+devir bakiye$")
_TABLO = re.compile(r"\breferans\b.*\btutar\b.*\bbakiye\b")
_TARIHLE = re.compile(r"^\d{2}\.\d{2}\.\d{4}\b")
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 31.01.2026)")


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], desen: re.Pattern[str], duz: bool = True) -> tuple[Satir, re.Match[str]] | None:
    for s in satirlar:
        e = desen.search(duz_yazi(s.metin) if duz else s.metin)
        if e:
            return s, e
    return None


def _tutar(yazi: str) -> Decimal:
    try:
        return para.tutar_coz(yazi, "tr")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", str(hata)) from None


class ZiraatHesapEkstresiPdf:
    ad = AD
    surum = SURUM
    duzen = False

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:60]]
        return any(d == _BASLIK for d in duzler) and any(_BANKA in d for d in duzler) and any(_BAKIYE.match(d) for d in duzler)

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = _bul(satirlar, _IBAN, duz=False)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN :' bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        para_yeri = _bul(satirlar, _PARA)
        if para_yeri is None:
            raise OkumaHatasi("deger", "'Döviz Cinsi : …' bulunamadı")
        try:
            para_birimi = para.para_birimi_kodu(para_yeri[1].group(1))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        bakiye_yeri = _bul(satirlar, _BAKIYE)
        if bakiye_yeri is None:
            raise OkumaHatasi("deger", "'Bakiye : … KMH Limit' bulunamadı")
        kapanis = _tutar(bakiye_yeri[1].group(1))
        donem = _bul(satirlar, _DONEM)
        if donem is None:
            raise OkumaHatasi("tarih", "'Dönemi: gg.aa.yyyy-gg.aa.yyyy' bulunamadı")
        tarih, donem_basi = donem_cozumu(_tarih(donem[1].group(1)), _tarih(donem[1].group(2)))
        tablo = next((k for k, s in enumerate(satirlar) if _TABLO.search(duz_yazi(s.metin))), None)
        if tablo is None:
            raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı (Tarih · Referans · Tutar · Bakiye · Açıklama)")
        if any(_TARIHLE.match(duz_yazi(s.metin)) for s in satirlar[tablo + 1:]):
            raise OkumaHatasi("deger", "hareketli Ziraat hesap ekstresi PDF'i: tablo düzeni henüz tanınmıyor (gerçek örnek bekleniyor); "
                                       "belge insana düşer")
        devir = _bul(satirlar[tablo + 1:], _DEVIR)
        if devir is None:
            raise OkumaHatasi("deger", "'Devir Bakiye' satırı bulunamadı")
        acilis = _tutar(devir[1].group(2))
        if acilis != kapanis:
            raise OkumaHatasi("deger", "tabloda hareket yok ama devir bakiyesi bakiyeden farklı; belge kendi içinde çelişiyor")
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,
            hareketler=(), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(donem[0]), "para_birimi": _kaynak(para_yeri[0]),
                       "acilis": _kaynak(devir[0]), "kapanis": _kaynak(bakiye_yeri[0])},
            banka_kodu=BANKA_KODU, donem_basi=donem_basi,
        )]


ZIRAAT_PDF = ZiraatHesapEkstresiPdf()
