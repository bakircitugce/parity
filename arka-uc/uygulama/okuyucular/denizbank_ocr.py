"""
Denizbank Inter-Vision hesap ekstresi — GÖRÜNTÜ PDF okuyucusu (T-130). Banka çalışanı portal ekranını "Microsoft Print to PDF" ile
basıyor: yazılar çizim olarak gelir, metin katmanı yoktur; sayfa görüntüden okunur (ocr.py). Aynı düzenin metinli çıktısını denizbank.py
(T-115) okur; metin katmanı olmayan belge oraya düşmez, buraya gelir (pdf.okuma_sonucu: önce metin, sonra görüntü okuyucuları). Metin
katmanı OLAN belgeye bu okuyucu hiç bakmaz (yalniz_metinsiz): metin okuyucusunun tanımadığı belge görüntüden yeniden okunmaz.
🔴 Gerçek örnek (01.09.2026 klasörü "PAZ EKSTRE.pdf"; hem tek başına hem "RE Denizbank _ 01.09.2026 Tarihli Hesap Ekstre Talebi …"
e-postasının eki; depoda değil) "belge türü tanınmadı (pdf)" kalıyordu. O e-postanın gövdesi bakiye TAŞIMAZ (yalnız "Ekstre görüntüsü
ektedir. 01/09 için hareket izlenmemektedir" ve talep tablosu): bakiye PDF'tedir. Eski (eksiz) cevapların gövdesi de bakiye yazmıyordu,
yalnız "Hareket bulunmamaktadır" (Haziran–Temmuz e-postaları; hiçbir Denizbank e-postasının gövdesinde tutar yok).

Sayfa düzeni (OCR satırları): "Sayfa 1" + sağda banka logosu, "DENİZBANK A.Ş.", adres, www.denizbank.com · şirket adı (iki satır; ikincisi
"Tarih Aralığı: gg.aa.yyyy - gg.aa.yyyy" ile aynı satırda) · adres, vergi satırları · "IBAN : TR.. …" · "TRY … SABİT FAİZLİ" · "gg.aa.yyyy
tarihi itibariyle kullanılabilir bakiye 1.234,56 TRY dır" · "gg.aa.yyyy - gg.aa.yyyy tarih aralığı ile filtreleme yapılmıştır" · iki satırlı
tablo başlığı (REF NO, İŞLEM TUTARI üst üste; TARİH VALÖR … BAKİYE AÇIKLAMA) · hareket satırları. Alanların okunuşu denizbank_ocr_alanlar.py.
- Tanıma (ilk sayfa): "denizbank" + "tarih aralığı" + ("kullanılabilir bakiye" ya da "filtreleme yapılmıştır"). HSBC'nin Inter-Vision
  çıktısı (T-115 notu) banka adı ve bu cümleleri taşımaz; Denizbank'ın 30.04 mutabakat mektubu demeti ilk sayfası mektup olduğu için girmez.
- Sayfalar hesaplara ayrılır: "IBAN :" satırlı sayfa hesabın başıdır (aynı IBAN ardışık sayfada yinelenirse aynı hesap — yinelenen dönem ve
  bakiye ilkine eşit olmalı); IBAN'sız sayfa önceki hesabın devamıdır (hesap bilgisi taşıyorsa IBAN okunamamıştır → OKUNAMADI). Aynı IBAN
  belgede iki ayrı yerde → OKUNAMADI. Sayfa okunurken çıkan hata belgenin tamamını düşürür; bir hesap KURULAMAZSA yalnız o hesap düşer
  (T-122, KismiHata), ötekiler ekstre olur.
- Dönem: "Tarih Aralığı" ve "filtreleme" cümlesi aynı dönemi iki ayrı yerde yazar; ikisi de okunduysa eşit olmalı (değilse OKUNAMADI —
  görüntü okuma hatası). Tarih ortak kuralla (ekstre.donem_cozumu): aynı gün → o gün; ay boyu → dönemin son günü, dönem başı ekstrede.
- Kapanış = "kullanılabilir bakiye" (metinli okuyucuyla aynı kural: bankanın dönemden sonraki günün sabahı yazdığı bakiye; tarihi dönem
  sonundan ÖNCE ise dönemin kapanışı olamaz → OKUNAMADI). Hareket varsa tablonun son bakiyesi ile aynı olmalı (iki okumasından biri);
  hareket yoksa tabloyla doğrulanamaz: tutarın iki görüntü okuması (satır ve rakam beyaz listesi) aynı olmalı, değilse OKUNAMADI.
  🔴 Fikstürle ölçüldü (T-130): satırın OCR'ı '1.456,7'yi '1.456,77' okudu (dil modeli kuruşu tamamlıyor), beyaz liste '1.456,7'
  (geçersiz) — tek okuma kabul edilseydi yanlış ama geçerli görünen bakiye girerdi. Gerçek 01.09 belgesinde iki okuma aynı çıktı.
  Açılış: ilk hareketin bakiyesi − tutarı; hareketsizse kapanış. Bakiye zinciri denetlenir (ekstre.bakiye_zincirini_denetle); zincirin
  doğrulayamadığı sayılar — ilk hareketin tutarı (açılışı verir) ve bakiye cümlesi yoksa tek hareketin bakiyesi — iki görüntü okumasıyla
  aynı olmalı (alanlar.kesin_hucre).
- Belge bakiye yazmıyorsa (cümle yok) ve hareket yoksa T-118 yer tutucusu (bakiye_kaynagi "hareketsiz_belge", kapanış 0,00, açılış yok):
  bakiye günün okumasında önceki kapanıştan, o da yoksa 0 (hazirlik.hareketsiz_bakiye); çözülmezse doğrulamada OKUNAMADI. Hareket var
  ama cümle yoksa kapanış tablonun son bakiyesi.
- Para birimi: bakiye cümlesinin eki ve "… SABİT FAİZLİ" satırının ilk sözcüğü (bilinen bir kod okunmazsa sözcük büyük harf beyaz
  listesiyle yeniden okunur); ikisi çelişirse ya da hiçbiri okunmazsa OKUNAMADI.
- Hareket tarihi dönemin dışındaysa OKUNAMADI. Tablo bölgesinde tarihle başlamayan ama tutar taşıyan satır OKUNAMADI (toplam ya da bozuk
  hareket sessizce atlanmaz); hesap bilgileri bölgesinde tanınmayan ama tutar taşıyan satır da OKUNAMADI (bozuk okunmuş bakiye cümlesi
  atlanıp belge "bakiyesiz" sanılmasın). Bankanın toplamları belgede yok. Kaynak: satır = sayfadaki OCR satırı, sütun = sayfa. Banka
  ipucu DENIZBANK.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import partial

from ..para import duz_yaz
from . import denizbank_ocr_alanlar as alanlar
from . import ocr
from .denizbank import BANKA, BANKA_KODU
from .ekstre import Ekstre, Hareket, Kaynak, KismiHata, OkumaSonucu, bakiye_zincirini_denetle, donem_cozumu, sonuclastir
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "denizbank_ocr", 1
_ISARET = "denizbank"
_BAKIYE_CUMLESI = ("kullanilabilir bakiye", "filtreleme yapilmistir")
_BASLIK_SOZCUKLERI = {"tarih", "valor", "ref", "no", "islem", "tutari", "bakiye", "aciklama"}
_UST_ALT_BILGI = re.compile(r"^(?:sayfa \d|denizbank|genel mudurluk|www\.|https?://|inter-vision)|\binter-vision\b|"
                            r"^\d{1,2}/\d{1,2}/\d{2,4}, \d{1,2}:\d{2} [ap]m\b")


@dataclass
class _Sayfa:
    """Bir sayfanın satırları türlerine ayrılmış: hesap bilgisi satırları (tablo başlığından önce) ve tablo bölgesi."""

    no: int
    resim: object
    iban: str = ""
    iban_kaynak: Kaynak | None = None
    donem: list[ocr.OcrSatir] = field(default_factory=list)
    filtre: list[ocr.OcrSatir] = field(default_factory=list)
    kapanis: list[ocr.OcrSatir] = field(default_factory=list)
    hesap_turu: list[ocr.OcrSatir] = field(default_factory=list)
    tablo: list[ocr.OcrSatir] = field(default_factory=list)

    def hesap_bilgisi_var(self) -> bool:
        return bool(self.iban or self.donem or self.filtre or self.kapanis)


def _gurultu_mu(s: ocr.OcrSatir, duz: str) -> bool:
    """Tablo bölgesinde atlanan satır: sayfa üst/alt bilgisi ya da tablo başlığının parçası ('NO TUTARI', 'REF İŞLEM')."""
    sozcukler = [duz_yazi(w.metin).strip(".,:;-|") for w in s.sozcukler]
    return bool(_UST_ALT_BILGI.search(duz)) or all(w in _BASLIK_SOZCUKLERI or len(w) <= 2 for w in sozcukler)


def _aciklama_gibi(s: ocr.OcrSatir) -> bool:
    """Açıklamanın devam satırı en az bir 3+ karakterlik sözcük taşır; tek harflik lekeler eklenmez."""
    return any(len(re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü]", "", w.metin)) >= 3 for w in s.sozcukler)


class DenizbankOcr:
    ad = AD
    surum = SURUM
    # Metin katmanı OLAN belgeye bakmaz (pdf._ocr_adaylari): metinli Inter-Vision çıktısının kararını denizbank.py verir — onun bilerek
    # tanımadığı belge (bakiye cümlesi yok) görüntüden yeniden okunup başka kurala bağlanmasın.
    yalniz_metinsiz = True

    def uygun_mu(self, satirlar: list[ocr.OcrSatir]) -> bool:
        if not satirlar:
            return False
        ilk = [duz_yazi(s.metin) for s in satirlar if s.sayfa == satirlar[0].sayfa]
        return (any(_ISARET in d for d in ilk) and any("tarih araligi" in d for d in ilk)
                and any(c in d for d in ilk for c in _BAKIYE_CUMLESI))

    def oku(self, goruntuler: list, satirlar: list[ocr.OcrSatir]) -> OkumaSonucu:  # type: ignore[type-arg]
        sayfalar = [self._sayfa(goruntuler[no - 1], [s for s in satirlar if s.sayfa == no]) for no in sorted({s.sayfa for s in satirlar})]
        ekstreler: list[Ekstre] = []
        kismi: list[KismiHata] = []
        for grup in self._hesaplar(sayfalar):
            try:
                ekstreler.append(self._ekstre(grup))
            except OkumaHatasi as hata:  # T-122: yalnız bu hesap düşer; ötekiler ekstre olur
                kismi.append(KismiHata(grup[0].iban, hata.satir, hata.kod, str(hata)))
        return sonuclastir(AD, OkumaSonucu(tuple(ekstreler), tuple(kismi)))  # hiç hesap okunamadıysa OkumaHatasi (tek hesapta eski hata)

    @staticmethod
    def _sayfa(resim, satirlar: list[ocr.OcrSatir]) -> _Sayfa:  # type: ignore[no-untyped-def]
        sayfa = _Sayfa(satirlar[0].sayfa, resim)
        on_hareketler: list[int] = []  # tablo başlığından önce gelen hareket satırlarının sırası
        tablo_basi: int | None = None
        for i, s in enumerate(satirlar):
            duz = duz_yazi(s.metin)
            if tablo_basi is not None:
                sayfa.tablo.append(s)
            elif alanlar.tablo_basligi_mi(duz):
                tablo_basi = i
            elif "iban" in [duz_yazi(w.metin).strip(":") for w in s.sozcukler]:
                iban = alanlar.iban_oku(resim, s)
                if sayfa.iban and iban != sayfa.iban:
                    raise OkumaHatasi("deger", f"{alanlar.yer(s)}: bir sayfada iki farklı IBAN")
                sayfa.iban, sayfa.iban_kaynak = iban, alanlar.kaynak(s)
            elif "filtreleme" in duz:
                sayfa.filtre.append(s)
            elif "itibariyle" in duz or "kullanilabilir" in duz:
                sayfa.kapanis.append(s)
            elif "tarih araligi" in duz:
                sayfa.donem.append(s)
            elif "faizli" in duz:
                sayfa.hesap_turu.append(s)
            elif alanlar.hareket_satiri_mi(s):
                on_hareketler.append(i)
            elif alanlar.tutar_var_mi(s):  # bozuk okunmuş bakiye cümlesi atlanıp belge "bakiyesiz" (T-118 yer tutucusu) sanılmasın
                raise OkumaHatasi("deger", f"{alanlar.yer(s)} tanınmadı: hesap bilgileri arasında tutar taşıyan satır ('{s.metin[:50]}'; "
                                           "'kullanılabilir bakiye' cümlesi okunamamış olabilir)", s.no)
        if on_hareketler:
            ilk = satirlar[on_hareketler[0]]
            if tablo_basi is not None or sayfa.hesap_bilgisi_var():
                raise OkumaHatasi("baslik", f"{alanlar.yer(ilk)}: hareket satırı tablo başlığından önce ('{ilk.metin[:40]}')")
            sayfa.tablo = satirlar[on_hareketler[0]:]  # başlığı yinelenmeyen devam sayfası: ilk hareketten sonrası tablo
        return sayfa

    @staticmethod
    def _hesaplar(sayfalar: list[_Sayfa]) -> list[list[_Sayfa]]:
        """Hesabın sayfaları: IBAN'lı sayfa hesap başı (aynı IBAN ardışıksa aynı hesap), IBAN'sız sayfa öncekinin devamı."""
        hesaplar: list[list[_Sayfa]] = []
        for sayfa in sayfalar:
            if sayfa.iban and not (hesaplar and hesaplar[-1][0].iban == sayfa.iban):
                if any(g[0].iban == sayfa.iban for g in hesaplar):
                    raise OkumaHatasi("deger", f"sayfa {sayfa.no}: aynı IBAN belgede iki ayrı yerde (sayfa sırası bozuk ya da mükerrer çıktı)")
                hesaplar.append([sayfa])
            elif sayfa.iban:
                hesaplar[-1].append(sayfa)
            elif sayfa.hesap_bilgisi_var():
                raise OkumaHatasi("deger", f"sayfa {sayfa.no}: hesap bilgileri var ama 'IBAN :' satırı bulunamadı")
            elif hesaplar:
                hesaplar[-1].append(sayfa)
            else:
                raise OkumaHatasi("deger", f"sayfa {sayfa.no}: 'IBAN :' satırı bulunamadı")
        return hesaplar

    @staticmethod
    def _tek(okumalar: list[tuple[object, ocr.OcrSatir]], ad: str, kod: str) -> tuple[object, ocr.OcrSatir]:
        """Aynı bilginin bütün okumaları (yinelenen başlık, iki ayrı cümle) eşit olmalı; değilse görüntü okuması güvenilmez → OKUNAMADI."""
        if len({o for o, _ in okumalar}) > 1:
            raise OkumaHatasi(kod, f"{ad} belgede iki farklı okunuyor ({', '.join(alanlar.yer(s) for _, s in okumalar)}; görüntü okuma hatası olabilir)")
        return okumalar[0]

    def _ekstre(self, grup: list[_Sayfa]) -> Ekstre:
        ilk, basliklar = grup[0], [p for p in grup if p.iban]
        donemler = ([(alanlar.donem_oku(p.resim, s), s) for p in basliklar for s in p.donem]
                    + [(alanlar.filtre_oku(p.resim, s), s) for p in basliklar for s in p.filtre])
        if not donemler:
            raise OkumaHatasi("tarih", f"sayfa {ilk.no}: 'Tarih Aralığı: gg.aa.yyyy - gg.aa.yyyy' bulunamadı")
        (bas, son), donem_satiri = self._tek(donemler, "dönem", "tarih")  # type: ignore[misc]
        tarih, donem_basi = donem_cozumu(bas, son)  # geriye giden dönem burada OKUNAMADI
        kapanislar = [(alanlar.kapanis_oku(p.resim, s), s) for p in basliklar for s in p.kapanis]
        if kapanislar:
            bakiye_gunu, _ = self._tek([(k.tarih, s) for k, s in kapanislar], "'kullanılabilir bakiye' tarihi", "tarih")
            if bakiye_gunu < son:  # type: ignore[operator]
                raise OkumaHatasi("tarih", f"'kullanılabilir bakiye' {bakiye_gunu:%d.%m.%Y} tarihli, dönem {son:%d.%m.%Y}'de bitiyor: dönemin "
                                           "kapanışı değil (dönem bitmeden alınmış bakiye)")
        turler = [(alanlar.hesap_turu_para_birimi(p.resim, s), alanlar.kaynak(s)) for p in basliklar for s in p.hesap_turu]
        para_birimi, para_kaynak = self._para_birimi([k for k, _ in kapanislar], turler)
        hareketler, kayitlar = self._hareketler(grup)
        for h in hareketler:
            if h.islem_tarihi is None or not bas <= h.islem_tarihi <= son:
                raise OkumaHatasi("tarih", f"sayfa {h.kaynak.sutun} satır {h.kaynak.satir}: hareket tarihi {h.islem_tarihi} dönemin "
                                           f"({bas:%d.%m.%Y} - {son:%d.%m.%Y}) dışında (görüntü okuma hatası olabilir)", h.kaynak.satir)
        if hareketler:  # açılış ilk hareketten türetilir: zincir 2. satırdan başlar, ilk tutarı hiçbir şey doğrulamaz
            alanlar.kesin_hucre(kayitlar[0][1], kayitlar[0][0], 0, "ilk hareketin işlem tutarı (açılış ondan türetiliyor)")
            if len(hareketler) == 1 and not kapanislar:
                alanlar.kesin_hucre(kayitlar[0][1], kayitlar[0][0], 1, "tek hareketin bakiyesi (kapanış; bakiye cümlesi yok)")
        yeni = partial(Ekstre, okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=ilk.iban, tarih=tarih, para_birimi=para_birimi, banka_borc_toplami=None,
                       banka_alacak_toplami=None, banka_kodu=BANKA_KODU, donem_basi=donem_basi)
        kaynaklar = {"iban": ilk.iban_kaynak, "tarih": alanlar.kaynak(donem_satiri), "para_birimi": para_kaynak}
        if not kapanislar and not hareketler:  # T-118: belge bakiye yazmıyor, hareket yok — yer tutucu; bakiye günün okumasında konur
            return yeni(acilis=None, kapanis=Decimal("0.00"), hareketler=(), kaynaklar=kaynaklar, bakiye_kaynagi="hareketsiz_belge")
        okumalar = [o for k, _ in kapanislar for o in k.okumalar]
        gecerli = {o for o in okumalar if o is not None}
        if kapanislar and not gecerli:
            raise OkumaHatasi("tutar", f"{alanlar.yer(kapanislar[0][1])}: 'kullanılabilir bakiye' okunamadı (görüntüden iki okuma da tutmadı)",
                              kapanislar[0][1].no)
        if not hareketler:  # tabloyla doğrulanamaz: bakiyenin iki görüntü okuması aynı olmalı
            if len(gecerli) != 1 or None in okumalar:
                raise OkumaHatasi("tutar", f"{alanlar.yer(kapanislar[0][1])}: 'kullanılabilir bakiye' görüntüden iki okumada aynı çıkmadı; hareket "
                                           "olmadığı için tabloyla da doğrulanamıyor", kapanislar[0][1].no)
            [kapanis] = gecerli
            kaynaklar |= {"acilis": kapanislar[0][0].kaynak, "kapanis": kapanislar[0][0].kaynak}
            return yeni(acilis=kapanis, kapanis=kapanis, hareketler=(), kaynaklar=kaynaklar)
        acilis = hareketler[0].bakiye - hareketler[0].tutar  # type: ignore[operator]  # bakiye hareket satırında zorunlu
        bakiye_zincirini_denetle(hareketler, acilis)
        son_bakiye = hareketler[-1].bakiye
        if kapanislar and son_bakiye not in gecerli:
            raise OkumaHatasi("deger", f"'kullanılabilir bakiye {' / '.join(duz_yaz(o) for o in sorted(gecerli))}' ile tablonun son bakiyesi "
                                       f"{duz_yaz(son_bakiye)} çelişiyor", kapanislar[0][1].no)  # type: ignore[arg-type]
        kaynaklar |= {"acilis": hareketler[0].kaynak, "kapanis": kapanislar[0][0].kaynak if kapanislar else hareketler[-1].kaynak}
        return yeni(acilis=acilis, kapanis=son_bakiye, hareketler=tuple(hareketler), kaynaklar=kaynaklar)

    @staticmethod
    def _para_birimi(kapanislar: list[alanlar.Kapanis], turler: list[tuple[str | None, Kaynak]]) -> tuple[str, Kaynak]:
        """Bakiye cümlesinin eki ve '… SABİT FAİZLİ' satırının ilk sözcüğü: okunanların hepsi aynı olmalı; hiçbiri yoksa OKUNAMADI."""
        adaylar = [(k.para_birimi, k.kaynak) for k in kapanislar if k.para_birimi]
        adaylar += [(pb, kaynak) for pb, kaynak in turler if pb]
        if not adaylar:
            raise OkumaHatasi("deger", "para birimi okunamadı ('… kullanılabilir bakiye 1.234,56 TRY dır' ya da 'TRY … SABİT FAİZLİ' beklenir)")
        if len({pb for pb, _ in adaylar}) > 1:
            raise OkumaHatasi("deger", f"para birimi çelişiyor: {', '.join(sorted({pb for pb, _ in adaylar}))}")
        return adaylar[0]

    @staticmethod
    def _hareketler(grup: list[_Sayfa]) -> tuple[list[Hareket], list[tuple[ocr.OcrSatir, object]]]:
        """Hesabın tablo satırları sayfa sırasıyla: hareket satırı okunur; üst/alt bilgi ve başlık parçası atlanır; tutar taşıyan tarihsiz
        satır OKUNAMADI; hareketten sonraki yazı satırı açıklamanın devamıdır. Her hareketin OCR satırı ve sayfa görüntüsü de döner
        (doğrulanamayan hücre yeniden okunur)."""
        hareketler: list[Hareket] = []
        kayitlar: list[tuple[ocr.OcrSatir, object]] = []
        for sayfa in grup:
            for s in sayfa.tablo:
                duz = duz_yazi(s.metin)
                if alanlar.hareket_satiri_mi(s):
                    hareketler.append(alanlar.hareket(sayfa.resim, s, len(hareketler) + 1))
                    kayitlar.append((s, sayfa.resim))
                elif alanlar.tutar_var_mi(s):
                    raise OkumaHatasi("deger", f"{alanlar.yer(s)} tanınmadı: tutar taşıyor ama tarihle başlamıyor ('{s.metin[:40]}')", s.no)
                elif hareketler and not _gurultu_mu(s, duz) and _aciklama_gibi(s):
                    son = hareketler[-1]
                    hareketler[-1] = replace(son, aciklama=f"{son.aciklama} {s.metin.strip()}".strip())
        return hareketler, kayitlar


DENIZBANK_OCR = DenizbankOcr()
