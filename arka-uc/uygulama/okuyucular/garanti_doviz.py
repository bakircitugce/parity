"""
Garanti BBVA döviz "Hesap Hareketi / Account Statement" PDF okuyucusu (T-34g) — hesap başına metinli PDF (banka çalışanından
istenir, portalden indirilir). Gerçek örnekler (4 hesap: CHF/USD/EUR/TL, dönem 03/08–06/08/2026; depoda değil): hepsi hareketsiz —
🔴 belgede hareket yoksa SATIR DA BAKİYE DE YOK: belge tek başına kapanış vermez. Bu durumda okuma açık hata verir ("belge bakiye
yazmıyor"), hesap açık kalır; politika (önceki günün kapanışı taşınsın mı) Tuğçe'nin cevabına bağlı (T-52 ile).

Satırlar (pypdf düz metin; sayfa altlığı üstte gelir): "Hesap Hareketi / Account Statement", "Hareket Detayları / Transaction Details",
"Müşteri Numarası / Customer Number : …", "Adı-Soyadı / Unvanı / … : …", "Şube Adı / Branch Name : …", "Hesap Numarası / Account
Number : … - …", "IBAN : TR.. .... (açık)", "Döviz Cinsi / Currency : CHF" (TL → TRY), "Tarih Aralığı / Date Interval : 03/08/2026 -
06/08/2026", tablo başlığı parçaları (Tarih / Date · Açıklama / Description · İşlem Tutarı / Transaction Amount · Bakiye / Balance ·
Dekont Numarası / Receipt Number; son satırı "Receipt Number"), hareket satırları, altlık (banka adresi).
- Hareket satırı "gg/aa/yyyy açıklama ±tutar bakiye dekont" 🔴 gerçek hareketli örnek yok: düzen başlık sütunlarından tahmin; tutar
  yazımı belgenin tek anlamlı değerlerinden (tr/en); bakiye zinciri denetlenir (ekstre.bakiye_zincirini_denetle); tanınmayan satır
  OKUNAMADI. Kapanış = son satırın bakiyesi, açılış = ilk satırın bakiyesi − tutarı.
- Tarih: dönem çok günlü (banka çalışanı seçer) → ekstre SON HAREKETİN gününe aittir (o bakiye o günden sonra değişmemiştir); aynı
  gün içindeki dönemde o gün. Kaynak: satır = sayfadaki satır, sütun = sayfa. Bankanın toplamları yok.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi, tutar_bicimi_sec, tutar_hucresi

AD, SURUM = "garanti_doviz_pdf", 1
BANKA = "Garanti BBVA"
_BASLIK = "hesap hareketi / account statement"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_PARA_BIRIMI = re.compile(r"doviz cinsi\s*/\s*currency\s*:\s*([a-z]{2,3})\b")
_DONEM = re.compile(r"date interval\s*:\s*(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})")
_TABLO_BASI = "receipt number"
_HAREKET = re.compile(r"^(\d{2}/\d{2}/\d{4})\s+(.*?)\s+(\S+)\s+(\S+)\s+(\S+)$")  # tarih, açıklama, ±tutar, bakiye, dekont
_TARIH = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_ALTLIK = ("t.garanti bankasi", "nispetiye mah", "besiktas levent", "mersis numarasi", "tel ", "tel:", "faks", "www.garantibbva")
_GURULTU = ("hesap hareketi / account statement", "hareket detaylari", "musteri numarasi", "adi-soyadi", "sube adi", "hesap numarasi",
            "iban", "doviz cinsi", "tarih araligi", "tarih /", "date", "aciklama /", "description", "islem tutari", "transaction amount",
            "bakiye /", "balance", "dekont numarasi", "receipt number")
_SAYFA = re.compile(r"^\d+ / \d+$")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05/08/2026)")


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], desen: re.Pattern[str], duz: bool = True) -> tuple[Satir, re.Match[str]] | None:
    for s in satirlar:
        e = desen.search(duz_yazi(s.metin) if duz else s.metin)
        if e:
            return s, e
    return None


class GarantiDovizPdf:
    ad = AD
    surum = SURUM
    duzen = False  # düz akış metni yeterli

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:60]]
        # başlık + IBAN satırı yeter: eksik satırlı belge yine tanınır ve eksiği açıkça söylenir (para birimi yok, başlık yok…)
        return any(d == _BASLIK for d in duzler) and _bul(satirlar[:60], _IBAN, duz=False) is not None

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = _bul(satirlar, _IBAN, duz=False)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN :' bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        pb_yeri = _bul(satirlar, _PARA_BIRIMI)
        if pb_yeri is None:
            raise OkumaHatasi("deger", "para birimi bulunamadı (beklenen 'Döviz Cinsi / Currency : USD')")
        try:
            para_birimi = para.para_birimi_kodu(pb_yeri[1].group(1))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        donem = _bul(satirlar, _DONEM)
        hareket_satirlari = self._hareket_satirlari(satirlar)
        if not hareket_satirlari:
            aralik = f" ({donem[1].group(1)} - {donem[1].group(2)})" if donem else ""
            # Kendi kodu (aciklama_uyari.OKUMA_HATASI): genel "deger" İngilizce ekranda nedeni kaybettiriyordu (T-96 kalanı, 30.09)
            raise OkumaHatasi("bakiye_yok", f"Garanti döviz ekstresi dönemde hareket olmadığından bakiye yazmıyor{aralik}: belge tek başına "
                                       "kapanış vermez; bakiye başka kaynaktan alınmalı")
        bicim = tutar_bicimi_sec([h for _, _, h in hareket_satirlari for h in h])
        hareketler: list[Hareket] = []
        for s, e, (tutar_yazisi, bakiye_yazisi) in hareket_satirlari:
            try:
                tutar, bakiye = tutar_hucresi(tutar_yazisi, bicim), tutar_hucresi(bakiye_yazisi, bicim)
            except OkumaHatasi as hata:
                raise OkumaHatasi(hata.kod, f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
            assert tutar is not None and bakiye is not None  # boş hücre yok: satır deseni iki tutar ister
            hareketler.append(Hareket(len(hareketler) + 1, _tarih(e.group(1)), None, e.group(2).strip(), e.group(5), tutar, bakiye, _kaynak(s)))
        bakiye_zincirini_denetle(hareketler)
        ilk, son = hareketler[0], hareketler[-1]
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=son.islem_tarihi, para_birimi=para_birimi,  # type: ignore[arg-type]
            acilis=ilk.bakiye - ilk.tutar, kapanis=son.bakiye, hareketler=tuple(hareketler),  # type: ignore[operator, arg-type]
            banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": son.kaynak, "para_birimi": _kaynak(pb_yeri[0]), "acilis": ilk.kaynak, "kapanis": son.kaynak},
        )]

    @staticmethod
    def _hareket_satirlari(satirlar: list[Satir]) -> list[tuple[Satir, re.Match[str], tuple[str, str]]]:
        """"Receipt Number" başlık satırından sonrası tablo bölgesi; altlık, sayfa numarası ve yinelenen başlık atlanır."""
        duzler = [duz_yazi(s.metin) for s in satirlar]
        try:
            basi = next(i for i, d in enumerate(duzler) if d == _TABLO_BASI)
        except StopIteration:
            raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı ('… Receipt Number')") from None
        sonuc = []
        for s, duz in zip(satirlar[basi + 1:], duzler[basi + 1:]):
            if duz.startswith(_ALTLIK) or duz.startswith(_GURULTU) or _SAYFA.match(duz):
                continue
            e = _HAREKET.match(s.metin.strip())
            if e:
                sonuc.append((s, e, (e.group(3), e.group(4))))
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin.strip()[:40]}' (hareket satırı 'gg/aa/yyyy açıklama ±tutar bakiye dekont' beklenir)")
        return sonuc


GARANTI_DOVIZ = GarantiDovizPdf()
