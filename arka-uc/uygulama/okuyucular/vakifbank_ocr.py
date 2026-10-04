"""
VakıfBank "Hesap Hareketleri" TARANMIŞ PDF okuyucusu (T-117) — e-posta ekindeki tarama: metin katmanı yok, görüntüden okunur (ocr.py).
Gerçek örnekler (depoda değil): 25.05.2026 (8 sayfa: bir hesap tek sayfa + bir hesap 7 sayfa, 130'dan çok hareket) ve 01.06.2026
(5 sayfa, 5 hesap, ikisi hareketli). 🔴 İkisi de 180° TERS taranmış: yönü ocr_yon.yonu_duzelt bulup düzeltir, okuyucu dik sayfayı görür.
Metinli VakıfBank PDF'inin (vakifbank.py) okuyucusu ayrıdır; banka adı oradan alınır.

Sayfa düzeni (OCR satırları): "Hesap Hareketleri" · şirket adı · "Hesap No: <no> gg.aa.yyyy SS:DD" (dökümün alındığı an; tarih kararına
girmez) · "VB Müş.No : <no> Bakiye : 3.456,94 TL" (kapanış; "TL" bitişik olabilir) · "TCKN/VKN : … Ek Hesap Limiti : 0,00 TL" ·
"IBAN : TR.. .... Tarih Aralığı : 25.05.2026 - 01.06.2026" (dörtlü gruplar; dönem aynı satırda) · "Şube : … Ortak Hesap : Hayır" ·
"Hesap Türü : VADESİZ TL Rumuz : …" (rumuz alt satıra sarabilir) · tablo başlığı "TARİH SAAT İŞLEM NO MİKTAR BAKİYE İŞLEM ADI" · hareket
satırları "gg.aa.yyyy SS:DD işlemno ±miktar bakiye işlem adı" (Türkçe yazım, çıkış eksi işaretli) ve açıklamanın devam satırları (tarihle
başlamaz, tutar çifti taşımaz) · hareket yoksa "Hareket Bulunamadı." · altlık ("Dekont yerine kullanılamaz…", "www.vakifbank.com.tr",
"Türkiye Vakıflar Bankası T.A.O … Sf.1/7"). Başlık alanlarının okunuşu vakifbank_ocr_alanlar.py'de.
- Her sayfa bir hesap: IBAN satırı olan sayfa yeni hesap açar. 🔴 Çok sayfalı hesabın DEVAM sayfası IBAN bloğunu yinelemez: yalnız
  "Hesap No" + tablo başlığı + satırlar (gerçek 7 sayfalık hesap). IBAN'sız sayfa, "Hesap No"su önceki hesapla aynıysa onun devamıdır;
  değilse OKUNAMADI (başka hesabın ilk sayfası eksik olabilir — tahmin yok).
- Hesap başına kısmi sonuç (T-122): sayfalar hesaplara ayrıldıktan sonra bir hesap KURULAMAZSA (Bakiye yok, para birimi, dönem, zincir,
  kapanış çelişkisi, dönem dışı tarih) yalnız o hesap düşer — ötekiler ekstre olur, düşen hesap KismiHata ile uyarıya gider. Sayfa
  okunurken çıkan hata (IBAN sağlaması, tanınmayan satır, devam sayfası uyuşmazlığı) hesapları ayırmayı bozabilir: belgenin tamamı OKUNAMADI.
- Sayılar SÜTUNDAN okunur (başlığın sağ kenarına hizalı; ocr.sutun_sozcukleri); yazım tutmuyorsa hücre rakam beyaz listesiyle yeniden
  okunur; yine tutmuyorsa OKUNAMADI. 🔴 Binlik ayracı boşluk okunabiliyor ("12.### ###,60"): hücrenin hemen solundaki rakam parçası da
  hücreye alınır, bölge bütün olarak yeniden okunur. Araya leke sözcüğü ("Oo") girebiliyor: işlem no 6+ haneli sayıdan tanınır.
- Kapanış "Bakiye :" değeri; hareket varsa son satırın bakiyesiyle aynı olmalı (değilse OKUNAMADI). Açılış: ilk satırın bakiyesi − tutarı
  (belgede açılış etiketi yok); hareketsiz hesapta kapanış. Bakiye zinciri denetlenir; kopan zincirde iki hücre yeniden okunur, sonraki
  satır zincirleniyorsa tutar bakiyeden düzeltilir ve not düşülür (ocr.tutari_bakiyeden_duzelt), yine kopuksa OKUNAMADI.
- Hareket tarihi dönemin dışındaysa OKUNAMADI (dönem ekstresi; dışarıdaki tarih görüntü okuma hatasıdır).
- Tarih: dönemden (ekstre.donem_cozumu: 25.05 - 01.06 → 01.06, dönem başı 25.05); güne çekme ayrı katmanda (hazirlik.gune_cek).
- Para birimi: "Bakiye" satırının eki (TL → TRY), okunmamışsa "Hesap Türü"; ikisi de yoksa ya da çelişiyorsa OKUNAMADI.
- Banka ipucu "VAKIFBANK" (IBAN'lı belgede eşleme doğrudan IBAN'la; ipucu yalnız IBAN'sız yolda daraltır). Bankanın toplamları yok.
  Kaynak: satır = sayfadaki OCR satırı, sütun = sayfa.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

from .. import para
from . import ocr
from . import vakifbank_ocr_alanlar as alanlar
from .ekstre import Ekstre, Hareket, Kaynak, KismiHata, OkumaSonucu, bakiye_zincirini_denetle, donem_cozumu, sonuclastir
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi
from .vakifbank import BANKA

AD, SURUM = "vakifbank_ocr", 1
BANKA_KODU = "VAKIFBANK"
_BASLIK = "hesap hareketleri"
_HAREKETSIZ = "hareket bulunamadi"
_ALTLIK = ("dekont yerine", "www.vakifbank", "turkiye vakiflar bankasi", "finanskent")
_GEVSEK_TARIH = re.compile(r"^\d{2}[.,]\d{2}[.,]\d{4}$")  # rakamlastir sonrası (O→0, l→1 karışmaları geri çevrilmiş)
_ISLEM_NO = re.compile(r"^\d{6,}$")
_PARCA_ARALIGI = 40  # piksel (300 dpi): ayraç düşmüş sayının iki parçası arası en çok bu kadar; komşu sütunlar 75+ piksel uzakta


def _kaynak(s: ocr.OcrSatir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _aciklama_gibi(s: ocr.OcrSatir) -> bool:
    """Açıklamanın devam satırı en az bir 3+ karakterlik sözcük taşır; tek harflik lekeler ('A', 'RR') eklenmez."""
    return any(len(re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü]", "", w.metin)) >= 3 for w in s.sozcukler)


@dataclass
class _Sayfa:
    """Bir sayfanın okunuşu: başlık alanları (IBAN'lı ilk sayfada) ve tablo satırları. Her hareketin OCR satırı ve sütunları saklanır:
    zincir kopunca hücreler görüntüden yeniden okunur."""

    no: int
    resim: object
    hesap_no: str = ""
    iban: str = ""
    iban_kaynak: Kaynak | None = None
    kapanis: Decimal | None = None
    kapanis_kaynak: Kaynak | None = None
    para_birimi: str | None = None
    para_kaynak: Kaynak | None = None
    hesap_turu_pb: str | None = None
    hesap_turu_kaynak: Kaynak | None = None
    donem: tuple[date, date] | None = None
    donem_kaynak: Kaynak | None = None
    hareketsiz: bool = False
    hareketler: list[Hareket] = field(default_factory=list)
    kayitlar: list[tuple[ocr.OcrSatir, alanlar.Sutunlar]] = field(default_factory=list)


class VakifBankOcr:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[ocr.OcrSatir]) -> bool:
        if not satirlar:
            return False
        ilk = [duz_yazi(s.metin) for s in satirlar if s.sayfa == satirlar[0].sayfa]
        return (any(_BASLIK in d for d in ilk) and any("vakifbank" in d or "vakiflar bankasi" in d for d in ilk)
                and any("tarih araligi" in d for d in ilk))

    def oku(self, goruntuler: list, satirlar: list[ocr.OcrSatir]) -> OkumaSonucu:  # type: ignore[type-arg]
        sayfalar = [self._sayfa_oku(goruntuler[no - 1], [s for s in satirlar if s.sayfa == no]) for no in sorted({s.sayfa for s in satirlar})]
        ekstreler: list[Ekstre] = []
        kismi: list[KismiHata] = []
        for ilk, grup in self._hesaplar(sayfalar):
            try:
                ekstreler.append(self._ekstre(ilk, grup))
            except OkumaHatasi as hata:  # T-122: yalnız bu hesap düşer; ötekiler ekstre olur
                kismi.append(KismiHata(ilk.iban, hata.satir, hata.kod, str(hata)))
        return sonuclastir(AD, OkumaSonucu(tuple(ekstreler), tuple(kismi)))  # hiç hesap okunamadıysa OkumaHatasi (tek hesapta eski hata)

    def _sayfa_oku(self, resim, satirlar: list[ocr.OcrSatir]) -> _Sayfa:  # type: ignore[no-untyped-def]
        sayfa = _Sayfa(satirlar[0].sayfa, resim)
        sutunlar: alanlar.Sutunlar | None = None
        for s in satirlar:
            duz = duz_yazi(s.metin)
            if any(a in duz for a in _ALTLIK):
                break  # altlık: sayfanın kalanı adres ve yasal metin
            tarihle_basliyor = len(s.sozcukler) >= 4 and _GEVSEK_TARIH.match(ocr.rakamlastir(s.sozcukler[0].metin)) is not None
            if _HAREKETSIZ in duz:
                sayfa.hareketsiz = True
            elif sutunlar is None:  # başlık bölgesi
                if alanlar.tablo_basligi_mi(duz):
                    sutunlar = alanlar.sutunlar(s)
                elif tarihle_basliyor:
                    raise OkumaHatasi("baslik", f"{alanlar.yer(s)}: hareket satırından önce sütun başlığı yok ('{s.metin[:40]}')")
                else:
                    self._baslik_alani(resim, s, duz, sayfa)
            elif tarihle_basliyor:
                sayfa.hareketler.append(self._hareket(resim, s, sutunlar, len(sayfa.hareketler) + 1))
                sayfa.kayitlar.append((s, sutunlar))
            elif self._sayi_var(s, sutunlar, "miktar") and self._sayi_var(s, sutunlar, "bakiye"):
                raise OkumaHatasi("deger", f"{alanlar.yer(s)} tanınmadı: iki sayı sütunu dolu ama satır tarihle başlamıyor ('{s.metin[:40]}')")
            elif sayfa.hareketler and _aciklama_gibi(s):  # açıklamanın devam satırı (vergi tahsilatı ayrıntısı gibi)
                son = sayfa.hareketler[-1]
                sayfa.hareketler[-1] = replace(son, aciklama=f"{son.aciklama} {s.metin.strip()}".strip())
        return sayfa

    @staticmethod
    def _baslik_alani(resim, s: ocr.OcrSatir, duz: str, sayfa: _Sayfa) -> None:  # type: ignore[no-untyped-def]
        """Başlık bölgesinin bir satırı: tanınan etiketin değeri sayfaya yazılır; tanınmayan satır (şirket adı, şube, rumuzun sarkması,
        leke) atlanır — zorunlu alanın yokluğu ekstre kurulurken açık hata olur."""
        sozcukler = [duz_yazi(w.metin).strip(":.") for w in s.sozcukler]
        if duz.startswith("hesap no") and not sayfa.hesap_no:
            sayfa.hesap_no = alanlar.hesap_no(s)
        elif "iban" in sozcukler and not sayfa.iban:
            sayfa.iban, sayfa.iban_kaynak = alanlar.iban_oku(resim, s), _kaynak(s)
            if "tarih araligi" in duz:
                sayfa.donem, sayfa.donem_kaynak = alanlar.donem_oku(resim, s), _kaynak(s)
        elif "tarih araligi" in duz and sayfa.donem is None:
            sayfa.donem, sayfa.donem_kaynak = alanlar.donem_oku(resim, s), _kaynak(s)
        elif "bakiye" in sozcukler and sayfa.kapanis is None:
            (sayfa.kapanis, pb), sayfa.kapanis_kaynak = alanlar.bakiye_oku(resim, s), _kaynak(s)
            if pb:
                sayfa.para_birimi, sayfa.para_kaynak = pb, _kaynak(s)
        elif "vadesiz" in duz and sayfa.hesap_turu_pb is None:
            sayfa.hesap_turu_pb, sayfa.hesap_turu_kaynak = alanlar.hesap_turu_para_birimi(s), _kaynak(s)

    @staticmethod
    def _hesaplar(sayfalar: list[_Sayfa]) -> list[tuple[_Sayfa, list[_Sayfa]]]:
        """(ilk sayfa, hesabın sayfaları): IBAN satırı olan sayfa yeni hesap; IBAN'sız sayfa 'Hesap No'su aynıysa öncekinin devamı."""
        hesaplar: list[tuple[_Sayfa, list[_Sayfa]]] = []
        for sayfa in sayfalar:
            if sayfa.iban:
                hesaplar.append((sayfa, [sayfa]))
            elif hesaplar and sayfa.hesap_no and sayfa.hesap_no == hesaplar[-1][0].hesap_no:
                if sayfa.kapanis is not None and sayfa.kapanis != hesaplar[-1][0].kapanis:
                    raise OkumaHatasi("deger", f"sayfa {sayfa.no}: devam sayfasının 'Bakiye' değeri ilk sayfayla çelişiyor")
                hesaplar[-1][1].append(sayfa)
            elif not hesaplar:
                raise OkumaHatasi("deger", f"sayfa {sayfa.no}: 'IBAN :' satırı bulunamadı")
            else:
                raise OkumaHatasi("deger", f"sayfa {sayfa.no}: IBAN satırı yok ve sayfa önceki hesabın devamı değil ('Hesap No' farklı ya da okunamadı)")
        return hesaplar

    def _hucre(self, s: ocr.OcrSatir, sutunlar: alanlar.Sutunlar, ad: str) -> list[ocr.Sozcuk]:
        """Sütunun hücresi: sağ kenarı başlığa hizalı sözcükler (ocr.sutun_sozcukleri) + hemen solundaki rakam parçası. 🔴 Gerçek 8 sayfalık
        taramada binlik ayracı boşluk okundu ('12.### ###,60' iki sözcük); sutun_sozcukleri yalnız ayraçla biten/başlayan parçayı
        birleştirir. Yalnız rakam/ayraç/işaretten oluşan ve arası _PARCA_ARALIGI pikseli geçmeyen komşu da hücreye alınır (_sayi bölgeyi
        bütün olarak yeniden okur)."""
        secilen = ocr.sutun_sozcukleri(s, sutunlar.sag(ad))
        if not secilen:
            return []
        sozcukler = sorted(s.sozcukler, key=lambda w: w.sol)
        i = sozcukler.index(secilen[0])
        while i > 0 and secilen[0].sol - sozcukler[i - 1].sag <= _PARCA_ARALIGI and alanlar.SAYI_PARCASI.match(ocr.rakamlastir(sozcukler[i - 1].metin)):
            secilen.insert(0, sozcukler[i - 1])
            i -= 1
        return secilen

    def _sayi_var(self, s: ocr.OcrSatir, sutunlar: alanlar.Sutunlar, ad: str) -> bool:
        parcalar = self._hucre(s, sutunlar, ad)
        return bool(parcalar) and alanlar.TUTAR.match(ocr.rakamlastir("".join(w.metin for w in parcalar))) is not None

    def _sayi(self, resim, s: ocr.OcrSatir, sutunlar: alanlar.Sutunlar, ad: str, zorla: bool = False) -> Decimal:  # type: ignore[no-untyped-def]
        """Hücre: önce OCR sözcükleri; yazım tutmuyorsa, çözülemiyorsa ya da `zorla` (zincir kopuk) ise görüntüden yeniden okunur. İkinci
        okuma geçerliyse o kalır; 🔴 ikinci okuma bozuksa (beyaz listeyle tek satır okuma temiz '3.206,28'i '5.406,.28' yapabiliyor —
        fikstürle ölçüldü) geçerli ilk okuma kalır ve kararı bakiye zinciri denetimi verir; ikisi de tutmuyorsa OKUNAMADI."""
        parcalar = self._hucre(s, sutunlar, ad)
        if not parcalar:
            raise OkumaHatasi("tutar", f"{alanlar.yer(s)}: {ad} sütununda sayı yok")
        metin = ocr.rakamlastir("".join(w.metin for w in parcalar))
        deger = ocr.tutar_dene(metin, alanlar.TUTAR, "tr")
        if zorla or deger is None:
            yeniden = ocr.rakamlastir(ocr.hucre_yeniden_oku(resim, parcalar))
            if metin.startswith("-") and not yeniden.startswith("-"):
                yeniden = "-" + yeniden  # tek satır okuma baştaki eksiyi düşürebiliyor; işaret ilk okumadan
            yeni_deger = ocr.tutar_dene(yeniden, alanlar.TUTAR, "tr")
            if yeni_deger is not None:
                deger = yeni_deger
            elif deger is None:
                raise OkumaHatasi("tutar", f"{alanlar.yer(s)}: {ad} hücresi okunamadı ('{yeniden[:20]}'; görüntüden iki okuma da tutmadı)")
        return deger

    def _hareket(self, resim, s: ocr.OcrSatir, sutunlar: alanlar.Sutunlar, sira: int, zorla: bool = False) -> Hareket:  # type: ignore[no-untyped-def]
        w = s.sozcukler[0]
        yazi = ocr.rakamlastir(w.metin).replace(",", ".")
        if not alanlar.TARIH.match(yazi):
            yazi = ocr.rakamlastir(ocr.hucre_oku(resim, w.sol - 4, w.ust, w.sag + 4, w.ust + w.yuk, "0123456789."))
        try:
            tarih = alanlar.tarih(yazi)
        except OkumaHatasi as hata:
            raise OkumaHatasi("tarih", f"{alanlar.yer(s)} hareket satırı sanıldı ama {hata} ('{s.metin[:40]}')") from None
        tutar = self._sayi(resim, s, sutunlar, "miktar", zorla)
        bakiye = self._sayi(resim, s, sutunlar, "bakiye", zorla)
        miktar = self._hucre(s, sutunlar, "miktar")
        sinir = miktar[0].sol if miktar else sutunlar.miktar[0]
        # tarih ile miktar arasında saat ve işlem no (araya 'Oo' gibi leke girebiliyor): işlem no 6+ haneli sayıdır
        referans = " ".join(ocr.rakamlastir(d.metin) for d in s.sozcukler[1:] if d.sag < sinir and _ISLEM_NO.match(ocr.rakamlastir(d.metin)))
        aciklama = " ".join(d.metin for d in s.sozcukler if d.sol >= sutunlar.aciklama_sol - 10)
        return Hareket(sira, tarih, None, aciklama, referans, tutar, bakiye, _kaynak(s))

    def _zincirle(self, grup: list[_Sayfa]) -> list[Hareket]:
        """Hesabın hareketleri sayfalar boyunca tek sırada; bakiye zinciri kopan satırın iki hücresi görüntüden yeniden okunur (OCR geçerli
        yazımlı ama yanlış sayı okumuş olabilir: 6 → 60); yine kopuksa düzeltme/denetim _ekstre'de — tahmin yok."""
        hareketler: list[Hareket] = []
        onceki: Decimal | None = None
        for sayfa in grup:
            for h, (s, sutunlar) in zip(sayfa.hareketler, sayfa.kayitlar):
                if onceki is not None and onceki + h.tutar != h.bakiye:
                    h = replace(self._hareket(sayfa.resim, s, sutunlar, h.sira, zorla=True), aciklama=h.aciklama)
                hareketler.append(replace(h, sira=len(hareketler) + 1))
                onceki = h.bakiye
        return hareketler

    def _ekstre(self, ilk: _Sayfa, grup: list[_Sayfa]) -> Ekstre:
        if ilk.kapanis is None:
            raise OkumaHatasi("deger", f"sayfa {ilk.no}: 'Bakiye :' değeri bulunamadı")
        para_birimi = ilk.para_birimi or ilk.hesap_turu_pb
        if para_birimi is None:
            raise OkumaHatasi("deger", f"sayfa {ilk.no}: para birimi okunamadı ('Bakiye : … TL' ya da 'Hesap Türü : VADESİZ TL' beklenir)")
        if ilk.para_birimi and ilk.hesap_turu_pb and ilk.para_birimi != ilk.hesap_turu_pb:
            raise OkumaHatasi("deger", f"sayfa {ilk.no}: para birimi çelişiyor: 'Bakiye' {ilk.para_birimi}, 'Hesap Türü' {ilk.hesap_turu_pb}")
        if ilk.donem is None:
            raise OkumaHatasi("tarih", f"sayfa {ilk.no}: 'Tarih Aralığı : gg.aa.yyyy - gg.aa.yyyy' bulunamadı")
        bas, son = ilk.donem
        tarih, donem_basi = donem_cozumu(bas, son)  # geriye giden dönem burada OKUNAMADI
        hareketler = self._zincirle(grup)
        hareketsiz = any(sayfa.hareketsiz for sayfa in grup)
        if hareketsiz and hareketler:
            raise OkumaHatasi("deger", f"sayfa {ilk.no}: belge hem 'Hareket Bulunamadı' diyor hem hareket satırı taşıyor")
        if not hareketsiz and not hareketler:
            raise OkumaHatasi("deger", f"sayfa {ilk.no}: hareket tablosu da 'Hareket Bulunamadı' satırı da yok")
        for h in hareketler:
            if h.islem_tarihi is None or not bas <= h.islem_tarihi <= son:
                raise OkumaHatasi("tarih", f"sayfa {h.kaynak.sutun} satır {h.kaynak.satir}: hareket tarihi {h.islem_tarihi} dönemin "
                                           f"({bas.isoformat()} - {son.isoformat()}) dışında (görüntü okuma hatası olabilir)")
        if hareketler:
            acilis = hareketler[0].bakiye - hareketler[0].tutar  # type: ignore[operator]  # bakiye _sayi'den, boş olamaz
            hareketler = ocr.tutari_bakiyeden_duzelt(hareketler, acilis)
            bakiye_zincirini_denetle(hareketler, acilis)
            if hareketler[-1].bakiye != ilk.kapanis:
                raise OkumaHatasi("deger", f"'Bakiye : {para.duz_yaz(ilk.kapanis)}' ile tablonun son bakiyesi "
                                           f"{para.duz_yaz(hareketler[-1].bakiye)} çelişiyor")  # type: ignore[arg-type]
            acilis_kaynak: Kaynak | None = hareketler[0].kaynak
        else:
            acilis, acilis_kaynak = ilk.kapanis, ilk.kapanis_kaynak
        kaynaklar = {"iban": ilk.iban_kaynak, "tarih": ilk.donem_kaynak, "para_birimi": ilk.para_kaynak if ilk.para_birimi else ilk.hesap_turu_kaynak,
                     "acilis": acilis_kaynak, "kapanis": ilk.kapanis_kaynak}
        return Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=ilk.iban, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=ilk.kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={k: v for k, v in kaynaklar.items() if v is not None}, banka_kodu=BANKA_KODU, donem_basi=donem_basi,
        )


VAKIFBANK_OCR = VakifBankOcr()
