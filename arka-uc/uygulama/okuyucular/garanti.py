"""
Garanti BBVA e-posta gövdesi okuyucusu (T-34d) — banka TL hesabının günlük hareketlerini e-postanın GÖVDESİNDE HTML tablo olarak
gönderir, ek yoktur. E-posta okuyucusu gövdeyi sekmeli metne çevirir (eposta.py), e-posta alma gövdeyi "<konu> (gövde).txt"
belgesi yapar (T-31); bu okuyucu o belgeyi okur. Maskeli gerçek örnek: testler/ornekler/eposta/garanti_govde.msg.

Satırlar (sekmeyle bölünmüş hücreler): "05.08.2026 - 06.08.2026 tarihleri arasinda, … Subesi'ndeki Vadesiz TL hesabinizdan gerçeklesen
islemleri …", "Hesap No: 00999 - ****999", "IBAN: TR01 9999 9000 000* **** ***1 01", başlık "Tarih · Açiklama · Etiket · Tutar ·
Bakiye · Dekont Numarasi", hareket satırları (Türkçe tutar yazımı, işlem sonrası bakiye), ardından boş satır ve dipnotlar.
- IBAN maskelidir (yıldızlı): `iban` boş kalır, maskeli yazım (boşluksuz) `hesap_no`da taşınır; hesaba bağlama eslesme.maskeli_desen
  ile (T-48). Maskesiz gelirse sağlaması denetlenir ve `iban` dolar.
- Para birimi "Vadesiz TL hesabınızdan" cümlesinden ("TL" → TRY, para.para_birimi_kodu). Tarih dönem cümlesinden: "05.08.2026 -
  06.08.2026" → dönemin BAŞLADIĞI gün (İş Bankası ile aynı kural: aynı gün ya da ertesi güne uzanan dönem; başka çok günlük dönem
  OKUNAMADI, hangi güne ait olduğu tahmin edilmez).
- Belgede açılış/kapanış etiketi yoktur: kapanış = son hareketin bakiyesi, açılış = ilk hareketin bakiyesi − tutarı; bakiye zinciri
  her satırda denetlenir (ekstre.bakiye_zincirini_denetle; tutmazsa OKUNAMADI). Hareketsiz gövde (tablo boş) OKUNAMADI: bakiye
  yoktur, kapanış uydurulmaz.
- Tutar yazımı Türkçedir; İngilizce yazım OKUNAMADI. Bankanın borç/alacak toplamı yoktur.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from ..eslesme import normalle
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_gunu
from .tablo import OkumaHatasi, bos_mu, etiket_yazimi, metin, tarih_hucresi, tutar_bicimi_sec, tutar_hucresi

AD, SURUM = "garanti_eposta_govdesi", 1
BANKA = "Garanti BBVA"
_DONEM = re.compile(r"(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4})\s+tarihleri", re.I)
_PARA_BIRIMI = re.compile(r"\bVadesiz\s+([A-Za-z]{2,3})\s+hesab", re.I)
_IBAN = re.compile(r"^IBAN\s*:\s*(.+?)\s*$", re.I)
_KOLONLAR = {etiket_yazimi(ad): alan for ad, alan in {
    "Tarih": "tarih", "Açıklama": "aciklama", "Açiklama": "aciklama", "Etiket": "etiket", "Tutar": "tutar", "Bakiye": "bakiye",
    "Dekont Numarası": "referans", "Dekont Numarasi": "referans", "Dekont No": "referans",
}.items()}
_ZORUNLU_KOLONLAR = {"tarih", "tutar", "bakiye"}


def _dolu(satir: list[object]) -> list[tuple[int, object]]:
    return [(k, h) for k, h in enumerate(satir) if not bos_mu(h)]


def _bul(satirlar: list[list[object]], desen: re.Pattern[str]) -> tuple[Kaynak, re.Match[str]] | None:
    for i, satir in enumerate(satirlar):
        for k, hucre in _dolu(satir):
            e = desen.search(metin(hucre))
            if e:
                return Kaynak(i + 1, k + 1), e
    return None


def _baslik(satirlar: list[list[object]]) -> tuple[int, dict[str, int]] | None:
    for i, satir in enumerate(satirlar):
        kolonlar = {alan: k for k, h in _dolu(satir) if (alan := _KOLONLAR.get(etiket_yazimi(metin(h))))}
        if _ZORUNLU_KOLONLAR <= set(kolonlar):
            return i, kolonlar
    return None


def _donem_gunu(e: re.Match[str]) -> date:
    bas, son = tarih_hucresi(e.group(1)), tarih_hucresi(e.group(2))
    gun = donem_gunu(bas, son)  # bankanın günü: ertesi sabah gönderilen belge dönemin başladığı güne; hafta sonuna uzanan dönem de (T-52)
    if gun is None:
        raise OkumaHatasi("tarih", f"dönem birden çok günü kapsıyor ({e.group(1)} – {e.group(2)}); ekstrenin hangi güne ait olduğu tahmin edilmez")
    return gun


def _hareket_satirlari(satirlar: list[list[object]], baslik: int) -> list[tuple[int, list[object]]]:
    sonuc = []
    for i in range(baslik + 1, len(satirlar)):
        if len(_dolu(satirlar[i])) < 2:  # boş satır ya da tek hücreli dipnot: tablo bitti
            break
        sonuc.append((i, satirlar[i]))
    return sonuc


def _hareketler(hareket_satirlari: list[tuple[int, list[object]]], kolonlar: dict[str, int], bicim: str) -> list[Hareket]:
    hareketler: list[Hareket] = []
    for sira, (i, satir) in enumerate(hareket_satirlari, start=1):
        hucre = lambda alan: satir[kolonlar[alan]] if alan in kolonlar and kolonlar[alan] < len(satir) else None  # noqa: E731
        try:
            tutar = tutar_hucresi(hucre("tutar"), bicim)
            if tutar is None:
                raise OkumaHatasi("tutar", "hareket tutarı boş")
            bakiye = tutar_hucresi(hucre("bakiye"), bicim)
            if bakiye is None:
                raise OkumaHatasi("tutar", "hareket sonrası bakiye boş")
            tarih = None if bos_mu(hucre("tarih")) else tarih_hucresi(hucre("tarih"))
            hareketler.append(Hareket(sira, tarih, None, metin(hucre("aciklama")), metin(hucre("referans")), tutar, bakiye,
                                      Kaynak(i + 1, kolonlar["tutar"] + 1)))
        except OkumaHatasi as hata:
            raise OkumaHatasi(hata.kod, f"{i + 1}. satırdaki hareket okunamadı: {hata}") from None
    bakiye_zincirini_denetle(hareketler)
    return hareketler


class GarantiEpostaGovdesi:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[list[object]]) -> bool:
        ust = satirlar[:80]
        return _bul(ust, _IBAN) is not None and _bul(ust, _DONEM) is not None and _baslik(ust) is not None

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre]:
        donem = _bul(satirlar, _DONEM)
        if donem is None:
            raise OkumaHatasi("tarih", "dönem cümlesi bulunamadı (beklenen '05.08.2026 - 06.08.2026 tarihleri arasında')")
        para_birimi_yeri = _bul(satirlar, _PARA_BIRIMI)
        if para_birimi_yeri is None:
            raise OkumaHatasi("deger", "para birimi bulunamadı (beklenen 'Vadesiz TL hesabınızdan')")
        iban_yeri = _bul(satirlar, _IBAN)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN:' satırı bulunamadı")
        baslik = _baslik(satirlar)
        if baslik is None:
            raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı (Tarih · Tutar · Bakiye)")
        baslik_satiri, kolonlar = baslik
        hareket_satirlari = _hareket_satirlari(satirlar, baslik_satiri)
        if not hareket_satirlari:
            raise OkumaHatasi("deger", "hareket tablosu boş: belgede bakiye yok, kapanış uydurulmaz")
        try:
            para_birimi = para.para_birimi_kodu(para_birimi_yeri[1].group(1))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        bicim = tutar_bicimi_sec([s[kolonlar[a]] for _, s in hareket_satirlari for a in ("tutar", "bakiye") if kolonlar[a] < len(s)])
        if bicim == "en":
            raise OkumaHatasi("tutar", "belgede İngilizce tutar yazımı var; Garanti gövdesi Türkçe yazımla gelir (1.234,56)")
        hareketler = _hareketler(hareket_satirlari, kolonlar, bicim)
        maskeli = normalle(iban_yeri[1].group(1))
        if "*" in maskeli:
            hesap, hesap_no = "", maskeli  # maskeli IBAN: hesaba bağlama desenle (eslesme.py)
        else:
            try:
                hesap, hesap_no = iban.dogrula(maskeli), ""
            except iban.IbanHatasi as hata:
                raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        ilk, son = hareketler[0], hareketler[-1]
        acilis = ilk.bakiye - ilk.tutar  # type: ignore[operator]  # bakiye zorunlu (yukarıda)
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=_donem_gunu(donem[1]), para_birimi=para_birimi, acilis=acilis,
            kapanis=son.bakiye, hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,  # type: ignore[arg-type]
            kaynaklar={"iban": iban_yeri[0], "tarih": donem[0], "para_birimi": para_birimi_yeri[0],
                       "kapanis": Kaynak(son.kaynak.satir, kolonlar["bakiye"] + 1), "acilis": Kaynak(ilk.kaynak.satir, kolonlar["bakiye"] + 1)},
            hesap_no=hesap_no,
        )]


GARANTI = GarantiEpostaGovdesi()
