"""
Türkiye İş Bankası "HESAP ÖZETİ" PDF okuyucusu (T-115) — hesap başına metinli PDF (şubeden/portalden; ay sonu seti 31.05.2026'da iki
hesap, ikisi de hareketsiz, bakiye 0,00 TL). İş Bankası'nın öteki biçimleri ayrı okuyucularda: e-posta eki .xls (isbankasi.py), .txt
(isbankasi_metin.py).

Satırlar (pypdf düz metin): vergi dairesi, "HESAP ÖZETİ", "Müşteri-Hesap Bilgisi İşlem Bilgisi", "Sayın …", "Müşteri numarası : …",
"TCKN/YKN/VKN : …", "IBAN : TR46 9999 … (açık)", "Hesap Şube Kodu/Adı : …", "Ürün-Döviz Tipi : Vadesiz Hesap", "Mevcut Bakiye : 0,00 TL",
"Net Bakiye : 0,00 TL", "İşlem Yeri : …", "Belge Düzenleme Tarihi: 01.06.2026 - 14:29:10", "Sorgulama Kriterleri : Tarih Aralığı:
01.05.2026 00:00-31.05.2026 23:59", "İlgili tarihler arasında hesapta verilen kriterlere uygun bir hareket bulunmamaktadır!", dipnotlar,
"Türkiye İş Bankası AŞ | …", "Sayfa 1 / 1".
- Kapanış ve para birimi "Mevcut Bakiye : 0,00 TL" (TL → TRY). Tarih sorgu aralığından, ortak kural (ekstre.donem_cozumu): bütün ay
  → dönemin son günü, dönem başı ekstrede.
- Hareketsiz belge ("hareket bulunmamaktadır"): açılış = kapanış. 🔴 Hareketli gerçek örnek görülmedi: tablo düzeni tahmin edilmez,
  hareketli belge OKUNAMADI (açık neden); örnek gelince okuyucu genişler.
- Kaynak: satır = sayfadaki satır, sütun = sayfa. Banka ipucu ISBANKASI.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Kaynak, donem_cozumu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "isbankasi_hesap_ozeti_pdf", 1
BANKA, BANKA_KODU = "Türkiye İş Bankası", "ISBANKASI"
_BASLIK = "hesap ozeti"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_BAKIYE = re.compile(r"^mevcut bakiye\s*:\s*(\S+)\s+([a-z]{2,3})$")
_DONEM = re.compile(r"tarih araligi\s*:\s*(\d{2}\.\d{2}\.\d{4}) \d{2}:\d{2}\s*-\s*(\d{2}\.\d{2}\.\d{4}) \d{2}:\d{2}")
_HAREKETSIZ = "hareket bulunmamaktadir"
_BANKA = "turkiye is bankasi"
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 31.05.2026)")


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], desen: re.Pattern[str], duz: bool = True) -> tuple[Satir, re.Match[str]] | None:
    for s in satirlar:
        e = desen.search(duz_yazi(s.metin) if duz else s.metin)
        if e:
            return s, e
    return None


class IsBankasiHesapOzetiPdf:
    ad = AD
    surum = SURUM
    duzen = False

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:60]]
        return any(d == _BASLIK for d in duzler) and any(_BAKIYE.match(d) for d in duzler) and any(_BANKA in d for d in duzler)

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = _bul(satirlar, _IBAN, duz=False)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN :' bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        bakiye_yeri = _bul(satirlar, _BAKIYE)
        if bakiye_yeri is None:
            raise OkumaHatasi("deger", "'Mevcut Bakiye : … TL' bulunamadı")
        try:
            kapanis: Decimal = para.tutar_coz(bakiye_yeri[1].group(1), "tr")
            para_birimi = para.para_birimi_kodu(bakiye_yeri[1].group(2))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("tutar" if hata.kod != "para_birimi" else "deger", str(hata)) from None
        donem = _bul(satirlar, _DONEM)
        if donem is None:
            raise OkumaHatasi("tarih", "'Sorgulama Kriterleri : Tarih Aralığı: gg.aa.yyyy SS:DD-gg.aa.yyyy SS:DD' bulunamadı")
        tarih, donem_basi = donem_cozumu(_tarih(donem[1].group(1)), _tarih(donem[1].group(2)))
        if not any(_HAREKETSIZ in duz_yazi(s.metin) for s in satirlar):
            raise OkumaHatasi("deger", "hareketli İş Bankası hesap özeti PDF'i: tablo düzeni henüz tanınmıyor (gerçek örnek bekleniyor); "
                                       "belge insana düşer")
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=kapanis, kapanis=kapanis,
            hareketler=(), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(donem[0]), "para_birimi": _kaynak(bakiye_yeri[0]),
                       "acilis": _kaynak(bakiye_yeri[0]), "kapanis": _kaynak(bakiye_yeri[0])},
            banka_kodu=BANKA_KODU, donem_basi=donem_basi,
        )]


ISBANKASI_PDF = IsBankasiHesapOzetiPdf()
