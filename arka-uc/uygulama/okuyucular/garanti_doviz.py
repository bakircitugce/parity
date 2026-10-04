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
- Hareket satırı tek satırda "gg/aa/yyyy açıklama ±tutar bakiye dekont" ya da 🔴 gerçek hareketli belgedeki gibi (ay sonu seti 30.04,
  T-115) ÇOK SATIRLI: "03.04.2026" (yalnız tarih) · açıklama satırları (bir ya da birkaç; "DA 44,12345 PHILIP / MORRIS … Döviz SAT")
  · "±tutar bakiye dekont" (dekont "2026-04-03-15.21.24.123456"). Tutar yazımı belgenin tek anlamlı değerlerinden (tr/en); bakiye
  zinciri denetlenir (ekstre.bakiye_zincirini_denetle); tanınmayan satır OKUNAMADI; tarihle başlayıp kapanmayan satır OKUNAMADI.
  🔴 Açık hareketin içinde TEK BAŞINA duran, açan tarihten FARKLI yazımlı tarih açıklamadır (gerçek 31.12.2025 yıl sonu belgesi:
  "29.12.2025" açar, açıklamanın ilk satırı yalnız "29/12/2025"; eskiden "yeni tarih geldi" diye belge OKUNAMADI oluyordu). Aynı
  yazımla gelen tarih yine OKUNAMADI: önceki hareketin tutar satırı kaybolmuş olabilir, iki hareket birleşip tutar sessizce gitmesin.
  Kapanış = son satırın bakiyesi, açılış = ilk satırın bakiyesi − tutarı.
- Tarih: dönem satırı varsa ortak kural (ekstre.donem_cozumu): aynı gün → o gün; çok günlü (ay boyu "01/04/2026 - 30/04/2026" ya da
  banka çalışanının seçtiği aralık) → dönemin SON günü, dönem başı ekstrede (süreklilik dönem başına göre). Dönem satırı yoksa son
  hareketin günü. Kaynak: satır = sayfadaki satır, sütun = sayfa. Bankanın toplamları yok.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi, tutar_bicimi_sec, tutar_hucresi

AD, SURUM = "garanti_doviz_pdf", 1
BANKA = "Garanti BBVA"
_BASLIK = "hesap hareketi / account statement"
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_PARA_BIRIMI = re.compile(r"doviz cinsi\s*/\s*currency\s*:\s*([a-z]{2,3})\b")
_DONEM = re.compile(r"date interval\s*:\s*(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})")
_TABLO_BASI = "receipt number"
_TUTAR_YAZIMI = r"[+-]?\d{1,3}(?:[.,]\d{3})*[.,]\d{2}"  # tr ya da en yazım; hangisi olduğu belgenin bütününden seçilir (tutar_bicimi_sec)
# tek satır: tarih, açıklama, ±tutar, bakiye, dekont. 🔴 Gerçek 30.04 belgesi: "02.04.2026 1234567 FAİZ % 12,34" gibi açıklama satırı
# tutar sanılmasın diye tutar ve bakiye yazımla tanınır (eskiden "FAİZ" tutar, "%" bakiye sayılıp sonraki satır OKUNAMADI oluyordu)
_HAREKET = re.compile(rf"^(\d{{2}}[./]\d{{2}}[./]\d{{4}})\s+(.*?)\s+({_TUTAR_YAZIMI})\s+({_TUTAR_YAZIMI})\s+(\S+)$")
_TARIH_SATIRI = re.compile(r"^(\d{2}[./]\d{2}[./]\d{4})(?:\s+(\S.*))?$")  # çok satırlı hareketin ilk satırı: tarih (+ açıklamanın başı)
_YALNIZ_TARIH = re.compile(r"^\d{2}([./])\d{2}\1\d{4}$")  # açık hareketin içinde tek başına tarih (yazımı: nokta ya da eğik çizgi)
# çok satırlı hareketin son satırı: [açıklamanın sonu] ±tutar bakiye dekont ("AKTARIMI 1.234,56 2.345,67 2026-…" gerçek 31.05 belgesi)
_KAPANIS_SATIRI = re.compile(rf"^(?:(.*?)\s+)?({_TUTAR_YAZIMI})\s+({_TUTAR_YAZIMI})\s+(\S+)$")
_TARIH = re.compile(r"^(\d{2})[./](\d{2})[./](\d{4})$")
_ALTLIK = ("t.garanti bankasi", "nispetiye mah", "besiktas levent", "mersis numarasi", "tel ", "tel:", "faks", "www.garantibbva")
_GURULTU = ("hesap hareketi / account statement", "hareket detaylari", "musteri numarasi", "adi-soyadi", "sube adi", "hesap numarasi",
            "iban", "doviz cinsi", "tarih araligi", "tarih /", "date", "aciklama /", "description", "islem tutari", "transaction amount",
            "bakiye /", "balance", "dekont numarasi", "receipt number")
_SAYFA = re.compile(r"^\d+ / \d+$")


@dataclass(frozen=True)
class _HareketSatiri:
    """Tablodan çıkarılmış bir hareket: tarih yazısı, açıklama, tutar ve bakiye yazısı (biçim sonra seçilir), dekont, kaynak."""

    tarih: str
    aciklama: str
    tutar: str
    bakiye: str
    dekont: str
    kaynak: Kaynak


def _tarih(yazi: str) -> date:
    e = _TARIH.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 05/08/2026 ya da 05.08.2026)")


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
            # T-118 (Tuğçe 02.10): belge dönemde hareket olmadığını söyler, bakiye yazmaz — bakiye günün okumasında önceki günün kapanışından
            # (yoksa 0) konur (hazirlik.hareketsiz_bakiye). Burada yer tutucu: kapanış 0, kaynak "hareketsiz_belge"; dönem zorunlu (gün için).
            # Eskiden OkumaHatasi("bakiye_yok") idi: ay sonu setinde 19 belge, 3 döviz hesabı her gün "ekstre yok" görünüyordu.
            if donem is None:
                raise OkumaHatasi("tarih", "hareketsiz belgede dönem ('Tarih Aralığı / Date Interval') bulunamadı; belgenin günü belirlenemez")
            tarih, donem_basi = donem_cozumu(_tarih(donem[1].group(1)), _tarih(donem[1].group(2)))
            return [Ekstre(
                okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=None, kapanis=Decimal("0.00"),  # yer tutucu; iki ondalık (tutar alanı)
                hareketler=(), banka_borc_toplami=None, banka_alacak_toplami=None,
                kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": _kaynak(donem[0]), "para_birimi": _kaynak(pb_yeri[0])},
                donem_basi=donem_basi, bakiye_kaynagi="hareketsiz_belge",
            )]
        bicim = tutar_bicimi_sec([y for h in hareket_satirlari for y in (h.tutar, h.bakiye)])
        hareketler: list[Hareket] = []
        for h in hareket_satirlari:
            try:
                tutar, bakiye = tutar_hucresi(h.tutar, bicim), tutar_hucresi(h.bakiye, bicim)
            except OkumaHatasi as hata:
                raise OkumaHatasi(hata.kod, f"sayfa {h.kaynak.sutun} satır {h.kaynak.satir}: {hata}") from None
            assert tutar is not None and bakiye is not None  # boş hücre yok: satır deseni iki tutar ister
            hareketler.append(Hareket(len(hareketler) + 1, _tarih(h.tarih), None, h.aciklama, h.dekont, tutar, bakiye, h.kaynak))
        bakiye_zincirini_denetle(hareketler)
        ilk, son = hareketler[0], hareketler[-1]
        if donem is not None:
            tarih, donem_basi = donem_cozumu(_tarih(donem[1].group(1)), _tarih(donem[1].group(2)))
            tarih_kaynak = _kaynak(donem[0])
        else:
            tarih, donem_basi, tarih_kaynak = son.islem_tarihi, None, son.kaynak  # type: ignore[assignment]
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi,  # type: ignore[arg-type]
            acilis=ilk.bakiye - ilk.tutar, kapanis=son.bakiye, hareketler=tuple(hareketler),  # type: ignore[operator, arg-type]
            banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(iban_yeri[0]), "tarih": tarih_kaynak, "para_birimi": _kaynak(pb_yeri[0]), "acilis": ilk.kaynak, "kapanis": son.kaynak},
            donem_basi=donem_basi,
        )]

    @staticmethod
    def _hareket_satirlari(satirlar: list[Satir]) -> list[_HareketSatiri]:
        """"Receipt Number" başlık satırından sonrası tablo bölgesi; altlık, sayfa numarası ve yinelenen başlık atlanır. Tek satırlık
        hareket olduğu gibi; yalnız tarih taşıyan satır çok satırlı hareketi açar, "±tutar bakiye dekont" satırı kapatır, aradakiler
        açıklamadır (kaynak = kapatan satır: tutar ve bakiye oradadır)."""
        duzler = [duz_yazi(s.metin) for s in satirlar]
        try:
            basi = next(i for i, d in enumerate(duzler) if d == _TABLO_BASI)
        except StopIteration:
            raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı ('… Receipt Number')") from None
        sonuc: list[_HareketSatiri] = []
        acik: tuple[str, list[str]] | None = None  # çok satırlı hareket: (tarih yazısı, açıklama parçaları)
        acik_satir: Satir | None = None
        for s, duz in zip(satirlar[basi + 1:], duzler[basi + 1:]):
            if duz.startswith(_ALTLIK) or duz.startswith(_GURULTU) or _SAYFA.match(duz):
                continue
            metin = s.metin.strip()
            if acik is not None:
                k = _KAPANIS_SATIRI.match(metin)
                if k:
                    parcalar = [*acik[1], *([k.group(1)] if k.group(1) else [])]
                    sonuc.append(_HareketSatiri(acik[0], " ".join(parcalar), k.group(2), k.group(3), k.group(4), _kaynak(s)))
                    acik = None
                elif _TARIH_SATIRI.match(metin) and not ((y := _YALNIZ_TARIH.match(metin)) and y.group(1) not in acik[0]):
                    # aynı yazımlı tarih = yeni hareket (öncekinin tutar satırı yok); farklı yazımlı tek başına tarih açıklamadır (31.12.2025)
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: tarihle başlayan hareketin tutar satırı gelmeden yeni tarih geldi")
                else:
                    acik[1].append(metin)
                continue
            e = _HAREKET.match(metin)
            if e:
                sonuc.append(_HareketSatiri(e.group(1), e.group(2).strip(), e.group(3), e.group(4), e.group(5), _kaynak(s)))
                continue
            t = _TARIH_SATIRI.match(metin)
            if t:  # "03.04.2026" ya da "02.04.2026 6202816 HESAP BAKİYE" (gerçek 30.04 belgesi): açıklamanın başı tarihle aynı satırda
                acik = (t.group(1), [t.group(2)] if t.group(2) else [])
                acik_satir = s
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{metin[:40]}' (hareket satırı 'gg/aa/yyyy açıklama ±tutar bakiye dekont' beklenir)")
        if acik is not None:
            assert acik_satir is not None
            raise OkumaHatasi("deger", f"sayfa {acik_satir.sayfa} satır {acik_satir.no}: tarihle başlayan hareketin '±tutar bakiye dekont' satırı yok")
        return sonuc


GARANTI_DOVIZ = GarantiDovizPdf()
