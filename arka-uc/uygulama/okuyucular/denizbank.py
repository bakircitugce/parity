"""
Denizbank hesap ekstresi (Inter-Vision portal çıktısı) PDF okuyucusu (T-115) — hesap başına metinli PDF (banka çalışanından istenir ya
da portalden indirilir). Gerçek örnekler (ay sonu seti 30.06, 31.07, 31.08, 30.09.2026; depoda değil): TL hesabı, çoğu hareketsiz.

Satırlar (pypdf düz metin): "Sayfa 1", şirket adı (iki satır; ikincisinin sonunda) "Tarih Aralığı: 31.08.2026 - 31.08.2026", adres satırları,
vergi no, "IBAN : TR46 9999 … (açık)", "TRY SABİT FAİZLİ" (para birimi + hesap türü), "01.09.2026 tarihi itibariyle kullanılabilir bakiye
2.345,89 TRY dır" (dönem sonundan sonraki günün sabahındaki bakiye = dönem sonu kapanışı), "31.08.2026 - 31.08.2026 tarih aralığı ile
filtreleme yapılmıştır", tablo başlığı parçaları ("TARİH VALÖR REF" · "NO" · "İŞLEM" · "TUTARI BAKİYEAÇIKLAMA"), hareket satırları,
altlık ("9/1/26, 10:19 AM Inter-Vision", "https://interfaceui.deniz.denizbank.com/…").
- Hareket satırı "gg.aa.yyyy gg.aa.yyyy ref ±tutar bakiye [açıklamanın başı]"; tarihle başlamayan sonraki satırlar açıklamanın
  devamıdır (sarma). Bakiye işlem sonrası bakiyedir; zincir açılıştan denetlenir. Hareketsiz belgede satır yoktur.
- Kapanış "kullanılabilir bakiye" cümlesinden; hareket varsa son satırın bakiyesiyle aynı olmalı (değilse OKUNAMADI). Açılış =
  ilk hareketin bakiyesi − tutarı; hareketsizse kapanış.
- Tarih: dönem ortak kural (ekstre.donem_cozumu): aynı gün → o gün; ay boyu (01.07 - 31.07) → dönemin son günü, dönem başı ekstrede.
  🔴 Gerçek 31.07 seti: dönem 01.07 - 03.08 (banka çalışanı seçmiş) → ekstre 03.08'e yazılır, 31.07 gününde "başka gün" olur; tahmin yok.
- Tutar yazımı Türkçe; İngilizce yazım OKUNAMADI. Bankanın toplamları yok. Kaynak: satır = sayfadaki satır, sütun = sayfa.
- Aynı portal yazılımını HSBC de kullanıyor (30.04 setindeki "p 2.pdf": altlıkta "HSBC A.Ş", dönem ve kapanış cümlesi yok): o belge
  bu okuyucuya girmez (uygun_mu dönem cümlesini ister); HSBC'nin Inter-Vision çıktısı için gerçek örnek birikince ayrı okuyucu.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "denizbank_pdf", 1
BANKA, BANKA_KODU = "Denizbank", "DENIZBANK"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_DONEM = re.compile(r"tarih araligi\s*:\s*(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4})")
_PARA_BIRIMI = re.compile(r"^([a-z]{2,3}) sabit faizli$")
_KAPANIS = re.compile(r"^(\d{2}\.\d{2}\.\d{4}) tarihi itibariyle kullanilabilir bakiye (\S+) ([a-z]{2,3}) ?dir$")
_TABLO_BASI = re.compile(r"^tutari bakiye ?aciklama$")
_HAREKET = re.compile(r"^(\d{2}\.\d{2}\.\d{4})\s+(\d{2}\.\d{2}\.\d{4})\s+(\S+)\s+([+-]?\d[\d.]*,\d{2})\s+([+-]?\d[\d.]*,\d{2})\s*(.*)$")
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_ALTLIK = ("inter-vision", "https://", "http://", "sayfa ", "denizbank", "tarih valor ref", "islem", "no", "tutari bakiye")
_ALTLIK_DESENI = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}, \d{1,2}:\d{2} [ap]m\b")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 31.08.2026)")


def _tutar(yazi: str) -> Decimal:
    try:
        return para.tutar_coz(yazi, "tr")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}' (Türkçe yazım beklenir: 1.234,56)") from None


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], desen: re.Pattern[str], duz: bool = True) -> tuple[Satir, re.Match[str]] | None:
    for s in satirlar:
        e = desen.search(duz_yazi(s.metin) if duz else s.metin)
        if e:
            return s, e
    return None


def _altlik_mi(duz: str) -> bool:
    return duz.startswith(_ALTLIK) or bool(_ALTLIK_DESENI.match(duz))


class DenizbankPdf:
    ad = AD
    surum = SURUM
    duzen = False  # düz akış metni yeterli

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        ust = satirlar[:40]
        return _bul(ust, _DONEM) is not None and _bul(ust, _KAPANIS) is not None and _bul(ust, _IBAN, duz=False) is not None

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = _bul(satirlar, _IBAN, duz=False)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN :' bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        donem = _bul(satirlar, _DONEM)
        if donem is None:
            raise OkumaHatasi("tarih", "'Tarih Aralığı: gg.aa.yyyy - gg.aa.yyyy' bulunamadı")
        kapanis_yeri = _bul(satirlar, _KAPANIS)
        if kapanis_yeri is None:
            raise OkumaHatasi("deger", "'… tarihi itibariyle kullanılabilir bakiye … TRY dır' cümlesi bulunamadı (kapanış yok)")
        kapanis = _tutar(kapanis_yeri[1].group(2))
        try:
            para_birimi = para.para_birimi_kodu(kapanis_yeri[1].group(3))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        turu = _bul(satirlar, _PARA_BIRIMI)
        if turu is not None:
            try:
                tur_pb = para.para_birimi_kodu(turu[1].group(1))
            except para.TutarHatasi:
                tur_pb = ""
            if tur_pb and tur_pb != para_birimi:
                raise OkumaHatasi("deger", f"para birimi çelişiyor: hesap türü {tur_pb}, kullanılabilir bakiye {para_birimi}")
        hareketler = self._hareketler(satirlar)
        if hareketler:
            acilis = hareketler[0].bakiye - hareketler[0].tutar  # type: ignore[operator]  # bakiye zorunlu (satır deseni)
            bakiye_zincirini_denetle(hareketler, acilis)
            if hareketler[-1].bakiye != kapanis:
                raise OkumaHatasi("deger", f"'kullanılabilir bakiye {para.duz_yaz(kapanis)}' ile tablonun son bakiyesi "
                                           f"{para.duz_yaz(hareketler[-1].bakiye)} çelişiyor")  # type: ignore[arg-type]
            acilis_kaynak = hareketler[0].kaynak
        else:
            acilis, acilis_kaynak = kapanis, _kaynak(kapanis_yeri[0])  # dönemde hareket yok: açılış = kapanış
        tarih, donem_basi = donem_cozumu(_tarih(donem[1].group(1)), _tarih(donem[1].group(2)))
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(donem[0]), "para_birimi": _kaynak(kapanis_yeri[0]),
                       "acilis": acilis_kaynak, "kapanis": _kaynak(kapanis_yeri[0])},
            banka_kodu=BANKA_KODU, donem_basi=donem_basi,
        )]

    @staticmethod
    def _hareketler(satirlar: list[Satir]) -> list[Hareket]:
        """Tablo başlığından ("TUTARI BAKİYE AÇIKLAMA") sonrası tablo bölgesi; altlık ve sayfa başı atlanır. Tarihle başlayan satır
        hareket, tarihle başlamayan satır bir önceki hareketin açıklamasının devamı; hareket yokken gelen tanınmayan satır OKUNAMADI."""
        duzler = [duz_yazi(s.metin) for s in satirlar]
        basi = next((i for i, d in enumerate(duzler) if _TABLO_BASI.match(d)), None)
        if basi is None:
            return []
        hareketler: list[Hareket] = []
        for s, duz in zip(satirlar[basi + 1:], duzler[basi + 1:]):
            if _altlik_mi(duz) or _IBAN.search(s.metin) or _PARA_BIRIMI.match(duz) or _KAPANIS.match(duz) or _DONEM.search(duz):
                continue  # sayfa altlığı ya da sonraki sayfanın başlık bloğu
            e = _HAREKET.match(s.metin.strip())
            if e:
                try:
                    hareketler.append(Hareket(len(hareketler) + 1, _tarih(e.group(1)), _tarih(e.group(2)), e.group(6).strip(), e.group(3),
                                              _tutar(e.group(4)), _tutar(e.group(5)), _kaynak(s)))
                except OkumaHatasi as hata:
                    raise OkumaHatasi(hata.kod, f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
                continue
            if hareketler:
                son = hareketler[-1]
                hareketler[-1] = Hareket(son.sira, son.islem_tarihi, son.valor_tarihi, f"{son.aciklama} {s.metin.strip()}".strip(), son.referans,
                                         son.tutar, son.bakiye, son.kaynak)
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin.strip()[:40]}' (hareket satırı 'gg.aa.yyyy gg.aa.yyyy ref ±tutar bakiye açıklama' beklenir)")
        return hareketler


DENIZBANK = DenizbankPdf()
