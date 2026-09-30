"""
Yapı Kredi "GÜNLÜK HESAP BİLDİRİM CETVELİ / DAILY STATEMENT" PDF okuyucusu (T-34e) — hesap başına metinli PDF (bankanın günlük
e-postası ya da banka çalışanından istenen). Gerçek örnekler (05.08.2026, TL/USD/EUR; depoda değil, gercek-akis.md): üçü de
hareketsiz gün. Test fikstürü aynı düzeni ASCII harflerle yazar (testler/ornekler/pdf).

Satırlar (pypdf düz metin): "Hesap Numarası / Account Number : 12345678 USD" (para birimi hesap numarasının ardında; TL → TRY),
"IBAN : TR…" (açık), "Düzenleme Tarihi/Date : 05/08/2026", "05/08/2026 tarih 16:46 itibari ile bakiye ve hareket bilgileriniz
aşağıda özetlenmiştir." (belgenin anı), "Açılış Bakiyesi / Opening Balance +0,00" (tutar etikete bitişik olabilir), hareket
tablosunun başlığı (İşlem Tarihi · Valör Tarihi · İşlem Açıklaması / Reference · İşlem Tutarı · Bakiye · Dekont Numarası; son
satırı "Receipt Number"), hareket satırları ya da "Hesabınız bir önceki gönderinizden itibaren hareket görmemiştir. +0,00 +0,00",
"Kapanış Bakiyesi / Closing Balance +1.234,56", sayfa altlığı (banka adresi).
- Tarih: "… tarih HH:MM itibari ile" cümlesindeki gün (belgenin anı); yoksa "Düzenleme Tarihi". Sabah 08:01'de gelen günlük belge o
  günün başındaki bakiyeyi taşır: hareketsiz günde gün sonuyla aynıdır, hareketli günde fark çıkar ve nedeniyle görünür (Tuğçe'ye
  sorulacak: hangi belge hangi günün bakiyesi sayılıyor).
- Açılış ve kapanış bankanın yazdığı etiketlerden. Hareket satırı "dd/mm/yyyy dd/mm/yyyy açıklama ±tutar ±bakiye dekont"; tarihle
  başlamayan ve tutar içermeyen satır bir önceki hareketin açıklamasının devamıdır (sarma); tablo bölgesinde tanınmayan başka satır
  OKUNAMADI (sessiz atlama yok). Bakiye zinciri açılıştan başlayarak her satırda denetlenir (ekstre.bakiye_zincirini_denetle).
  "hareket görmemiştir" satırı hareketsiz gün demektir; yanındaki iki toplam sıfır olmalı, hareket satırıyla birlikte olamaz.
- Tutar yazımı Türkçe, işaretli (+0,00 / -250,50); İngilizce yazım OKUNAMADI. Bankanın borç/alacak toplamı belgede yok.
- Kaynak: satır = sayfadaki satır, sütun = sayfa numarası (pdf_metin).
🔴 Gerçek örneklerin üçü de hareketsiz: hareket satırı düzeni başlık kolonlarından çıkarıldı; gerçek hareketli örnek gelince
doğrulanır (kapanış notu "Açık"). Tanımadığı satırda devam etmez, belge OKUNAMADI olur — sessiz yanlış okuma yerine açık hata.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "yapikredi_pdf", 1
BANKA = "Yapı Kredi"
_BASLIK = "gunluk hesap bildirim cetveli"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\s?\d{2}[A-Z0-9 ]{11,40})")
_PARA_BIRIMI = re.compile(r"account number\s*:\s*\d+\s+([a-z]{2,3})\b")  # düz yazı üzerinde
_ITIBARI = re.compile(r"(\d{2}/\d{2}/\d{4}) tarih (\d{2}):(\d{2}) itibari")
_DUZENLEME = re.compile(r"duzenleme tarihi\s*/\s*date\s*:\s*(\d{2}/\d{2}/\d{4})")
# Tutar hücresi bütün bir sözcüktür (boşluğa kadar); yazımını para.tutar_coz denetler — "+1,000.00" gibi İngilizce yazım
# "+1,00" diye yarım okunmaz, açık hata olur
_ACILIS = re.compile(r"opening balance\s*(\S+)")
_KAPANIS = re.compile(r"closing balance\s*(\S+)")
_HAREKET = re.compile(r"^(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})\s+(.*?)\s*(\S+)\s+(\S+)\s+(\S+)$")  # … açıklama ±tutar ±bakiye dekont
_HAREKETSIZ = re.compile(r"hareket gormemistir\.?\s*(\S+)\s+(\S+)")
_TUTAR_VAR = re.compile(r"[+-]?\d[\d.]*,\d{2}")
_TARIH = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_TABLO_BASI, _TABLO_SONU = "receipt number", "kapanis bakiyesi"
# Tablo bölgesinde hareket olmayan bilinen satırlar: başlık kırıntıları (tam satır) ve sayfa başı/altı (önek)
_GURULTU_TAM = {"date", "amount", "bakiye", "balance", "islem tarihi", "valor tarihi", "dekont numarasi", "receipt number",
                "acilis bakiyesi", "ozetlenmistir.", "ozetlenmistir", "/ daily statement", "musteri ve hesap bilgileri",
                "hesap ozeti bilgileri"}
_GURULTU_ONEK = ("yapi ve kredi bankasi", "www.yapikredi", "ticaret sicil", "mersis no", "isletmenin merkezi", "d blok", "tel:",
                 "faks:", "sayin / ms.mr", "gunluk hesap bildirim", "sube kodu", "musteri numarasi", "hesap numarasi", "iban",
                 "duzenleme tarihi", "v.date", "opening balance")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05/08/2026)")


def _tutar(yazi: str) -> Decimal:
    try:
        return para.tutar_coz(yazi, "tr")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}' (Türkçe yazım beklenir: +1.234,56)") from None


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], desen: re.Pattern[str], duz: bool = True) -> tuple[Satir, re.Match[str]] | None:
    for s in satirlar:
        e = desen.search(duz_yazi(s.metin) if duz else s.metin)
        if e:
            return s, e
    return None


def _gurultu_mu(duz: str) -> bool:
    return duz in _GURULTU_TAM or duz.startswith(_GURULTU_ONEK) or "itibari ile" in duz


class YapiKrediPdf:
    ad = AD
    surum = SURUM
    duzen = False  # düz akış metni yeterli

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:80]]
        return any(_BASLIK in d for d in duzler) and any(_KAPANIS.search(d) for d in duzler) and _bul(satirlar[:80], _IBAN, duz=False) is not None

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = _bul(satirlar, _IBAN, duz=False)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN :' satırı bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        pb_yeri = _bul(satirlar, _PARA_BIRIMI)
        if pb_yeri is None:
            raise OkumaHatasi("deger", "para birimi bulunamadı (beklenen 'Hesap Numarası / Account Number : 12345678 USD')")
        try:
            para_birimi = para.para_birimi_kodu(pb_yeri[1].group(1))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        tarih_yeri = _bul(satirlar, _ITIBARI) or _bul(satirlar, _DUZENLEME)
        if tarih_yeri is None:
            raise OkumaHatasi("tarih", "belgenin tarihi bulunamadı (beklenen '05/08/2026 tarih 16:46 itibari ile' ya da 'Düzenleme Tarihi/Date : 05/08/2026')")
        tarih = _tarih(tarih_yeri[1].group(1))
        acilis_yeri, kapanis_yeri = _bul(satirlar, _ACILIS), _bul(satirlar, _KAPANIS)
        if acilis_yeri is None:
            raise OkumaHatasi("deger", "'Opening Balance' bulunamadı")
        if kapanis_yeri is None:
            raise OkumaHatasi("deger", "'Closing Balance' bulunamadı")
        acilis, kapanis = _tutar(acilis_yeri[1].group(1)), _tutar(kapanis_yeri[1].group(1))
        hareketler, hareketsiz = self._hareketler(satirlar)
        if hareketsiz and hareketler:
            raise OkumaHatasi("deger", "belge hem 'hareket görmemiştir' diyor hem hareket satırı taşıyor")
        bakiye_zincirini_denetle(hareketler, acilis)
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(tarih_yeri[0]), "para_birimi": _kaynak(pb_yeri[0]),
                       "acilis": _kaynak(acilis_yeri[0]), "kapanis": _kaynak(kapanis_yeri[0])},
        )]

    @staticmethod
    def _hareketler(satirlar: list[Satir]) -> tuple[list[Hareket], bool]:
        """Tablo bölgesi: "Receipt Number" başlık satırından "Kapanış Bakiyesi"ne kadar. (hareketler, hareketsiz mi)."""
        duzler = [duz_yazi(s.metin) for s in satirlar]
        try:
            basi = next(i for i, d in enumerate(duzler) if d == _TABLO_BASI)
            sonu = next(i for i in range(basi + 1, len(duzler)) if duzler[i].startswith(_TABLO_SONU))
        except StopIteration:
            raise OkumaHatasi("baslik", "hareket tablosu bulunamadı (başlık 'Receipt Number' … 'Kapanış Bakiyesi')") from None
        hareketler: list[Hareket] = []
        hareketsiz = False
        for s, duz in zip(satirlar[basi + 1:sonu], duzler[basi + 1:sonu]):
            hs = _HAREKETSIZ.search(duz)
            if hs:
                if _tutar(hs.group(1)) != 0 or _tutar(hs.group(2)) != 0:
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: 'hareket görmemiştir' ama toplamlar sıfır değil")
                hareketsiz = True
                continue
            e = _HAREKET.match(s.metin)
            if e:
                hareketler.append(Hareket(len(hareketler) + 1, _tarih(e.group(1)), _tarih(e.group(2)), e.group(3).strip(), e.group(6),
                                          _tutar(e.group(4)), _tutar(e.group(5)), _kaynak(s)))
                continue
            if _gurultu_mu(duz) or duz == _TABLO_BASI:
                continue
            if hareketler and not _TUTAR_VAR.search(s.metin) and not _TARIH.match(s.metin[:10]):  # sarılmış açıklama satırı
                son = hareketler[-1]
                hareketler[-1] = replace(son, aciklama=f"{son.aciklama} {s.metin}".strip())
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin[:40]}' (hareket satırı 'gg/aa/yyyy gg/aa/yyyy açıklama ±tutar ±bakiye dekont' beklenir)")
        return hareketler, hareketsiz


YAPIKREDI = YapiKrediPdf()
