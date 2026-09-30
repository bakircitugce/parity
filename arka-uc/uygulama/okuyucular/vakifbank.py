"""
VakıfBank "Hesap Hareketleri" PDF okuyucusu (T-34f) — hesap başına metinli PDF (e-posta eki). Gerçek örnek (05.08.2026, TL; depoda
değil): hareketsiz gün ("Hareket Bulunamadı."). Test fikstürü aynı düzeni ASCII harflerle yazar (testler/ornekler/pdf).

Satırlar (pypdf düz metin; sayfa altlığı üstte gelebilir): "Hesap Hareketleri", müşteri adı, "Hesap No: …", belge zamanı
"05.08.2026 18:05", "Sf. 1 / 1", ardından ikişer etiketli satırlar: "VB Müş. No : … Bakiye : 1.456,78 TL", "TCKN/VKN : Ek Hesap
Limiti : 0,00 TL", "IBAN : TR.. .... Tarih Aralığı : 05.08.2026 - 05.08.2026", "Şube : … Ortak Hesap : Hayır", "Hesap Türü : VADESİZ TL
Rumuz : …"; sonra hareket tablosu ya da "Hareket Bulunamadı."; altlıkta "***Dekont yerine kullanılamaz…", "www.vakifbank.com.tr".
- Kapanış ve para birimi "Bakiye : 1.456,78 TL" (TL → TRY); "Hesap Türü : VADESİZ TL" para birimini doğrular, çelişirse OKUNAMADI.
- Tarih "Tarih Aralığı" döneminden: aynı gün ya da ertesi güne uzanan dönem → başladığı gün (İş Bankası / Garanti kuralı); başka çok
  günlük dönem OKUNAMADI. Belge zamanı (üstteki "05.08.2026 18:05") tarih kararına girmez.
- Belgede açılış etiketi yoktur: hareketsiz günde açılış = kapanış; hareketli günde açılış = ilk hareketin bakiyesi − tutarı, bakiye
  zinciri denetlenir (ekstre.bakiye_zincirini_denetle). Hareket tablosu (gerçek 04.08.2026 örneği, T-52): başlık "TARİH SAAT İŞLEM NO
  MİKTAR BAKİYE İŞLEM ADI", satır "gg.aa.yyyy SS:DD işlemno ±miktar bakiye işlem adı", ardından açıklamanın devam satırları (tarihle
  başlamaz, tutar çifti taşımaz; öncekine eklenir). Tutar çifti taşıyan ama tarihle başlamayan satır (toplam gibi) OKUNAMADI.
- Tutar yazımı Türkçe; İngilizce yazım OKUNAMADI. Bankanın toplamları yok. Kaynak: satır = sayfadaki satır, sütun = sayfa.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_gunu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "vakifbank_pdf", 1
BANKA = "VakıfBank"
_BASLIK = "hesap hareketleri"
_MUSTERI_NO = "vb mus. no"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_DONEM = re.compile(r"tarih araligi\s*:\s*(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4})")
_BAKIYE = re.compile(r"\bbakiye\s*:\s*(\S+)\s+([a-z]{2,3})\b")
_HESAP_TURU = re.compile(r"hesap turu\s*:\s*\S+\s+([a-z]{2,3})\b")
_HAREKETSIZ = "hareket bulunamadi"
_HAREKET = re.compile(r"^(\d{2}\.\d{2}\.\d{4})\s+(\d{2}:\d{2})\s+(\S+)\s+(\S+)\s+(\S+)\s*(.*)$")  # tarih saat işlemno miktar bakiye işlem adı
_TUTAR_CIFTI = re.compile(r"[+-]?\d{1,3}(?:\.\d{3})*,\d{2}\s+[+-]?\d{1,3}(?:\.\d{3})*,\d{2}(?:\s|$)")
_TABLO_BASLIGI = "tarih saat islem no miktar bakiye"
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_ALTLIK = ("***dekont yerine", "www.vakifbank", "turkiye vakiflar bankasi", "finanskent", "sf. ")
_GURULTU = ("hesap hareketleri", "hesap no:", "vb mus. no", "tckn/vkn", "iban", "sube", "hesap turu")
_ZAMAN = re.compile(r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05.08.2026)")


def _tutar(yazi: str) -> Decimal:
    try:
        return para.tutar_coz(yazi, "tr")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}' (Türkçe yazım beklenir: 1.456,78)") from None


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], desen: re.Pattern[str], duz: bool = True) -> tuple[Satir, re.Match[str]] | None:
    for s in satirlar:
        e = desen.search(duz_yazi(s.metin) if duz else s.metin)
        if e:
            return s, e
    return None


def _donem_gunu(e: re.Match[str]) -> date:
    gun = donem_gunu(_tarih(e.group(1)), _tarih(e.group(2)))  # ertesi güne ya da hafta sonuna uzanan dönem başladığı güne (T-52)
    if gun is None:
        raise OkumaHatasi("tarih", f"dönem birden çok günü kapsıyor ({e.group(1)} - {e.group(2)}); ekstrenin hangi güne ait olduğu tahmin edilmez")
    return gun


def _para_birimi(yazi: str) -> str:
    try:
        return para.para_birimi_kodu(yazi)
    except para.TutarHatasi as hata:
        raise OkumaHatasi("deger", str(hata)) from None


class VakifBankPdf:
    ad = AD
    surum = SURUM
    duzen = False  # düz akış metni yeterli

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:60]]
        return any(d.startswith(_BASLIK) for d in duzler) and any(_MUSTERI_NO in d for d in duzler) and _bul(satirlar[:60], _IBAN, duz=False) is not None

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
            raise OkumaHatasi("tarih", "'Tarih Aralığı' bulunamadı (beklenen 'Tarih Aralığı : 05.08.2026 - 05.08.2026')")
        bakiye_yeri = _bul(satirlar, _BAKIYE)
        if bakiye_yeri is None:
            raise OkumaHatasi("deger", "'Bakiye : … TL' bulunamadı")
        kapanis, para_birimi = _tutar(bakiye_yeri[1].group(1)), _para_birimi(bakiye_yeri[1].group(2))
        turu = _bul(satirlar, _HESAP_TURU)
        if turu is not None and _para_birimi(turu[1].group(1)) != para_birimi:
            raise OkumaHatasi("deger", f"para birimi çelişiyor: 'Bakiye' {para_birimi}, 'Hesap Türü' {_para_birimi(turu[1].group(1))}")
        hareketler, hareketsiz = self._hareketler(satirlar)
        if hareketsiz and hareketler:
            raise OkumaHatasi("deger", "belge hem 'Hareket Bulunamadı' diyor hem hareket satırı taşıyor")
        if not hareketsiz and not hareketler:
            raise OkumaHatasi("deger", "hareket tablosu da 'Hareket Bulunamadı' satırı da yok")
        bakiye_zincirini_denetle(hareketler)
        kaynaklar = {"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(donem[0]), "para_birimi": _kaynak(bakiye_yeri[0]), "kapanis": _kaynak(bakiye_yeri[0])}
        if hareketler:
            acilis = hareketler[0].bakiye - hareketler[0].tutar  # type: ignore[operator]  # bakiye zorunlu (zincir denetimi)
            kaynaklar["acilis"] = Kaynak(hareketler[0].kaynak.satir, hareketler[0].kaynak.sutun)
        else:
            acilis = kapanis  # dönemde hareket yok: belge açılışın kapanışa eşit olduğunu söyler
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=_donem_gunu(donem[1]), para_birimi=para_birimi, acilis=acilis,
            kapanis=kapanis, hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None, kaynaklar=kaynaklar,
        )]

    @staticmethod
    def _hareketler(satirlar: list[Satir]) -> tuple[list[Hareket], bool]:
        """"Hesap Türü" satırından sonrası tablo bölgesi; altlık ya da belge sonu bitirir. (hareketler, hareketsiz mi)."""
        duzler = [duz_yazi(s.metin) for s in satirlar]
        try:
            basi = next(i for i, d in enumerate(duzler) if d.startswith("hesap turu"))
        except StopIteration:
            raise OkumaHatasi("baslik", "'Hesap Türü' satırı bulunamadı (hareket tablosu bundan sonra başlar)") from None
        hareketler: list[Hareket] = []
        hareketsiz = False
        for s, duz in zip(satirlar[basi + 1:], duzler[basi + 1:]):
            if duz.startswith(_ALTLIK):
                break
            if duz.startswith(_HAREKETSIZ):
                hareketsiz = True
                continue
            if duz.startswith(_GURULTU) or _ZAMAN.match(duz) or duz.startswith(_TABLO_BASLIGI):  # sayfa başı yinelenir; tablo başlığı
                continue
            e = _HAREKET.match(s.metin)
            if e:
                hareketler.append(Hareket(len(hareketler) + 1, _tarih(e.group(1)), None, e.group(6).strip(), e.group(3),
                                          _tutar(e.group(4)), _tutar(e.group(5)), _kaynak(s)))
                continue
            if hareketler and not _TUTAR_CIFTI.search(s.metin):  # açıklamanın devam satırı (vergi tahsilatı ayrıntısı gibi)
                son = hareketler[-1]
                hareketler[-1] = Hareket(son.sira, son.islem_tarihi, son.valor_tarihi, f"{son.aciklama} {s.metin.strip()}".strip(), son.referans,
                                         son.tutar, son.bakiye, son.kaynak)
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin[:40]}' (hareket satırı 'gg.aa.yyyy SS:DD işlemno ±miktar bakiye işlem adı' beklenir)")
        return hareketler, hareketsiz


VAKIFBANK = VakifBankPdf()
