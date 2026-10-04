"""
Citibank Londra (Citi TTS EMEA) hesap ekstresi PDF okuyucusu (T-115) — yurt dışı TL hesabı (GB IBAN), İngilizce, hesap başına metinli
PDF (e-postayla gelir; adı "Citi_TTS_EMEA_DDA-GB_…_ENG.pdf"). Gerçek örnekler (ay sonu seti 30.04–30.09.2026; depoda değil). Metin
yerleşime göre okunur (`duzen=True`): sütunlar yalnız konumla ayırt edilir.

Sayfa 1 (yerleşim satırları): "Account No   Date of Statement   Branch   Sheet No." / "1234567890   30.04.2026   CGC CENTRE, …   4 / 1",
"Mail to: …", "IBAN GB67 9999 9999 9999 9999 99" (GB IBAN, açık), şirket adı, başlık "Date   Narrative   Value   Debits   Credits [Balance]",
"3004   BROUGHT FORWARD   …   3,210.27-" (devir = açılış; sondaki "-" borç bakiyesi), hareket satırları "3004   BILLING INVOICE PAID
  3004   123.45" (tutar Debits sütunundaysa borç, Credits sütunundaysa alacak — sütun başlıklarının konumuyla), açıklamanın devam
satırları ("OR RF: …", "YR RF: …", sarılmış metin), toplam satırı "No. of Debits   No. of Credits   Currency   Debit Balance   Credit
Balance" / "2   0   TRY   3,456.37" (kapanış: Debit Balance sütunundaysa borç = eksi, Credit Balance sütunundaysa artı). Sayfa 2:
aynı başlık bloğu + FSCS bildirimi (hareket yok).
- IBAN açık (GB, sağlamalı). Para birimi toplam satırından. Tarih "Date of Statement". Hareket tarihi "ggaa" + ekstre yılı.
- Açılış BROUGHT FORWARD, kapanış toplam satırından; işaret sütundan ("-" soneki de borç demektir). Debits/Credits sayıları okunan
  hareketlerle tutmazsa OKUNAMADI (sütun kuralı yanlışsa sessiz yanlış okuma olmaz). Tutar yazımı İngilizce ("1,234.56").
- Banka ipucu "CITI". Kaynak: satır = sayfadaki (yerleşim) satır, sütun = sayfa.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "citi_londra_pdf", 1
BANKA, BANKA_KODU = "Citibank", "CITI"
_IBAN = re.compile(r"\bIBAN\s+([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{1,4})+)(?![A-Za-z0-9])")
_KESIM = re.compile(r"^\S+\s+(\d{2}\.\d{2}\.\d{4})\s")  # hesap no, Date of Statement, şube
_TABLO_BASLIGI = re.compile(r"^date\s+narrative\s+value\s+debits\s+credit")
_TOPLAM_BASLIGI = re.compile(r"^no\. of debits\s+no\. of credits\s+currency\s+debit balance\s+credit balance")
_DEVIR = re.compile(r"^(\d{4})\s+brought forward(?:\s+(\S+))?\s*$")
_HAREKET = re.compile(r"^(\d{4})\s+(.*?)\s{2,}(\d{4})\s+(\S+)\s*$")  # tarih, açıklama, valör, tutar (konumu işareti verir)
_TOPLAM = re.compile(r"^(\d+)\s+(\d+)\s+([A-Z]{3})\s+(\S+)\s*$")
_TUTAR = re.compile(r"^(\d{1,3}(?:,\d{3})*\.\d{2})(-?)$")
_DURDURAN = ("this deposit is eligible", "compensation scheme", "found on citi")


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _tutar(yazi: str, ad: str, s: Satir) -> tuple[Decimal, bool]:
    """(tutar, borç mu): "1,234.56" ya da "1,234.56-" (sondaki eksi borç)."""
    e = _TUTAR.fullmatch(yazi)
    if not e:
        raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: {ad} okunamadı: '{yazi[:20]}' (İngilizce yazım beklenir: 1,234.56)")
    return para.tutar_coz(e.group(1), "en"), bool(e.group(2))


def _gun(ggaa: str, yil: int, s: Satir) -> date:
    try:
        return date(yil, int(ggaa[2:]), int(ggaa[:2]))
    except ValueError:
        raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: tarih geçersiz '{ggaa}' (ggaa beklenir)") from None


class CitiLondraPdf:
    ad = AD
    surum = SURUM
    duzen = True  # sütunlar yalnız yerleşimle ayırt edilir

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:40]]
        return any(_TABLO_BASLIGI.match(d) for d in duzler) and any(_TOPLAM_BASLIGI.match(d) for d in duzler) \
            and any(_IBAN.search(s.metin) for s in satirlar[:40])

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = next(((s, e) for s in satirlar if (e := _IBAN.search(s.metin))), None)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN GB…' satırı bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        duzler = [duz_yazi(s.metin) for s in satirlar]
        kesim = next(((s, e) for s in satirlar if (e := _KESIM.match(s.metin))), None)
        if kesim is None:
            raise OkumaHatasi("tarih", "'Date of Statement' satırı bulunamadı (hesap no, gg.aa.yyyy, şube)")
        g, a, y = kesim[1].group(1).split(".")
        tarih = date(int(y), int(a), int(g))
        baslik = next((i for i, d in enumerate(duzler) if _TABLO_BASLIGI.match(d)), None)
        if baslik is None:
            raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı ('Date Narrative Value Debits Credits')")
        kredi_sutunu = satirlar[baslik].metin.lower().index("credit")
        toplam_i = next((i for i in range(baslik + 1, len(duzler)) if _TOPLAM_BASLIGI.match(duzler[i])), None)
        if toplam_i is None or toplam_i + 1 >= len(satirlar):
            raise OkumaHatasi("deger", "toplam satırı bulunamadı ('No. of Debits … Credit Balance')")
        kredi_bakiye_sutunu = satirlar[toplam_i].metin.lower().index("credit balance")
        toplam_satiri = satirlar[toplam_i + 1]
        t = _TOPLAM.match(toplam_satiri.metin.strip())
        if not t:
            raise OkumaHatasi("deger", f"sayfa {toplam_satiri.sayfa} satır {toplam_satiri.no}: toplam satırı tanınmadı ('{toplam_satiri.metin.strip()[:40]}')")
        try:
            para_birimi = para.para_birimi_kodu(t.group(3))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        kapanis, borc_isareti = _tutar(t.group(4), "kapanış", toplam_satiri)
        if borc_isareti or toplam_satiri.metin.rstrip().rfind(t.group(4)) < kredi_bakiye_bakiye_konumu(toplam_satiri.metin, kredi_bakiye_sutunu):
            kapanis = -kapanis
        acilis, hareketler = self._tablo(satirlar[baslik + 1:toplam_i], tarih.year, kredi_sutunu)
        borc_sayisi, alacak_sayisi = int(t.group(1)), int(t.group(2))
        okunan_borc, okunan_alacak = sum(1 for h in hareketler if h.tutar < 0), sum(1 for h in hareketler if h.tutar > 0)
        if (borc_sayisi, alacak_sayisi) != (okunan_borc, okunan_alacak):
            raise OkumaHatasi("deger", f"toplam satırı {borc_sayisi} borç / {alacak_sayisi} alacak diyor, okunan hareket {okunan_borc} borç / "
                                       f"{okunan_alacak} alacak: tablo eksik ya da sütun kuralı yanlış")
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis[0], kapanis=kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(kesim[0]), "para_birimi": _kaynak(toplam_satiri), "acilis": acilis[1],
                       "kapanis": _kaynak(toplam_satiri)},
            banka_kodu=BANKA_KODU,
        )]

    @staticmethod
    def _tablo(satirlar: list[Satir], yil: int, kredi_sutunu: int) -> tuple[tuple[Decimal, Kaynak], list[Hareket]]:
        devir: tuple[Decimal, Kaynak] | None = None
        hareketler: list[Hareket] = []
        for s in satirlar:
            metin, duz = s.metin.rstrip(), duz_yazi(s.metin)
            if duz.startswith(_DURDURAN) or _TABLO_BASLIGI.match(duz):
                continue
            d = _DEVIR.match(duz)
            if d:
                if devir is not None:
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: ikinci 'BROUGHT FORWARD' satırı")
                if not d.group(2):
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: 'BROUGHT FORWARD' satırında tutar yok")
                tutar, borc = _tutar(metin.split()[-1], "devir", s)
                devir = (-tutar if borc else tutar, _kaynak(s))
                continue
            e = _HAREKET.match(metin.strip())
            if e and devir is not None:
                tutar, borc = _tutar(e.group(4), "tutar", s)
                konum = metin.rfind(e.group(4))
                if borc or konum < kredi_sutunu:
                    tutar = -tutar
                hareketler.append(Hareket(len(hareketler) + 1, _gun(e.group(1), yil, s), _gun(e.group(3), yil, s), e.group(2).strip(), "", tutar, None, _kaynak(s)))
                continue
            if hareketler:  # açıklamanın devamı ("OR RF: …", "YR RF: …", sarılmış metin)
                son = hareketler[-1]
                hareketler[-1] = Hareket(son.sira, son.islem_tarihi, son.valor_tarihi, f"{son.aciklama} {metin.strip()}".strip(), son.referans,
                                         son.tutar, son.bakiye, son.kaynak)
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{metin.strip()[:40]}' (hareket satırı 'ggaa açıklama ggaa tutar' beklenir)")
        if devir is None:
            raise OkumaHatasi("deger", "'BROUGHT FORWARD' (devir) satırı bulunamadı")
        return devir, hareketler


def kredi_bakiye_bakiye_konumu(metin: str, kredi_bakiye_sutunu: int) -> int:
    """Toplam satırındaki tutarın hangi sütunda olduğuna bakılır: başlıktaki "Credit Balance" sütunundan önceyse borç bakiyesi."""
    return kredi_bakiye_sutunu


CITI_LONDRA = CitiLondraPdf()
