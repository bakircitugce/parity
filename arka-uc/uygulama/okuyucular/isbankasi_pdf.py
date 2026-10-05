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
- Hareketsiz belge ("hareket bulunmamaktadır"): açılış = kapanış.
- Hareketli belge (T-153; gerçek örnekler 31.01.2026 ay sonu setinde: 3 ve 7 sayfa, 111 ve 311 hareket): tablo başlığı "Tarih/Saat
  Kanal/Şube İşlem Tutarı* Bakiye" (her sayfada tekrarlanır), PMPS'nin TL hesaplarında ardından "Ek Hesap Bakiyesi" sütunu, sonra
  İşlem · İşlem Tipi · Açıklama; 2. şirketin döviz hesabında Ek Hesap sütunu yok. Sütun sayısı başlıktan seçilir (tahmin yok). Hareket
  satırı "01/01/2026-14:30:08 Şube:1234 -1.234,56 5.000,00 0,00 EF EFT …": tarih/saat · kanal · işlemin işaretli tutarı (− çıkış)
  · işlem sonrası bakiye · (ek hesap bakiyesi) · işlem kodu · tipi ve açıklamanın başı; açıklama sonraki satırlarda sürer (sayfa başı
  ve sonu yazıları alınmaz). Kalıba uymayan hareket satırı OKUNAMADI (satırı söylenir).
  Banka tabloyu YENİDEN ESKİYE yazar: ilk hareketin anı sonuncudan yeniyse tablo çevrilir (İş Bankası Excel'iyle aynı kural, T-151);
  bakiye zinciri her satırda tutmalı (ekstre.bakiye_zincirini_denetle) — tutmazsa OKUNAMADI. Açılış = en eski hareketin bakiyesi −
  tutarı. Kapanış yine "Mevcut Bakiye": en yeni hareketin bakiyesiyle aynı olmalı (doğrulamada "açılış + hareketler = kapanış").
  Mevcut Bakiye belgenin DÜZENLENDİĞİ anın bakiyesidir ("Belge Düzenleme Tarihi"): belge dönem bittikten sonra düzenlendiyse ve ikisi
  ayrışıyorsa dönemin kapanışı en yeni hareketin bakiyesidir (ekstre.donem_sonrasi_kapanis; 🔴 gerçek 04.03.2026 Excel özeti). Dönem
  içinde düzenlenmiş belgede ayrışma açıklanamaz: belge insana düşer.
- Tanıma (T-153): başlık ve "Mevcut Bakiye" ilk 60 satırda, banka adı belgenin HERHANGİ bir yerinde — çok sayfalı belgede banka
  adı yalnız son sayfanın altındadır. 🔴 31.01.2026: iki hareketli belge "tanınmadı" kalıyordu (banka adı 370. satırdaydı).
- Kaynak: satır = sayfadaki satır, sütun = sayfa. Banka ipucu ISBANKASI.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu, donem_sonrasi_kapanis
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "isbankasi_hesap_ozeti_pdf", 1
BANKA, BANKA_KODU = "Türkiye İş Bankası", "ISBANKASI"
_BASLIK = "hesap ozeti"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_BAKIYE = re.compile(r"^mevcut bakiye\s*:\s*(\S+)\s+([a-z]{2,3})$")
_DONEM = re.compile(r"tarih araligi\s*:\s*(\d{2}\.\d{2}\.\d{4}) \d{2}:\d{2}\s*-\s*(\d{2}\.\d{2}\.\d{4}) (\d{2}):(\d{2})")
_DUZENLEME = re.compile(r"belge duzenleme tarihi\s*:\s*(\d{2})\.(\d{2})\.(\d{4})\D+(\d{2}):(\d{2})(?::(\d{2}))?")
_HAREKETSIZ = "hareket bulunmamaktadir"
_BANKA = "turkiye is bankasi"
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_TABLO_BASI = "tarih/saat kanal/sube islem tutari* bakiye"
_AN = re.compile(r"^(\d{2})/(\d{2})/(\d{4})-(\d{2}):(\d{2}):(\d{2})\s+(.*)$")
_TUTAR = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
_HAREKET = {  # ek hesap sütunu var mı → hareket satırının kalıbı (tarih/saatten sonrası)
    True: re.compile(rf"^(?P<kanal>.+?)\s+(?P<tutar>{_TUTAR})\s+(?P<bakiye>{_TUTAR})\s+{_TUTAR}\s+(?P<kod>\S+)\s*(?P<aciklama>.*)$"),
    False: re.compile(rf"^(?P<kanal>.+?)\s+(?P<tutar>{_TUTAR})\s+(?P<bakiye>{_TUTAR})\s+(?P<kod>\S+)\s*(?P<aciklama>.*)$"),
}
_SAYFA = re.compile(r"^sayfa \d+ / \d+$")
_AN_ICINDE = re.compile(r"\d{2}/\d{2}/\d{4}-\d{2}:\d{2}:\d{2}")
_SAYFA_YAZILARI = ("(*) cekilen tutar", "bu hesap ozeti", "turkiye is bankasi as |", "islem saatleri", "bakiyesi islem", _TABLO_BASI)


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 31.05.2026)")


def _duzenleme_ani(satirlar: list[Satir]) -> datetime | None:
    """"Belge Düzenleme Tarihi: 01.06.2026 - 14:29:10"; yoksa ya da okunamazsa None (kural uygulanmaz)."""
    yer = _bul(satirlar, _DUZENLEME)
    if yer is None:
        return None
    e = yer[1]
    try:
        return datetime(int(e.group(3)), int(e.group(2)), int(e.group(1)), int(e.group(4)), int(e.group(5)), int(e.group(6) or 0))
    except ValueError:
        return None


def _donem_bitisi(e: re.Match[str]) -> datetime | None:
    try:
        son = _tarih(e.group(2))
    except OkumaHatasi:
        return None
    return datetime(son.year, son.month, son.day, int(e.group(3)), int(e.group(4)), 59)


def _yapisik_hareket_mi(metin: str, desen: re.Pattern[str]) -> bool:
    """Satırın ortasında tam bir hareket (tarih/saat · kanal · tutar · bakiye …) var mı — başlığa ya da başka yazıya yapışmış hareket. Açıklamada
    ya da dipnotta yalnız tarih/saat geçmesi hareket sayılmaz (T-170 ikinci doğrulama)."""
    for konum in _AN_ICINDE.finditer(metin):
        e = _AN.match(metin[konum.start():])
        if e is not None and desen.match(e.group(7)):
            return True
    return False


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
        # banka adı belgenin herhangi bir yerinde: çok sayfalı (hareketli) belgede yalnız son sayfanın altında (T-153)
        return (any(d == _BASLIK for d in duzler) and any(_BAKIYE.match(d) for d in duzler)
                and any(_BANKA in duz_yazi(s.metin) for s in satirlar))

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
        hareketsiz = any(_HAREKETSIZ in duz_yazi(s.metin) for s in satirlar)
        hareketler = [] if hareketsiz else _hareketler(satirlar)
        acilis = kapanis if hareketsiz else hareketler[0].bakiye - hareketler[0].tutar  # type: ignore[operator]  # bakiye zorunlu
        kapanis_yeri = _kaynak(bakiye_yeri[0])
        son = donem_sonrasi_kapanis(kapanis, hareketler, _duzenleme_ani(satirlar), _donem_bitisi(donem[1]))
        if son is not None:  # belge dönemden sonra düzenlenmiş, Mevcut Bakiye sonraki hareketleri de içeriyor
            kapanis, kapanis_yeri = son.bakiye, son.kaynak  # type: ignore[assignment]  # bakiye zorunlu
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(donem[0]), "para_birimi": _kaynak(bakiye_yeri[0]),
                       "acilis": hareketler[0].kaynak if hareketler else _kaynak(bakiye_yeri[0]), "kapanis": kapanis_yeri},
            banka_kodu=BANKA_KODU, donem_basi=donem_basi,
        )]


def _sayfa_yazisi_mi(duz: str) -> bool:
    """Hareket açıklaması olmayan, her sayfada tekrarlanan başlık / dipnot satırı."""
    return duz == "ek hesap" or duz.startswith(_SAYFA_YAZILARI) or bool(_SAYFA.fullmatch(duz))


def _hareketler(satirlar: list[Satir]) -> list[Hareket]:
    """Hareketli belgenin hareketleri, en eski önde, bakiye zinciri denetlenmiş (bkz. dosya başı)."""
    bas = next((k for k, s in enumerate(satirlar) if duz_yazi(s.metin).startswith(_TABLO_BASI)), None)
    if bas is None:
        raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı (Tarih/Saat · Kanal/Şube · İşlem Tutarı* · Bakiye) ve belge "
                                    "hareketsiz demiyor")
    ek_hesap = "ek hesap" in duz_yazi(satirlar[bas].metin) or any(duz_yazi(s.metin) == "ek hesap" for s in satirlar[bas + 1:bas + 3])
    desen = _HAREKET[ek_hesap]
    hareketler: list[Hareket] = []
    anlar: list[datetime] = []
    for s in satirlar[bas:]:  # başlığın kendisi de: tek satırlık başlığa yapışan hareket (ek hesapsız düzen)
        e = _AN.match(s.metin)
        if e is None:
            if _yapisik_hareket_mi(s.metin, desen):  # hareket satırın başında değil (başlığa yapışmış, düzen kaymış): sessizce düşmesin
                raise OkumaHatasi("deger", f"{s.sayfa}. sayfa {s.no}. satırda tarih/saatli bir hareket tablonun düzenine uymuyor", s.no)
            if hareketler and not _sayfa_yazisi_mi(duz_yazi(s.metin)):  # açıklamanın devamı
                hareketler[-1] = replace(hareketler[-1], aciklama=f"{hareketler[-1].aciklama} {s.metin}".strip())
            continue
        g = desen.match(e.group(7))
        if g is None:
            raise OkumaHatasi("deger", f"{s.sayfa}. sayfa {s.no}. satırdaki hareket okunamadı (beklenen: tarih/saat · kanal · tutar · bakiye"
                                       f"{' · ek hesap bakiyesi' if ek_hesap else ''} · işlem)", s.no)
        try:
            an = datetime(int(e.group(3)), int(e.group(2)), int(e.group(1)), int(e.group(4)), int(e.group(5)), int(e.group(6)))
            tutar, bakiye = para.tutar_coz(g["tutar"], "tr"), para.tutar_coz(g["bakiye"], "tr")
        except ValueError:
            raise OkumaHatasi("tarih", f"{s.sayfa}. sayfa {s.no}. satırdaki hareketin tarihi okunamadı", s.no) from None
        except para.TutarHatasi as hata:
            raise OkumaHatasi("tutar", f"{s.sayfa}. sayfa {s.no}. satırdaki hareket: {hata}", s.no) from None
        hareketler.append(Hareket(len(hareketler) + 1, an.date(), None, f"{g['kod']} {g['aciklama']}".strip(), "", tutar, bakiye,
                                  Kaynak(s.no, s.sayfa)))
        anlar.append(an)
    if not hareketler:
        raise OkumaHatasi("deger", "hareket tablosu boş ama belge hareketsiz demiyor")
    if len(hareketler) > 1 and anlar[0] > anlar[-1]:  # yeniden eskiye yazılmış (T-153; Excel'de de böyle, T-151)
        hareketler = [replace(h, sira=k) for k, h in enumerate(reversed(hareketler), start=1)]
    bakiye_zincirini_denetle(hareketler)
    return hareketler


ISBANKASI_PDF = IsBankasiHesapOzetiPdf()
