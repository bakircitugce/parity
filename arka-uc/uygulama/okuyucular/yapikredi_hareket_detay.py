"""
Yapı Kredi "Hesap Hareket Detay" PDF okuyucusu (T-117) — internet şubesinden hesap başına indirilen metinli PDF (dosya adı
"<Unvan>_Hesap_Hareket_Detay_<no>_<USD|EUR>.pdf"; JasperReports çıktısı). Gerçek örnekler (2.+3. set: 30.04 ve 04.06.2026, USD ve EUR;
depoda değil): dördü de hareketsiz, sıfır bakiyeli. Yerleşim kipiyle okunur — düz akışta etiketler değerlerinden kopuyor
("Hesap Numarası:" ile numara, "IBAN Numarası:" ile IBAN ayrı satırlara düşüyor). Günlük e-posta cetvelinin okuyucusu yapikredi.py'dir;
bu ayrı bir belge düzenidir (başlık "Hesap Hareket Detay" yalnız dosya adında, metin katmanında yok).

Satırlar (pdf_metin duzen=True): "Müşteri Bilgileri", ["Dlp: <kimlik>"], "Ad-Soyad/Unvan: <şirket>" (ikinci satıra sarabilir), "Müşteri
Tipi: …  Şube: <no>  SBU: …", "Hesap Numarası: <no> <PARA BİRİMİ>   IBAN Numarası: TR…   Müşteri Numarası: <no>", "Hesap Şubesi: <no>-…
Hesap Rumuzu: …", "Başlangıç Tarihi: gg.aa.yyyy   Bitiş Tarihi: gg.aa.yyyy", tablo başlığı "Tarih Valör Açıklama İşlem Tutarı İşlem Saati
Bakiye Dekont No", "gg.aa.yyyy  AÇILIŞ BAKİYESİ KULL: <tutar>  DEFTER: <tutar>", [hareket satırları], "gg.aa.yyyy  KAPANIŞ BAKİYESİ KULL:
<tutar>  DEFTER: <tutar>", altlık "YAPI VE KREDİ BANKASI A.Ş., www. yapikredi.com.tr, … 1 / 1", "İşletmenin Merkezi: …".
- Para birimi "Hesap Numarası" satırındaki kod (hesap numarasının ardında; TL → TRY). IBAN aynı satırda, açık, sağlamalı.
- Tarih: dönem ortak kural (ekstre.donem_cozumu(Başlangıç, Bitiş)); günlük dışa aktarımda ikisi aynı gün, ay boyu dönem son güne ve
  dönem başı ekstrede. 🔴 Açılış/kapanış satırlarının başındaki tarih dönem değil son bakiye değişiminin günüdür (gerçek 04.06
  belgesinde ikisi de 31.05, 30.04 belgesinde açılış 28.04 / 15.04): ekstrenin günü oradan okunmaz.
- Bakiye: KULL = kullanılabilir bakiye, DEFTER = defter bakiyesi. Mutabakat DEFTER ile (açılış ve kapanış; bankanın kayıtlarındaki
  bakiye budur). KULL da okunur (yazımı denetlenir) ama mutabakata girmez; yeri kaynaklarda not olarak durur
  ("acilis_kullanilabilir", "kapanis_kullanilabilir"). Tutar yazımı İngilizce (0.00 / 1,234.56); Türkçe yazım OKUNAMADI.
- Hareket satırı TAHMİNÎ (gerçek dört örnek hareketsiz; tablo başlığının sütunlarından): "gg.aa.yyyy  gg.aa.yyyy  <açıklama>  <±tutar>
  SS:DD  <bakiye>  <dekont no>" (saat ve dekont boş olabilir). Tarihle başlamayan ve tutar taşımayan satır bir önceki hareketin
  açıklamasının devamı (sarma). Açılış ile kapanış arasındaki başka her satır OKUNAMADI — tahmin yok. Hareket varsa bakiye zinciri
  açılış DEFTER'inden denetlenir ve son bakiye kapanış DEFTER'iyle aynı olmalı; değilse OKUNAMADI. Hareketli gerçek belge gelince
  biçim doğrulanır.
- Çok sayfalı belge görülmedi: sayfa altlığı ve sonraki sayfanın başlık etiketleri tablo bölgesinde atlanır (_GURULTU_ONEK).
- Kaynak: satır = sayfadaki satır, sütun = sayfa. Banka ipucu YAPIKREDI (IBAN açık olduğundan bağlamada kullanılmaz; bilgi).
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "yapikredi_hareket_detay_pdf", 1
BANKA, BANKA_KODU = "Yapı Kredi", "YAPIKREDI"  # BANKA günlük cetvel okuyucusuyla (yapikredi.py) aynı: iki belge aynı bankanın
_TUTAR = r"[+-]?\d[\d,]*\.\d{2}"  # İngilizce yazım; gruplamayı para.tutar_coz("en") denetler
_TARIH_YAZIMI = r"\d{2}\.\d{2}\.\d{4}"
# Düz yazı (duz_yazi) üzerinde aranan etiketler; IBAN küçük harfe düşer, iban.dogrula büyük harfe çevirir
_IBAN = re.compile(r"\biban numarasi\s*:\s*([a-z]{2}\d{2}[\d ]*\d)")
_PARA_BIRIMI = re.compile(r"\bhesap numarasi\s*:\s*\d+\s+([a-z]{2,3})\b")
_BASLANGIC = re.compile(r"\bbaslangic tarihi\s*:\s*(\d{2}\.\d{2}\.\d{4})")
_BITIS = re.compile(r"\bbitis tarihi\s*:\s*(\d{2}\.\d{2}\.\d{4})")
_ACILIS_ETIKETI = re.compile(rf"^({_TARIH_YAZIMI})\s+acilis bakiyesi\b")
_KAPANIS_ETIKETI = re.compile(rf"^({_TARIH_YAZIMI})\s+kapanis bakiyesi\b")
_ACILIS = re.compile(rf"^({_TARIH_YAZIMI})\s+acilis bakiyesi kull\s*:\s*(\S+)\s+defter\s*:\s*(\S+)$")
_KAPANIS = re.compile(rf"^({_TARIH_YAZIMI})\s+kapanis bakiyesi kull\s*:\s*(\S+)\s+defter\s*:\s*(\S+)$")
# Ham metin üzerinde: tarih valör açıklama ±tutar [saat] bakiye [dekont]
_HAREKET = re.compile(rf"^({_TARIH_YAZIMI})\s+({_TARIH_YAZIMI})\s+(.*?)\s+({_TUTAR})(?:\s+(\d{{2}}:\d{{2}}(?::\d{{2}})?))?\s+({_TUTAR})(?:\s+(\S+))?$")
_TUTAR_VAR = re.compile(_TUTAR)
_TARIH_BASI = re.compile(_TARIH_YAZIMI)
_ALTLIK = "yapi ve kredi bankasi"
# Tablo bölgesinde hareket olmayan bilinen satırlar (çok sayfalı belgede sayfa altlığı ve sonraki sayfanın başlık etiketleri)
_GURULTU_ONEK = ("musteri bilgileri", "dlp:", "ad-soyad/unvan:", "musteri tipi:", "hesap numarasi:", "hesap subesi:", "baslangic tarihi:",
                 "tarih valor aciklama", _ALTLIK, "isletmenin merkezi")


def _tarih(yazi: str) -> date:
    p = yazi.split(".")
    try:
        return date(int(p[2]), int(p[1]), int(p[0]))
    except (IndexError, ValueError):
        raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 04.06.2026)") from None


def _tutar(yazi: str) -> Decimal:
    try:
        return para.tutar_coz(yazi, "en")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}' (İngilizce yazım beklenir: 1,234.56)") from None


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _bul(satirlar: list[Satir], duzler: list[str], desen: re.Pattern[str]) -> tuple[int, re.Match[str]] | None:
    for i, duz in enumerate(duzler):
        e = desen.search(duz)
        if e:
            return i, e
    return None


def _bakiye_satiri(satirlar: list[Satir], duzler: list[str], etiket: re.Pattern[str], tam: re.Pattern[str], ad: str) -> tuple[int, Decimal, Decimal]:
    """AÇILIŞ ya da KAPANIŞ satırı: (dizin, KULL, DEFTER). Etiket var ama KULL/DEFTER çifti yoksa nedeni söylenir."""
    yer = _bul(satirlar, duzler, tam)
    if yer is None:
        if _bul(satirlar, duzler, etiket) is not None:
            raise OkumaHatasi("deger", f"'{ad} BAKİYESİ' satırında 'KULL: <tutar>  DEFTER: <tutar>' çifti okunamadı (defter bakiyesi yok)")
        raise OkumaHatasi("deger", f"'gg.aa.yyyy  {ad} BAKİYESİ KULL: …  DEFTER: …' satırı bulunamadı")
    i, e = yer
    _tarih(e.group(1))  # satırın tarihi geçerli olmalı (dönem değil, son bakiye değişiminin günü; bkz. dosya başı)
    try:
        return i, _tutar(e.group(2)), _tutar(e.group(3))
    except OkumaHatasi as hata:
        raise OkumaHatasi(hata.kod, f"sayfa {satirlar[i].sayfa} satır {satirlar[i].no} ({ad} BAKİYESİ): {hata}") from None


class YapiKrediHareketDetayPdf:
    ad = AD
    surum = SURUM
    duzen = True  # etiket ile değeri aynı satırda kalsın (düz akışta "Hesap Numarası:" ile numara ayrı satırlara düşüyor)

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar]
        ust = duzler[:40]
        # Dönem satırı şart değil: eksikse oku() "tarih" nedeniyle düşer ("belge türü tanınmadı" demez)
        return any(_IBAN.search(d) for d in ust) and any(_ALTLIK in d for d in duzler) and any(_KAPANIS_ETIKETI.match(d) for d in duzler)

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        duzler = [duz_yazi(s.metin) for s in satirlar]
        iban_yeri = _bul(satirlar, duzler, _IBAN)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN Numarası:' bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        pb_yeri = _bul(satirlar, duzler, _PARA_BIRIMI)
        if pb_yeri is None:
            raise OkumaHatasi("deger", "para birimi bulunamadı (beklenen 'Hesap Numarası: 12345678 USD')")
        try:
            para_birimi = para.para_birimi_kodu(pb_yeri[1].group(1))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        bas, bit = _bul(satirlar, duzler, _BASLANGIC), _bul(satirlar, duzler, _BITIS)
        if bas is None or bit is None:
            raise OkumaHatasi("tarih", "'Başlangıç Tarihi: gg.aa.yyyy' ve 'Bitiş Tarihi: gg.aa.yyyy' bulunamadı")
        acilis_i, acilis_kull, acilis = _bakiye_satiri(satirlar, duzler, _ACILIS_ETIKETI, _ACILIS, "AÇILIŞ")
        kapanis_i, kapanis_kull, kapanis = _bakiye_satiri(satirlar, duzler, _KAPANIS_ETIKETI, _KAPANIS, "KAPANIŞ")
        del acilis_kull, kapanis_kull  # yazımı denetlendi; mutabakata girmez (bkz. dosya başı)
        if kapanis_i < acilis_i:
            raise OkumaHatasi("deger", "'KAPANIŞ BAKİYESİ' satırı 'AÇILIŞ BAKİYESİ' satırından önce geliyor")
        hareketler = self._hareketler(satirlar, duzler, acilis_i, kapanis_i)
        if hareketler:
            bakiye_zincirini_denetle(hareketler, acilis)
            if hareketler[-1].bakiye != kapanis:
                raise OkumaHatasi("deger", f"'KAPANIŞ BAKİYESİ DEFTER: {para.duz_yaz(kapanis)}' ile tablonun son bakiyesi "
                                           f"{para.duz_yaz(hareketler[-1].bakiye)} çelişiyor")  # type: ignore[arg-type]
        tarih, donem_basi = donem_cozumu(_tarih(bas[1].group(1)), _tarih(bit[1].group(1)))
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={"iban": _kaynak(satirlar[iban_yeri[0]]), "tarih": _kaynak(satirlar[bit[0]]), "para_birimi": _kaynak(satirlar[pb_yeri[0]]),
                       "acilis": _kaynak(satirlar[acilis_i]), "kapanis": _kaynak(satirlar[kapanis_i]),
                       "acilis_kullanilabilir": _kaynak(satirlar[acilis_i]), "kapanis_kullanilabilir": _kaynak(satirlar[kapanis_i])},
            banka_kodu=BANKA_KODU, donem_basi=donem_basi,
        )]

    @staticmethod
    def _hareketler(satirlar: list[Satir], duzler: list[str], basi: int, sonu: int) -> list[Hareket]:
        """AÇILIŞ ile KAPANIŞ satırları arasındaki tablo bölgesi. Tarihle başlayan satır hareket; tarihle başlamayan ve tutar taşımayan
        satır bir önceki hareketin açıklamasının devamı; sayfa altlığı / başlık etiketi atlanır; başka her satır OKUNAMADI."""
        hareketler: list[Hareket] = []
        for s, duz in zip(satirlar[basi + 1:sonu], duzler[basi + 1:sonu]):
            if duz.startswith(_GURULTU_ONEK):
                continue
            metin = s.metin.strip()
            e = _HAREKET.match(metin)
            if e:
                try:
                    hareketler.append(Hareket(len(hareketler) + 1, _tarih(e.group(1)), _tarih(e.group(2)), e.group(3).strip(), e.group(7) or "",
                                              _tutar(e.group(4)), _tutar(e.group(6)), _kaynak(s)))
                except OkumaHatasi as hata:
                    raise OkumaHatasi(hata.kod, f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
                continue
            if hareketler and not _TUTAR_VAR.search(metin) and not _TARIH_BASI.match(metin):  # sarılmış açıklama satırı
                son = hareketler[-1]
                hareketler[-1] = replace(son, aciklama=f"{son.aciklama} {metin}".strip())
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{metin[:40]}' (hareket satırı 'gg.aa.yyyy gg.aa.yyyy açıklama "
                                       f"±tutar SS:DD bakiye dekont' beklenir)")
        return hareketler


YAPIKREDI_HAREKET_DETAY = YapiKrediHareketDetayPdf()
