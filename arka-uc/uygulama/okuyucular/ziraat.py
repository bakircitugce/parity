"""
Ziraat Bankası "Müşteri Vadesiz Mevduat Ekstresi" PDF okuyucusu (T-53) — hesap başına TARANMIŞ görüntü PDF (metin katmanı yok),
görüntüden okunur (ocr.py). Gerçek örnekler: 2 hesap, 05.08.2026, hareketsiz (depoda değil).

Yapı (OCR satırları): "Müşteri Vadesiz Mevduat Ekstresi", "Şube Kodu : …", "Müşteri/Hesap No : 1****03-…" (belgede maskeli),
"IBAN : TR1999999000000000****1002" (belgede ORTASI MASKELİ → hesap kimliği olarak taşınır; T-48 deseni + banka ipucu "ZIRAAT" +
para birimi ile bağlanır), "Döviz Cinsi : TRY", "Dönemi : 05.08.2026 - 05.08.2026", "Bakiye : 0,00" (kapanış), tablo başlığı
"Tarih Fiş No Tutar Bakiye Açıklama", "0,00 0,00 Devir Bakiye" (açılış = bakiye sütunu), hareket satırları "gg.aa.yyyy fişno ±tutar
bakiye açıklama" (🔴 gerçek hareketli örnek yok: tahmin; zincir denetlenir), dipnot.
- Sayılar sütundan (başlık x'leri) okunur; OCR "0,00"ı harf sanabiliyor ("ü,üü") → hücre rakam beyaz listesiyle yeniden okunur.
- Kapanış: "Bakiye :" değeri; hareket varsa son satırın bakiyesiyle, yoksa Devir Bakiye ile aynı olmalı (değilse OKUNAMADI).
- Dönem: aynı gün ya da ertesi güne uzanan → başladığı gün; başka çok günlü dönem OKUNAMADI. Tarihler OCR'den: yazım tutmazsa hücre
  yeniden okunur, yine tutmazsa OKUNAMADI (2025/2026 karışması gibi hatalar dönem başı-sonu tutarlılığıyla da yakalanmaz — bakiye
  zinciri ve önceki günle süreklilik insana düşürür).
- Tutar yazımı Türkçe. Kaynak: satır = sayfadaki OCR satırı, sütun = sayfa.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .. import iban, para
from . import ocr
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_gunu
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "ziraat_ocr", 1
BANKA, BANKA_KODU = "Ziraat Bankası", "ZIRAAT"
_BASLIK = "musteri vadesiz mevduat ekstresi"
_TARIH = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_TUTAR = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})*,\d{2}$")
_IBAN = re.compile(r"^TR[\d*]{24}$")
_GEVSEK_TARIH = re.compile(r"^\d{2}[.,]\d{2}[.,]\d{4}$")
_MASKE = str.maketrans({"x": "*", "X": "*", "×": "*", "•": "*"})


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi.strip("-,."))
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05.08.2026)")


def _kaynak(s: ocr.OcrSatir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _etiket_degeri(s: ocr.OcrSatir, etiket: str) -> list[ocr.Sozcuk]:
    """"Etiket : değer…" satırında iki noktadan sonraki sözcükler (etiket bir ya da birkaç sözcük; düz yazımla karşılaştırılır)."""
    sozcukler = list(s.sozcukler)
    for i in range(len(sozcukler)):
        j = next((k for k in range(i + 1, min(i + 4, len(sozcukler)) + 1) if duz_yazi(" ".join(w.metin for w in sozcukler[i:k])).rstrip(":") == etiket), None)
        if j is not None:
            kalan = sozcukler[j:]
            while kalan and (kalan[0].metin in (":", "-:", "—:", "—", "-", "e", "o", "Oo", "O") or not any(ch.isalnum() for ch in kalan[0].metin)):
                # OCR'nin iki nokta yerine gördüğü işaretler ('»', '—') ve tek harflik gürültü atlanır (gerçek taramalar, T-52)
                kalan = kalan[1:]
            if kalan and kalan[0].metin.startswith(":"):
                kalan[0] = ocr.Sozcuk(kalan[0].metin.lstrip(":").strip(), kalan[0].sol, kalan[0].ust, kalan[0].gen, kalan[0].yuk, kalan[0].guven)
                if not kalan[0].metin:
                    kalan = kalan[1:]
            return kalan
    return []


class ZiraatOcr:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[ocr.OcrSatir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:40]]
        return any(_BASLIK in d for d in duzler) and any("iban" in d for d in duzler)

    def oku(self, goruntuler: list, satirlar: list[ocr.OcrSatir]) -> list[Ekstre]:  # type: ignore[type-arg]
        hesap_no = iban_kaynak = para_birimi = para_kaynak = donem = donem_kaynak = kapanis = kapanis_kaynak = None
        hesap = ""
        sutunlar: dict[str, tuple[int, int]] | None = None
        acilis = acilis_kaynak = None
        hareketler: list[Hareket] = []
        for s in satirlar:
            duz = duz_yazi(s.metin)
            resim = goruntuler[s.sayfa - 1]
            if "iban" in duz and hesap_no is None and not hesap:
                hesap, hesap_no, iban_kaynak = self._iban(resim, s)
            elif duz.startswith("doviz cinsi") and para_birimi is None:
                degerler = _etiket_degeri(s, "doviz cinsi")
                if degerler:
                    # OCR 'TRY'yi 'ARE' okuyabiliyor (gerçek tarama, T-52): yalnız bilinen para birimi kabul edilir, değilse hücre yeniden okunur
                    para_birimi = ocr.para_birimi_oku(resim, degerler)
                    if para_birimi is None:
                        okunan = " ".join(w.metin for w in degerler)[:20]
                        raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: para birimi okunamadı ('{okunan}'; bilinen bir para birimi değil)")
                    para_kaynak = _kaynak(s)
            elif duz.startswith("donemi") and donem is None:
                donem, donem_kaynak = self._donem(resim, s), _kaynak(s)
            elif duz.startswith("bakiye") and kapanis is None and sutunlar is None:
                degerler = _etiket_degeri(s, "bakiye")
                if degerler:
                    kapanis, kapanis_kaynak = self._tutar_sozcukleri(resim, degerler, s), _kaynak(s)
            elif duz.startswith("tarih") and "bakiye" in duz and "tutar" in duz:
                sutunlar = self._sutunlar(s)
            elif "devir bakiye" in duz:
                if sutunlar is None:
                    raise OkumaHatasi("baslik", f"sayfa {s.sayfa} satır {s.no}: 'Devir Bakiye' satırından önce sütun başlığı yok")
                acilis, acilis_kaynak = self._sutun_sayisi(resim, s, sutunlar, "bakiye"), _kaynak(s)
            elif sutunlar is not None and s.sozcukler and _GEVSEK_TARIH.match(ocr.rakamlastir(s.sozcukler[0].metin)):
                hareketler.append(self._hareket(resim, s, sutunlar, len(hareketler) + 1))
            elif sutunlar is not None and self._sayi_var(s, sutunlar, "tutar") and self._sayi_var(s, sutunlar, "bakiye"):
                raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: iki sayı sütunu dolu ama satır tarihle başlamıyor ('{s.metin[:40]}')")
        if not hesap and hesap_no is None:
            raise OkumaHatasi("deger", "'IBAN :' satırı bulunamadı")
        if para_birimi is None:
            raise OkumaHatasi("deger", "para birimi bulunamadı ('Döviz Cinsi : TRY' beklenir)")
        if donem is None:
            raise OkumaHatasi("tarih", "'Dönemi : gg.aa.yyyy - gg.aa.yyyy' bulunamadı")
        if acilis is None:
            raise OkumaHatasi("deger", "'Devir Bakiye' (açılış) satırı bulunamadı")
        hareketler = ocr.tutari_bakiyeden_duzelt(hareketler, acilis)
        bakiye_zincirini_denetle(hareketler, acilis)
        son = hareketler[-1].bakiye if hareketler else acilis
        if kapanis is None:
            kapanis, kapanis_kaynak = son, (hareketler[-1].kaynak if hareketler else acilis_kaynak)
        elif kapanis != son:
            raise OkumaHatasi("deger", f"'Bakiye : {para.duz_yaz(kapanis)}' ile tablonun son bakiyesi {para.duz_yaz(son)} çelişiyor")  # type: ignore[arg-type]
        kaynaklar = {"iban": iban_kaynak, "tarih": donem_kaynak, "para_birimi": para_kaynak, "acilis": acilis_kaynak, "kapanis": kapanis_kaynak}
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=donem, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={k: v for k, v in kaynaklar.items() if v is not None}, hesap_no=hesap_no or "", banka_kodu=BANKA_KODU,
        )]

    @staticmethod
    def _iban(resim, s: ocr.OcrSatir) -> tuple[str, str, Kaynak]:  # type: ignore[no-untyped-def]
        """(tam IBAN, maskeli kimlik, kaynak) — maskesizse doğrulanır; maskeliyse yıldızlı yazım kimlik olur."""
        degerler = _etiket_degeri(s, "iban")
        if not degerler:
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN değeri yok")
        w = degerler[0]
        parcalar = [d for d in degerler if d.metin.upper().startswith("TR") or set(ocr.rakamlastir(d.metin).translate(_MASKE)) <= set("0123456789*")]
        yazim = "TR" + ocr.rakamlastir("".join(d.metin for d in parcalar))[2:].translate(_MASKE).upper() if parcalar else ""
        if not _IBAN.match(yazim):
            yazim = ocr.hucre_oku(resim, w.sol - 4, w.ust, degerler[-1].sag + 4, w.ust + w.yuk, "TR0123456789*").upper()
        if not _IBAN.match(yazim):
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN görüntüden okunamadı ('{yazim[:30]}')")
        if "*" in yazim:
            return "", yazim, _kaynak(s)
        try:
            return iban.dogrula(yazim), "", _kaynak(s)
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: IBAN okunamadı ({hata.kod})") from None

    @staticmethod
    def _donem(resim, s: ocr.OcrSatir) -> date:  # type: ignore[no-untyped-def]
        """'Dönemi : gg.aa.yyyy - gg.aa.yyyy': tarih görünümlü sözcükler alınır (OCR gürültüsü 'Oo' atlanır); iki tarih çıkmazsa değer
        alanı rakam beyaz listesiyle bütün olarak yeniden okunur (gerçek 06.08 taraması, T-52)."""
        degerler = _etiket_degeri(s, "donemi")
        if not degerler:
            raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: dönem okunamadı (beklenen '05.08.2026 - 05.08.2026')")
        adaylar = [ocr.rakamlastir(w.metin).replace(",", ".") for w in degerler]
        yazilar = [a for a in adaylar if _TARIH.match(a)]
        if len(yazilar) < 2:
            yeniden = ocr.rakamlastir(ocr.hucre_oku(resim, degerler[0].sol - 4, min(w.ust for w in degerler), degerler[-1].sag + 4,
                                                    max(w.ust + w.yuk for w in degerler), "0123456789.-"))
            yazilar = [p for p in yeniden.replace(",", ".").split("-") if _TARIH.match(p)]
        if len(yazilar) < 2:
            raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: dönem okunamadı ('{' '.join(adaylar)[:30]}'; beklenen '05.08.2026 - 05.08.2026')")
        bas, son = _tarih(yazilar[0]), _tarih(yazilar[1])
        gun = donem_gunu(bas, son)
        if gun is None:
            raise OkumaHatasi("tarih", f"dönem birden çok günü kapsıyor ({bas.isoformat()} - {son.isoformat()}); ekstrenin hangi güne ait olduğu "
                                       "tahmin edilmez (yalnız ertesi güne ya da hafta sonuna uzanan dönem başladığı güne yazılır)")
        return gun

    @staticmethod
    def _sutunlar(s: ocr.OcrSatir) -> dict[str, tuple[int, int]]:
        """Başlık sözcüklerinin (sol, sağ) kenarları; sayılar başlığın SAĞ kenarına hizalıdır (Akbank ile aynı kural, T-52)."""
        x: dict[str, tuple[int, int]] = {}
        for w in s.sozcukler:
            m = duz_yazi(w.metin)
            for ad in ("tarih", "fis", "tutar", "bakiye", "aciklama"):
                if m.startswith(ad) and ad not in x:
                    x[ad] = (w.sol, w.sag)
        if not {"tutar", "bakiye", "aciklama"} <= set(x):
            raise OkumaHatasi("baslik", f"sayfa {s.sayfa} satır {s.no}: tablo başlığı çözülemedi ('Tarih Fiş No Tutar Bakiye Açıklama' beklenir)")
        return x

    def _sayi_var(self, s: ocr.OcrSatir, x: dict[str, tuple[int, int]], ad: str) -> bool:
        metin, parcalar = ocr.sutun_metni(s, x[ad][1])
        return bool(parcalar) and bool(_TUTAR.match(ocr.rakamlastir(metin)))

    def _sutun_sayisi(self, resim, s: ocr.OcrSatir, x: dict[str, tuple[int, int]], ad: str) -> Decimal:  # type: ignore[no-untyped-def]
        metin, parcalar = ocr.sutun_metni(s, x[ad][1])
        if not parcalar:
            raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: {ad} sütununda sayı yok")
        metin = ocr.rakamlastir(metin)
        deger = ocr.tutar_dene(metin, _TUTAR, "tr")
        if deger is None:
            yeniden = ocr.rakamlastir(ocr.hucre_yeniden_oku(resim, parcalar))
            metin = ("-" + yeniden) if metin.startswith("-") and not yeniden.startswith("-") else yeniden
            deger = ocr.tutar_dene(metin, _TUTAR, "tr")
        if deger is None:
            raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: {ad} hücresi okunamadı ('{metin[:20]}'; görüntüden iki okuma da tutmadı)")
        return deger

    @staticmethod
    def _tutar_sozcukleri(resim, degerler: list[ocr.Sozcuk], s: ocr.OcrSatir) -> Decimal:  # type: ignore[no-untyped-def]
        """Etiketin değeri olan sayı: OCR sayıyı birkaç sözcüğe bölebilir ('1.287,' '68') — sayı görünümlü ardışık sözcükler
        birleştirilir; yazım tutmazsa hücre (ilk sözcükten sonuncuya) rakam beyaz listesiyle yeniden okunur, yine tutmazsa OKUNAMADI."""
        parcalar: list[ocr.Sozcuk] = []
        for w in degerler:
            if w.metin.strip() and set(ocr.rakamlastir(w.metin)) <= set("0123456789.,-+"):
                parcalar.append(w)
            else:
                break
        parcalar = parcalar or degerler[:1]
        okunan = " ".join(w.metin for w in parcalar)
        metin = ocr.rakamlastir("".join(w.metin for w in parcalar))
        if not _TUTAR.match(metin):
            yeniden = ocr.rakamlastir(ocr.hucre_oku(resim, parcalar[0].sol - 4, min(w.ust for w in parcalar), parcalar[-1].sag + 4,
                                                    max(w.ust + w.yuk for w in parcalar), "0123456789.,-"))
            metin = ("-" + yeniden) if metin.startswith("-") and not yeniden.startswith("-") else yeniden
        if not _TUTAR.match(metin):
            raise OkumaHatasi("tutar", f"sayfa {s.sayfa} satır {s.no}: 'Bakiye' değeri okunamadı (okunan '{okunan[:20]}', yeniden '{metin[:20]}')")
        return para.tutar_coz(metin, "tr")

    def _hareket(self, resim, s: ocr.OcrSatir, x: dict[str, tuple[int, int]], sira: int) -> Hareket:  # type: ignore[no-untyped-def]
        w = s.sozcukler[0]
        yazi = ocr.rakamlastir(w.metin).replace(",", ".")
        if not _TARIH.match(yazi):
            yazi = ocr.rakamlastir(ocr.hucre_oku(resim, w.sol - 4, w.ust, w.sag + 4, w.ust + w.yuk, "0123456789."))
        try:
            tarih = _tarih(yazi)
        except OkumaHatasi as hata:
            raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no} hareket satırı sanıldı ama {hata} ('{s.metin[:40]}')") from None
        tutar = self._sutun_sayisi(resim, s, x, "tutar")
        bakiye = self._sutun_sayisi(resim, s, x, "bakiye")
        tutar_parcalari = ocr.sutun_sozcukleri(s, x["tutar"][1])
        fis = " ".join(d.metin for d in s.sozcukler[1:] if d.sag < (tutar_parcalari[0].sol if tutar_parcalari else x["tutar"][0]))
        aciklama = " ".join(d.metin for d in s.sozcukler if d.sol >= x["aciklama"][0] - 4)
        return Hareket(sira, tarih, None, aciklama, fis, tutar, bakiye, _kaynak(s))


ZIRAAT = ZiraatOcr()
