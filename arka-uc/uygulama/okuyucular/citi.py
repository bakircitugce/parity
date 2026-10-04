"""
Citibank "ACCOUNT STATEMENT / HESAP EKSTRESI" PDF okuyucusu (T-34g) — hesap başına metinli PDF (e-posta eki), İngilizce yazım.
Gerçek örnek (05.08.2026, TRY; depoda değil): hareketsiz gün. Metin yerleşime göre okunur (`duzen=True`): düz akışta belgenin
bütün satırları birbirine yapışıyor.

Satırlar: "ACCOUNT STATEMENT / HESAP EKSTRESI", "IBAN   XXXXXXXXXXXXXXXXXXXXXXXX16" (yalnız son 2 hane görünür), "Döviz Kodu /
Currency   TRY", "Hesap Kesim Tarihi/Statement Date   05.08.26", "Devir Tarihi / Start Date   28.03.24" (hesabın devir tarihi,
belge tarihi değil), tablo başlığı "Booking dd  Transaction Description  Value  Amount" / "TARIH ACIKLAMA VALOR TUTAR",
"05.08.26  OPEN.BALANCE/ACILIS BAKIYESI  1,234.56", hareket satırları, "05.08.26 CLOS.BALANCE/CURRENT BALANCE  1,234.56",
"KAPANIS / GECERLI BAKIYE", "0  Debits  0.00", "0  Credits  0.00", "* = UNAUTH ENTRY / R = REVERSAL", altlık.
- IBAN maskeli: `iban` boş, `hesap_no` = maske yıldızla ("************************16"); hesaba bağlama T-48 deseniyle ve
  `banka_kodu` "CITI" ipucuyla (hesap listesinde banka kodu CITI ya da adında "citi"): aynı bankanın aynı para birimindeki
  hesaplarından son 2 hanesi uyan TEK hesap; yoksa/çoksa insana düşer. Maskesiz gelirse sağlaması denetlenir.
- Tarih CLOS.BALANCE satırının günü (gg.aa.yy → 20yy; "Statement Date" son kesim tarihidir, ay sonunda daha eski olabilir —
  T-115); açılış/kapanış OPEN/CLOS.BALANCE satırlarından; bankanın toplamları "N Debits X" /
  "N Credits Y" (sayı + tutar) → doğrulamada hareketlerle karşılaştırılır; sayı okunan hareket sayısıyla tutmazsa OKUNAMADI.
- Hareket satırı "gg.aa.yy açıklama gg.aa.yy ±tutar" (kayıt tarihi, açıklama, valör, tutar; borç eksi) 🔴 gerçek hareketli örnek
  yok: tahmin; işaret kuralı yanlışsa Debits/Credits toplamları tutmaz → OKUNAMADI (sessiz yanlış okuma yok). OPEN ile CLOS
  satırları arasında tanınmayan satır OKUNAMADI.
- Tutar yazımı İngilizce ("1,234.56"); Türkçe yazım OKUNAMADI. Kaynak: satır = sayfadaki (yerleşim) satır, sütun = sayfa.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "citi_pdf", 1
BANKA, BANKA_KODU = "Citibank", "CITI"
_BASLIK = "account statement / hesap ekstresi"
_IBAN = re.compile(r"^IBAN\s+(\S+)$")
_PARA_BIRIMI = re.compile(r"^doviz kodu / currency\s+(\S+)$")
_KESIM = re.compile(r"statement date\s+(\d{2}\.\d{2}\.\d{2,4})$")
_ACILIS = re.compile(r"^(\d{2}\.\d{2}\.\d{2,4})\s+open\.balance/acilis bakiyesi\s+(\S+)$")
_KAPANIS = re.compile(r"^(\d{2}\.\d{2}\.\d{2,4})\s+clos\.balance/current balance\s+(\S+)$")
_BORC = re.compile(r"^(\d+)\s+debits\s+(\S+)$")
_ALACAK = re.compile(r"^(\d+)\s+credits\s+(\S+)$")
_HAREKET = re.compile(r"^(\d{2}\.\d{2}\.\d{2,4})\s+(.*?)\s+(\d{2}\.\d{2}\.\d{2,4})\s+(\S+)$")  # kayıt tarihi, açıklama, valör, tutar
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2}|\d{4})$")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        yil = int(e.group(3))
        try:
            return date(yil + 2000 if yil < 100 else yil, int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05.08.26)")


def _tutar(yazi: str) -> Decimal:
    try:
        return para.tutar_coz(yazi, "en")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}' (İngilizce yazım beklenir: 1,234.56)") from None


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], desen: re.Pattern[str], duz: bool = True) -> tuple[int, Satir, re.Match[str]] | None:
    for i, s in enumerate(satirlar):
        e = desen.search(duz_yazi(s.metin) if duz else s.metin)
        if e:
            return i, s, e
    return None


class CitiPdf:
    ad = AD
    surum = SURUM
    duzen = True  # düz akışta satırlar yapışıyor; yerleşime göre çıkarılır

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        ust = satirlar[:60]
        duzler = [duz_yazi(s.metin) for s in ust]
        # başlık + IBAN satırı yeter: eksik satırlı Citi belgesi yine tanınır ve eksiği açıkça söylenir (CLOS.BALANCE yok, para birimi yok…)
        return any(d == _BASLIK for d in duzler) and _bul(ust, _IBAN, duz=False) is not None

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = _bul(satirlar, _IBAN, duz=False)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN' satırı bulunamadı")
        yazim = iban_yeri[2].group(1)
        if "X" in yazim:
            hesap, hesap_no = "", yazim.replace("X", "*")  # yalnız son haneler bilinir: hesaba bağlama desen + banka + para birimiyle
        else:
            try:
                hesap, hesap_no = iban.dogrula(yazim), ""
            except iban.IbanHatasi as hata:
                raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        pb_yeri = _bul(satirlar, _PARA_BIRIMI)
        if pb_yeri is None:
            raise OkumaHatasi("deger", "para birimi bulunamadı (beklenen 'Döviz Kodu / Currency  TRY')")
        try:
            para_birimi = para.para_birimi_kodu(pb_yeri[2].group(1))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        kesim = _bul(satirlar, _KESIM)
        if kesim is None:
            raise OkumaHatasi("tarih", "'Statement Date' bulunamadı")
        acilis_yeri, kapanis_yeri = _bul(satirlar, _ACILIS), _bul(satirlar, _KAPANIS)
        if acilis_yeri is None:
            raise OkumaHatasi("deger", "'OPEN.BALANCE' satırı bulunamadı")
        if kapanis_yeri is None:
            raise OkumaHatasi("deger", "'CLOS.BALANCE' satırı bulunamadı")
        if kapanis_yeri[0] <= acilis_yeri[0]:
            raise OkumaHatasi("deger", "'CLOS.BALANCE' satırı 'OPEN.BALANCE'tan önce geliyor")
        acilis, kapanis = _tutar(acilis_yeri[2].group(2)), _tutar(kapanis_yeri[2].group(2))
        hareketler = [self._hareket(len_, s) for len_, s in enumerate(satirlar[acilis_yeri[0] + 1:kapanis_yeri[0]], start=1)]
        borc, alacak = _bul(satirlar, _BORC), _bul(satirlar, _ALACAK)
        borc_toplami = _tutar(borc[2].group(2)) if borc else None
        alacak_toplami = _tutar(alacak[2].group(2)) if alacak else None
        for ad, yer, sayi in (("Debits", borc, sum(1 for h in hareketler if h.tutar < 0)), ("Credits", alacak, sum(1 for h in hareketler if h.tutar > 0))):
            if yer is not None and int(yer[2].group(1)) != sayi:
                raise OkumaHatasi("deger", f"'{ad}' sayısı {yer[2].group(1)}, okunan hareket satırı {sayi}: tablo eksik ya da işaret kuralı farklı")
        # 🔴 Ay sonu seti 31.05.2026 (T-115): "Hesap Kesim Tarihi" 26.05 (son kesim), CLOS.BALANCE satırı 31.05 — bakiye o güne kadar
        # geçerlidir; ekstre kapanış satırının gününe yazılır, kesim tarihine değil (yoksa 31.05'in belgesi "başka gün" olurdu).
        tarih = _tarih(kapanis_yeri[2].group(1))
        if tarih < _tarih(kesim[2].group(1)):
            raise OkumaHatasi("tarih", f"'CLOS.BALANCE' satırının tarihi ({kapanis_yeri[2].group(1)}) 'Statement Date'ten ({kesim[2].group(1)}) önce")
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis,
            kapanis=kapanis, hareketler=tuple(hareketler), banka_borc_toplami=borc_toplami, banka_alacak_toplami=alacak_toplami,
            kaynaklar={"iban": _kaynak(iban_yeri[1]), "tarih": _kaynak(kapanis_yeri[1]), "para_birimi": _kaynak(pb_yeri[1]),
                       "acilis": _kaynak(acilis_yeri[1]), "kapanis": _kaynak(kapanis_yeri[1])},
            hesap_no=hesap_no, banka_kodu=BANKA_KODU,
        )]

    @staticmethod
    def _hareket(sira: int, s: Satir) -> Hareket:
        e = _HAREKET.match(s.metin.strip())
        if not e:
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin.strip()[:40]}' (hareket satırı 'gg.aa.yy açıklama gg.aa.yy ±tutar' beklenir)")
        try:
            return Hareket(sira, _tarih(e.group(1)), _tarih(e.group(3)), e.group(2).strip(), "", _tutar(e.group(4)), None, _kaynak(s))
        except OkumaHatasi as hata:
            raise OkumaHatasi(hata.kod, f"sayfa {s.sayfa} satır {s.no}: {hata}") from None


CITI = CitiPdf()
