"""
Akbank "Ticari Mevduat Hesap Özeti / Commercial Deposit Account Statement" PDF okuyucusu (T-53) — şirket başına günlük PDF,
ÇOK HESAPLI (2–5 sayfa). Metin katmanı kodlu bitmap yazı tipidir (Type3, ToUnicode yok): metin çıkmaz, belge GÖRÜNTÜDEN okunur (ocr.py).
Gerçek örnek: 05.08.2026, 5 sayfa, 139 hareket satırı (depoda değil).

Yapı (OCR satırları): "Tarih/Date: 05.08.2026" (belgenin günü; Period: Günlük — bütün hareketler o gündür), sonra hesap blokları:
"Şube Adı-Kodu: … / Döviz Türü: TL …" (yeni hesap; para birimi), "Hesap No: …", "IBAN No: TR.. .... …", sütun başlığı "Tarih/Date
Valör/V. Date Tutar/Amount Bakiye/Balance Açıklama/Description", "###,###.## Devr. Bakiye/Balance Forward" (açılış), hareket satırları
"gg.aa.yyyy gg.aa.yyyy ±tutar bakiye açıklama" (İngilizce yazım: 1,234,567.89), sayfa geçişinde "… Hesap No-Döviz Türü: …-TL IBAN No: …"
(aynı hesabın devamı). Yasal metin, adres, parantezli İngilizce etiketler, altlık atlanır.
- Sayılar SÜTUNDAN okunur: başlık sözcüklerinin x'leri ayraçtır, sağa hizalı sayının sağ kenarı hangi aralıktaysa o sütun; OCR'nin
  böldüğü parçalar birleştirilir; yazım tutmuyorsa hücre rakam beyaz listesiyle yeniden okunur; yine tutmuyorsa OKUNAMADI.
- Her hesap ayrı Ekstre: açılış Devr. Bakiye, kapanış son satırın bakiyesi (hareketsiz hesapta açılış), bakiye zinciri açılıştan
  denetlenir (OCR hatası zinciri koparır → OKUNAMADI, sessiz yanlış okuma yok). Satır tarihi belge tarihinden farklıysa OKUNAMADI
  (günlük belge; farklılık OCR hatasıdır). IBAN sağlaması tutmazsa hücre yeniden okunur, yine tutmazsa OKUNAMADI.
- Bir hesap bloğu okunamazsa belgenin tamamı OKUNAMADI (kısmi sonuç sözleşmesi yok — Açık: hesap başına kısmi sonuç).
- Kaynak: satır = sayfadaki OCR satırı, sütun = sayfa. Banka ipucu "AKBANK". Bankanın toplamları belgede yok.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .. import iban, para
from . import ocr
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "akbank_ocr", 1
BANKA, BANKA_KODU = "Akbank", "AKBANK"
_BASLIK = "ticari mevduat hesap ozeti"
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_TUTAR = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})*\.\d{2}$")
_GEVSEK_TARIH = re.compile(r"^[\dOoSsIl]{2}[.,][\dOoSsIl]{2}[.,]\d{4}$")
_IBAN_PARCA = re.compile(r"^(?:TR\d{2}|\d{4}|\d{2})$")


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05.08.2026)")


def _tutar(yazi: str) -> Decimal:
    deger = ocr.tutar_dene(yazi, _TUTAR, "en")
    if deger is None:
        raise OkumaHatasi("tutar", f"tutar okunamadı: '{yazi[:20]}' (beklenen 1,234,567.89)")
    return deger


def _kaynak(s: ocr.OcrSatir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


@dataclass
class _Sutunlar:
    """Başlık sözcüklerinin (sol, sağ) kenarları. Sayılar başlığın SAĞ kenarına hizalıdır: hücrenin sözcükleri sağ kenarı o başlığın sağ
    kenarına yakın olanlardır (ocr.sutun_sozcukleri) — sütunlar arasındaki gürültü ve başlığın soluna taşan geniş sayı sorun olmaz (T-52)."""

    tarih: tuple[int, int]
    valor: tuple[int, int]
    tutar: tuple[int, int]
    bakiye: tuple[int, int]
    aciklama: tuple[int, int]

    def sag(self, ad: str) -> int:
        return getattr(self, ad)[1]


def _sutunlar(satir: ocr.OcrSatir) -> _Sutunlar | None:
    x: dict[str, tuple[int, int]] = {}
    for w in satir.sozcukler:
        m = duz_yazi(w.metin)
        if m.startswith("tarih") and "tarih" not in x:
            x["tarih"] = (w.sol, w.sag)
        elif m.startswith("val") and "valor" not in x:
            x["valor"] = (w.sol, w.sag)
        elif m.startswith("tuta") and "tutar" not in x:
            x["tutar"] = (w.sol, w.sag)
        elif m.startswith("bakiye") and "bakiye" not in x:
            x["bakiye"] = (w.sol, w.sag)
        elif "klama" in m and "aciklama" not in x:
            x["aciklama"] = (w.sol, w.sag)
    return _Sutunlar(**x) if {"tarih", "valor", "tutar", "bakiye", "aciklama"} <= set(x) else None


@dataclass
class _Hesap:
    para_birimi: str
    para_kaynak: Kaynak
    iban: str = ""
    iban_kaynak: Kaynak | None = None
    acilis: Decimal | None = None
    acilis_kaynak: Kaynak | None = None
    hareketler: list[Hareket] = field(default_factory=list)


class AkbankOcr:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[ocr.OcrSatir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:40]]
        return any(_BASLIK in d for d in duzler) and any(d.startswith("iban no") for d in duzler)

    def oku(self, goruntuler: list, satirlar: list[ocr.OcrSatir]) -> list[Ekstre]:  # type: ignore[type-arg]
        belge_tarihi, tarih_kaynak = self._belge_tarihi(satirlar)
        hesaplar: list[_Hesap] = []
        sutunlar: _Sutunlar | None = None
        for s in satirlar:
            duz = duz_yazi(s.metin)
            resim = goruntuler[s.sayfa - 1]
            if duz.startswith("sube adi-kodu") and "hesap no-doviz" in duz:  # sayfa geçişi: aynı hesabın devamı
                if not hesaplar:
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: hesap devam başlığı ama açık hesap yok")
                continue
            if duz.startswith("sube adi-kodu") and "doviz turu" in duz:  # yeni hesap bloğu
                hesaplar.append(_Hesap(self._para_birimi(s), _kaynak(s)))
                continue
            if not hesaplar:
                continue  # belge başlığı, müşteri adı, adres
            hesap = hesaplar[-1]
            if duz.startswith("iban no"):
                hesap.iban, hesap.iban_kaynak = self._iban(resim, s), _kaynak(s)
                continue
            yeni_sutunlar = _sutunlar(s) if duz.startswith("tarih") else None
            if yeni_sutunlar:
                sutunlar = yeni_sutunlar
                continue
            if "devr. bakiye" in duz or "balance forward" in duz:
                if sutunlar is None:
                    raise OkumaHatasi("baslik", f"sayfa {s.sayfa} satır {s.no}: açılış satırından önce sütun başlığı yok")
                hesap.acilis, hesap.acilis_kaynak = self._sayi(resim, s, sutunlar, "bakiye", "tutar"), _kaynak(s)
                continue
            if self._hareket_gibi(s, sutunlar):
                if sutunlar is None:
                    raise OkumaHatasi("baslik", f"sayfa {s.sayfa} satır {s.no}: hareket satırından önce sütun başlığı yok")
                hareket = self._hareket(resim, s, sutunlar, belge_tarihi, len(hesap.hareketler) + 1)
                onceki = hesap.hareketler[-1].bakiye if hesap.hareketler else hesap.acilis
                if onceki is not None and onceki + hareket.tutar != hareket.bakiye:
                    # OCR yazımı geçerli ama yanlış bir sayı okumuş olabilir (6 → 60): iki hücre görüntüden yeniden okunur; zincir yine
                    # tutmazsa belge OKUNAMADI (ekstre.bakiye_zincirini_denetle) — tahminle düzeltme yok
                    hareket = self._hareket(resim, s, sutunlar, belge_tarihi, hareket.sira, zorla=True)
                hesap.hareketler.append(hareket)
        if not hesaplar:
            raise OkumaHatasi("deger", "hesap bloğu bulunamadı ('Şube Adı-Kodu … Döviz Türü' satırı yok)")
        return [self._ekstre(h, belge_tarihi, tarih_kaynak) for h in hesaplar]

    @staticmethod
    def _belge_tarihi(satirlar: list[ocr.OcrSatir]) -> tuple[date, Kaynak]:
        for s in satirlar:
            duz = duz_yazi(s.metin)
            if duz.startswith("tarih/date:") or duz.startswith("tarih/date :"):
                sozcukler = [w.metin for w in s.sozcukler if _TARIH.match(w.metin)]
                if sozcukler:
                    return _tarih(sozcukler[0]), _kaynak(s)
        raise OkumaHatasi("tarih", "belgenin tarihi bulunamadı (beklenen 'Tarih/Date: 05.08.2026')")

    @staticmethod
    def _para_birimi(s: ocr.OcrSatir) -> str:
        sozcukler = [w.metin for w in s.sozcukler]
        for i, w in enumerate(sozcukler):
            if duz_yazi(w).startswith("turu") and i + 1 < len(sozcukler):
                try:
                    return para.bilinen_para_birimi(sozcukler[i + 1].strip(":"))
                except para.TutarHatasi as hata:
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
        raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: para birimi okunamadı ('Döviz Türü: TL' beklenir)")

    @staticmethod
    def _iban(resim, s: ocr.OcrSatir) -> str:  # type: ignore[no-untyped-def]
        sozcukler = list(s.sozcukler)
        basla = next((i + 1 for i, w in enumerate(sozcukler) if w.metin.rstrip(":").lower() == "no" or w.metin.lower() == "no:"), None)
        if basla is None:
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN satırı çözülemedi")
        parcalar: list[ocr.Sozcuk] = []
        for w in sozcukler[basla:]:
            if _IBAN_PARCA.match(ocr.rakamlastir(w.metin)) or (not parcalar and w.metin.upper().startswith("TR")):
                parcalar.append(w)
            else:
                break
        yazim = "".join(ocr.rakamlastir(w.metin) for w in parcalar)  # O→0, l→1 gibi karışmalar
        try:
            return iban.dogrula(yazim)
        except iban.IbanHatasi:
            pass
        if parcalar:  # OCR bir haneyi bozmuş olabilir: IBAN hücresini yeniden oku
            yeniden = ocr.hucre_oku(resim, parcalar[0].sol - 4, min(w.ust for w in parcalar), parcalar[-1].sag + 4,
                                    max(w.ust + w.yuk for w in parcalar), "TR0123456789")
            try:
                return iban.dogrula(yeniden)
            except iban.IbanHatasi as hata:
                raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN okunamadı ({hata.kod}; görüntüden iki okuma da tutmadı)") from None
        raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN okunamadı")

    @staticmethod
    def _sayi(resim, s: ocr.OcrSatir, sutunlar: _Sutunlar, *sutun_adlari: str, zorla: bool = False) -> Decimal:  # type: ignore[no-untyped-def]
        """Verilen sütunlardan ilk dolu olanı: önce OCR sözcükleri; yazım tutmuyorsa, çözülemiyorsa ('01,014,…' başa fazladan sıfır) ya da
        `zorla` ise hücre yeniden okunur; yine olmazsa OKUNAMADI (tahmin yok, hata sunucuya sıçramaz — gerçek Akbank belgesi, T-52)."""
        for ad in sutun_adlari:
            metin, parcalar = ocr.sutun_metni(s, sutunlar.sag(ad))
            if not parcalar:
                continue
            metin = ocr.rakamlastir(metin)
            deger = ocr.tutar_dene(metin, _TUTAR, "en")
            if zorla or deger is None:
                yeniden = ocr.rakamlastir(ocr.hucre_yeniden_oku(resim, parcalar))
                if metin.startswith("-") and not yeniden.startswith("-"):
                    yeniden = "-" + yeniden  # tek satır okuma baştaki eksiyi düşürebiliyor; işaret ilk okumadan
                metin, deger = yeniden, ocr.tutar_dene(yeniden, _TUTAR, "en")
            if deger is None:
                raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: {ad} hücresi okunamadı ('{metin[:20]}'; görüntüden iki okuma da tutmadı)")
            return deger
        raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: {'/'.join(sutun_adlari)} sütununda sayı yok")

    @staticmethod
    def _hareket_gibi(s: ocr.OcrSatir, sutunlar: _Sutunlar | None) -> bool:
        """Hareket satırı iki tarihle başlar; OCR bir haneyi bozmuş olabilir (0→O, 1→l), gevşek tarih deseni kabul edilir."""
        if len(s.sozcukler) < 4:
            return False
        ilk, ikinci = s.sozcukler[0].metin, s.sozcukler[1].metin
        return bool(_GEVSEK_TARIH.match(ilk) and _GEVSEK_TARIH.match(ikinci))

    def _hareket(self, resim, s: ocr.OcrSatir, sutunlar: _Sutunlar, belge_tarihi: date, sira: int, zorla: bool = False) -> Hareket:  # type: ignore[no-untyped-def]
        sozcukler = list(s.sozcukler)
        if len(sozcukler) < 4:
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{s.metin[:40]}'")
        tarihler = []
        for w in sozcukler[:2]:
            yazi = ocr.rakamlastir(w.metin).replace(",", ".")
            if not _TARIH.match(yazi):
                yazi = ocr.rakamlastir(ocr.hucre_oku(resim, w.sol - 4, w.ust, w.sag + 4, w.ust + w.yuk, "0123456789."))
            try:
                tarihler.append(_tarih(yazi))
            except OkumaHatasi as hata:
                raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
        if tarihler[0] != belge_tarihi:
            raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: hareket tarihi {tarihler[0].isoformat()} belge tarihinden ({belge_tarihi.isoformat()}) "
                                       "farklı (günlük belge; görüntü okuma hatası olabilir)")
        tutar = self._sayi(resim, s, sutunlar, "tutar", zorla=zorla)
        bakiye = self._sayi(resim, s, sutunlar, "bakiye", zorla=zorla)
        aciklama = " ".join(w.metin for w in sozcukler if w.sol >= sutunlar.aciklama[0] - 4)
        return Hareket(sira, tarihler[0], tarihler[1], aciklama, "", tutar, bakiye, _kaynak(s))

    @staticmethod
    def _ekstre(h: _Hesap, belge_tarihi: date, tarih_kaynak: Kaynak) -> Ekstre:
        if not h.iban:
            raise OkumaHatasi("deger", f"hesap bloğunda IBAN yok (sayfa {h.para_kaynak.sutun} satır {h.para_kaynak.satir} bloğu)")
        if h.acilis is None:
            raise OkumaHatasi("deger", f"{h.iban}: 'Devr. Bakiye' (açılış) satırı yok")
        h.hareketler = ocr.tutari_bakiyeden_duzelt(h.hareketler, h.acilis)
        bakiye_zincirini_denetle(h.hareketler, h.acilis)
        kapanis = h.hareketler[-1].bakiye if h.hareketler else h.acilis
        kaynaklar = {"iban": h.iban_kaynak, "tarih": tarih_kaynak, "para_birimi": h.para_kaynak, "acilis": h.acilis_kaynak,
                     "kapanis": h.hareketler[-1].kaynak if h.hareketler else h.acilis_kaynak}
        return Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=h.iban, tarih=belge_tarihi, para_birimi=h.para_birimi, acilis=h.acilis,
            kapanis=kapanis, hareketler=tuple(h.hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,  # type: ignore[arg-type]
            kaynaklar={k: v for k, v in kaynaklar.items() if v is not None}, banka_kodu=BANKA_KODU,
        )


AKBANK = AkbankOcr()
