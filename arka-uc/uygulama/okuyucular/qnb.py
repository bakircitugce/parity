"""
QNB "Hesap Hareketleri" PDF okuyucusu (T-52) — QNB'nin MT940 e-postalarının yanında, TL hesabı için portalden inen metinli PDF
(Tuğçe'nin 5 günlük setinde 03.08: 1 belge, 1 hareket). Yerleşim kipiyle okunur (etiket : değer çiftleri aynı satırda).

Satırlar (pdf_metin duzen=True): "Hesap Hareketleri  gg/aa/yyyy", "IBAN : TR… Unvan : …", "Hesap Adı : TL Vadesiz Hesap" (para birimi),
"VKN : …", "Şube : …", "Tarih Aralığı : gg/aa/yyyy - gg/aa/yyyy", "Hareket Tipi : Tümü", başlık "İşlem Tarihi Kanal* İşlem Açıklaması Tutar
Bakiye", "DEVREDEN BAKİYE ###,###.##" (açılış), hareket satırları "gg/aa/yyyy ŞB açıklama ±tutar bakiye" (İngilizce yazım) + açıklamanın devam
satırı ("Al.Hs:… Şube"), dipnot "Bu doküman bilgi amaçlı…", "*ŞB: Şube …", "Sayfa: 1/1".
- 🔴 ÇOK SAYFALI BELGE (T-142; Tuğçe 04.10.2026, gerçek 31.07 ay sonu ekstresi, 2 sayfa): her sayfanın altında "Sayfa: 1/2"; tablo
  sonraki sayfada başlıksız sürer; belgenin sonu (dipnot, *ŞB) yalnız son sayfada. Okuyucu ilk "Sayfa:" satırında duruyordu: 2. sayfanın
  hareketleri hiç okunmadı, kapanış 1. sayfanın son bakiyesi oldu — 1. sayfa kendi içinde zincir tuttuğundan hiçbir denetim görmedi.
  Şimdi son olmayan sayfanın altlığından sonra o sayfanın kalanı (süs karakterleri) atlanır, tablo sonraki sayfada sürer; altlığın
  söylediği son sayfaya varılmadan tablo biterse (sayfa eksik) OKUNAMADI.
- IBAN açıksa sağlamalı; maskeliyse (ay sonu seti: "Iban TR** 9999 9*** **** **** 0010 01") yıldızlı yazım hesap kimliği olur,
  hesaba bağlama T-48 deseni + banka ipucu QNB + para birimiyle. Para birimi "Hesap Adı"nın ilk sözcüğü (TL → TRY). Dönem ortak
  kural (ekstre.donem_cozumu; ay boyu dönem son gününe, T-115).
- Açılış DEVREDEN BAKİYE; kapanış son hareketin bakiyesi, hareketsizse açılış; zincir açılıştan. 🔴 Hareketsiz gerçek örnek yok.
- Tanınmayan tablo satırı OKUNAMADI (tutar çifti taşıyan ama tarihle başlamayan satır); devam satırı açıklamaya eklenir.
- Kaynak: satır = sayfadaki satır, sütun = sayfa. Banka ipucu "QNB".
"""

from __future__ import annotations

import re
from datetime import date

from .. import iban, para
from ..eslesme import normalle
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "qnb_pdf", 1
BANKA, BANKA_KODU = "QNB", "QNB"
_TUTAR = r"[+-]?\d{1,3}(?:,\d{3})*\.\d{2}"
# 🔴 Ay sonu seti (T-115, 30.04–31.07): banka hesap başına MASKELİ belge de gönderiyor — "Iban TR** 9999 9*** **** **** 0010 01"
# (küçük harf etiket, iki nokta yok, boşluklu, yıldızlı; banka kodu ve hesabın başı/sonu görünür), "Hesap Adı USD Vadesiz Hesap" (iki nokta yok), ": 30/06/2026 - 30/06/2026Tarih
# Aralığı" (değer etiketin önünde). Etiketler iki noktasız da tanınır; maskeli IBAN hesap kimliği olur (T-48 deseni + banka ipucu).
_IBAN = re.compile(r"\b[Ii][Bb][Aa][Nn]\s*:?\s*([A-Z]{2}[\dA-Z*]{2}(?:\s?[\dA-Z*]{1,4})+)(?![\dA-Za-z*])")
_HESAP_ADI = re.compile(r"hesap adi\s*:?\s*([a-z]{2,3})\b")
_TARIH_CIFTI = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*-\s*(\d{2})/(\d{2})/(\d{4})")
_DEVIR = re.compile(rf"devreden bakiye\s+({_TUTAR})\s*$")
_HAREKET = re.compile(rf"^\s*(\d{{2}})/(\d{{2}})/(\d{{4}})\s+(\S+)\s+(.*?)\s+({_TUTAR})\s+({_TUTAR})\s*$")
_TUTAR_CIFTI = re.compile(rf"{_TUTAR}\s+{_TUTAR}\s*$")
_BITIS = ("bu dokuman bilgi amacli", "*sb:")  # belgenin sonu: yalnız son sayfada
_SAYFA = re.compile(r"sayfa:\s*(\d+)\s*/\s*(\d+)")  # her sayfanın altlığı ("Sayfa: 1/2")


def _tutar(yazi: str) -> object:
    try:
        return para.tutar_coz(yazi, "en")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}' (İngilizce yazım beklenir: 1,234.56)") from None


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


class QnbPdf:
    ad = AD
    surum = SURUM
    duzen = True  # etiket ve değer aynı satırda kalsın (düz akışta 'Tarih Aralığı' etiketi değerin sonuna yapışıyor)

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:40]]
        return any(d.strip().startswith("hesap hareketleri") for d in duzler) and any("tarih araligi" in d for d in duzler) and any("hareket tipi" in d for d in duzler)

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        iban_yeri = next(((s, e) for s in satirlar if (e := _IBAN.search(s.metin))), None)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN :' bulunamadı")
        yazim = normalle(iban_yeri[1].group(1))
        if "*" in yazim:
            hesap, hesap_no = "", yazim  # maskeli IBAN: hesaba bağlama desen + banka ipucu + para birimiyle (eslesme.py)
        else:
            try:
                hesap, hesap_no = iban.dogrula(yazim), ""
            except iban.IbanHatasi as hata:
                raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        pb_yeri = next(((s, e) for s in satirlar if (e := _HESAP_ADI.search(duz_yazi(s.metin)))), None)
        if pb_yeri is None:
            raise OkumaHatasi("deger", "para birimi bulunamadı ('Hesap Adı : TL Vadesiz Hesap' beklenir)")
        try:
            para_birimi = para.para_birimi_kodu(pb_yeri[1].group(1))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        donem = next(((s, e) for s in satirlar if "tarih araligi" in duz_yazi(s.metin) and (e := _TARIH_CIFTI.search(s.metin))), None)
        if donem is None:
            raise OkumaHatasi("tarih", "'Tarih Aralığı : gg/aa/yyyy - gg/aa/yyyy' bulunamadı")
        g = donem[1].groups()
        bas, son = date(int(g[2]), int(g[1]), int(g[0])), date(int(g[5]), int(g[4]), int(g[3]))
        tarih, donem_basi = donem_cozumu(bas, son)  # ay boyu dönem (01/07 - 31/07): dönemin son günü (T-115)
        acilis, acilis_kaynak, hareketler = self._tablo(satirlar)
        bakiye_zincirini_denetle(hareketler, acilis)  # type: ignore[arg-type]
        kapanis = hareketler[-1].bakiye if hareketler else acilis
        kaynaklar = {"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(donem[0]), "para_birimi": _kaynak(pb_yeri[0]), "acilis": acilis_kaynak,
                     "kapanis": hareketler[-1].kaynak if hareketler else acilis_kaynak}
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,  # type: ignore[arg-type]
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None, kaynaklar=kaynaklar, banka_kodu=BANKA_KODU,
            hesap_no=hesap_no, donem_basi=donem_basi,
        )]

    @staticmethod
    def _tablo(satirlar: list[Satir]) -> tuple[object, Kaynak, list[Hareket]]:
        acilis = acilis_kaynak = None
        hareketler: list[Hareket] = []
        atlanan_sayfa = son_sayfa = None
        for s in satirlar:
            if s.sayfa == atlanan_sayfa:
                continue  # son olmayan sayfanın altlığından sonrası (süs karakterleri)
            duz = duz_yazi(s.metin).strip()
            if not duz:
                continue
            son_sayfa = s.sayfa
            if duz.startswith(_BITIS):
                break
            if duz.startswith("sayfa:"):
                e = _SAYFA.match(duz)
                if e and int(e.group(1)) < int(e.group(2)):
                    atlanan_sayfa = s.sayfa  # 🔴 tablo sonraki sayfada sürer (T-142)
                    continue
                break
            e = _DEVIR.search(duz)
            if e:
                if acilis is not None:
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: ikinci 'DEVREDEN BAKİYE' satırı")
                acilis, acilis_kaynak = _tutar(e.group(1)), _kaynak(s)
                continue
            if acilis is None:
                continue  # başlık bölgesi
            e = _HAREKET.match(s.metin)
            if e:
                try:
                    tarih = date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
                except ValueError:
                    raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: tarih geçersiz '{e.group(1)}/{e.group(2)}/{e.group(3)}'") from None
                hareketler.append(Hareket(len(hareketler) + 1, tarih, None, e.group(5).strip(), e.group(4), _tutar(e.group(6)), _tutar(e.group(7)), _kaynak(s)))  # type: ignore[arg-type]
                continue
            if hareketler and not _TUTAR_CIFTI.search(s.metin):  # açıklamanın devam satırı ("Al.Hs:… Şube")
                son = hareketler[-1]
                hareketler[-1] = Hareket(son.sira, son.islem_tarihi, son.valor_tarihi, f"{son.aciklama} {s.metin.strip()}".strip(), son.referans,
                                         son.tutar, son.bakiye, son.kaynak)
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin.strip()[:40]}' (hareket satırı 'gg/aa/yyyy kanal açıklama ±tutar bakiye' beklenir)")
        if acilis is None:
            raise OkumaHatasi("deger", "'DEVREDEN BAKİYE' (açılış) satırı bulunamadı")
        toplam = max((int(e.group(2)) for s in satirlar if (e := _SAYFA.match(duz_yazi(s.metin).strip()))), default=0)
        if son_sayfa is not None and son_sayfa < toplam:
            raise OkumaHatasi("deger", f"belge {toplam} sayfa ama tablo {son_sayfa}. sayfada bitti (sonraki sayfa eksik)")
        return acilis, acilis_kaynak, hareketler  # type: ignore[return-value]


QNB = QnbPdf()
