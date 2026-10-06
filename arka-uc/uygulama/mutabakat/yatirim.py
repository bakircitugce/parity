"""
Vadeli mevduat mutabakatı (T-42a) — T-Base'in vadesi bugün dolan her mevduatı, bankanın o günkü ekstresindeki girişle satır satır.

Neden ayrı denetim: günlük mutabakat vadesiz hesabın gün sonu bakiyesini karşılaştırır. Vade günü o bakiyenin içinde anapara + net
faiz kadar büyük bir giriş vardır; bakiye tutsa bile giriş tek başına yanlış olabilir (faiz ya da stopaj hatası, eksik dönüş,
birbirini götüren iki hata). Tuğçe'nin Investment sayfası yalnız T-Base'in kendi hesabını denetler; burada bir adım fazlası var:
banka gerçekten o tutarı yatırdı mı (Akbank'ta vade günü tek giriş "VADELİ HESAP BAKIYE …", tutarı T-Base'in Return Amount'u).

Girdiler: günün vadeli satırları (`VadeliSatiri`: okuyucu satırından yalnız kullanılan alanlar — okuyucu değişse de motor bağlanmaz),
günlük karşılaştırmanın sonucu (`GunSonucu`: bu şirketin hesap listesi ve her hesap için günlük motorun SEÇTİĞİ banka belgesi; "bu
hesabın bugünkü banka sözü hangi ekstre" sorusunun tek cevabı orada — mükerrer, seçim, okunamadı, yanlış gün kuralları burada
yeniden yazılmaz) ve öteki şirketlerin hesapları (IBAN → şirket kodu, saklama.baska_sirketlerin_hesaplari).

Her satır için ilk tutan kural:
  1 listede_olmayan_hesap  IBAN bu şirketin listesinde yok. Başka şirketin hesabıysa satır sonuca girmez, `baska_sirketin_hesabi`
                           uyarısı olur (günlük motordaki gibi: karışık döküm "listede yok" sanılmaz, sessizce de düşmez).
  2 incelenmeli            vade günü bu gün değil (süzgeçsiz dışa aktarım; okuyucu ayırır, motor yine de tahmin etmez).
  3 tbase_tutmuyor         T-Base'in kendi hesabı: Return = Amount + Interest − Withholding Tax − Other Tax − Fund ve
                           Net Gain = Return − Amount (Tuğçe'nin X ve Z kontrolü; Other Tax ve Fund da düşülür: T-Base'in tanımı).
  4 ekstre_yok             günlük sonuç "ekstre gelmedi".
    ekstre_guvenilmez      günlük sonucun belgesi yok (mükerrer, okunamadı, yanlış gün…): günlük neden olduğu gibi taşınır; ya da
                           belgenin hareketleri doğrulanamadı (açılış yok: hareketlerin tam okunduğu bilinmiyor, giriş aranmaz).
  5 incelenmeli            para birimi tutmuyor (satır, hesap, ekstre).
  6 ok · birden_cok_hareket vade günü tarihli, tutarı tam +Return Amount olan giriş: bir tane → ok; birden çok → insana (ilki alınmaz).
  7 fark · hareket_yok     tam tutarlı giriş yoksa açıklamasında "VADELİ" geçen giriş (Türkçe harf, büyük/küçük fark etmez): tek →
                           fark (banka − beklenen; faiz ya da stopaj farkı en değerli yakalama); yok → hareket_yok; birden çok →
                           birden_cok_hareket.
  6-7 incelenmeli          bulunan girişle AYNI GÜN, AYNI TUTARLI bir ÇIKIŞ da varsa (ters kayıt ya da iptal olabilir) ok / fark
                           denmez: para hesapta kalmamış olabilir (vadeli_ters_kayit). 🔴 T-42a denetimi (30.09): giriş + aynı tutarlı
                           çıkış bakiyeyi de değiştirmez; günlük mutabakat da tutar, vadeli "OK" görünürdü. Aynı tutarla yenilenen mevduat
                           (dönüşün tamamı yeni vadeliye) de buraya düşer: yanlış alarm olabilir ama sessiz yanlış OK olmaz.
Birebir atama: bir banka girişi yalnız bir satıra verilir. İki satır aynı girişi isterse ikisi de incelenmeli; başka satırın tam
tutarlı girişi ipucu adayı olmaz; T-Base hesabı tutmayan satır da aday sayılır (onun girişi başka satıra "fark" diye verilmesin).
Tolerans YOK, kuruşu kuruşuna (Tuğçe 29.09: "birebir"); toplamlar iki bağımsız yoldan (para.topla).
Bulunan girişin tutarı görüntü okumada bakiye sütunundan düzeltildiyse (ocr.tutari_bakiyeden_duzelt notu) sonuç işaretlenir (T-53):
`okuma_notu` ve ayrıntının değerlerinde "okuma_notu": true — kayıtta kalır; ekran ve rapor bu bayraktan iki dilde gösterir (neden
cümlesine ayrıca girmez: aynı not iki kez yazılırdı — aciklama_yatirim.py).
Motor kod + değer üretir; cümlesi aciklama_yatirim.py'de iki dilde. Saf modüldür: veritabanına dokunmaz, aynı girdi → aynı sonuç.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Protocol

from ..iban import esitle
from ..okuyucular.ekstre import Hareket
from ..okuyucular.pdf_metin import duz_yazi
from ..para import duz_yaz, topla
from .kapsam import BeklenenHesap, GunBelgesi, Uyari
from .karsilastirma import GunSonucu, HesapSonucu

# Vadeli satırın alabileceği sonuçlar (islem_mutabakati.sonuc listesinin vadeli kısmı; "islem_yok" liste düzeyidir, entegrasyonda)
SONUCLAR = ("ok", "fark", "tbase_tutmuyor", "hareket_yok", "birden_cok_hareket", "ekstre_yok", "ekstre_guvenilmez",
            "listede_olmayan_hesap", "incelenmeli")
IPUCU = "vadeli"  # pdf_metin.duz_yazi yazımında aranır: "VADELİ", "Vadeli", "VADELI", "vadelı" hepsi; "VADESİZ" değil
OKUMA_NOTU = "[görüntü okuma:"  # ocr.tutari_bakiyeden_duzelt'in açıklamaya düştüğü notun başı (test gerçek işlevle üretir)


class VadeliSatiri(Protocol):
    """Motorun okuyucu satırından istediği alanlar (okuyucular/tbase_yatirim.YatirimSatiri); tutarlar Decimal, tarihler date."""

    @property
    def satir_no(self) -> int: ...
    @property
    def iban(self) -> str: ...
    @property
    def para_birimi(self) -> str: ...
    @property
    def vade_tarihi(self) -> date: ...
    @property
    def anapara(self) -> Decimal: ...
    @property
    def faiz(self) -> Decimal: ...
    @property
    def stopaj(self) -> Decimal: ...
    @property
    def diger_vergi(self) -> Decimal: ...
    @property
    def fon(self) -> Decimal: ...
    @property
    def net_kazanc(self) -> Decimal: ...
    @property
    def donus_tutari(self) -> Decimal: ...


@dataclass(frozen=True)
class VadeliSonucu:
    satir: VadeliSatiri
    hesap: BeklenenHesap | None  # listede olmayan hesapta None
    sonuc: str  # SONUCLAR'dan biri
    beklenen: Decimal  # bankadan beklenen giriş: T-Base Return Amount
    banka: Decimal | None  # bulunan tek girişin tutarı (ok, fark, paylaşılan giriş); yoksa None
    fark: Decimal | None  # banka − beklenen
    belge: GunBelgesi | None  # bakılan ekstre (günlük motorun seçtiği)
    hareket: Hareket | None  # bulunan tek giriş
    okuma_notu: bool  # bulunan girişin tutarı görüntü okumada bakiye sütunundan düzeltildi (not açıklamada da yazar)
    ayrinti: dict[str, object] = field(default_factory=dict, hash=False)  # {"kod", "degerler"}: cümlesi aciklama_yatirim.py


@dataclass(frozen=True)
class VadeliGunSonucu:
    tarih: date
    sonuclar: tuple[VadeliSonucu, ...]  # satırların geldiği sırayla
    uyarilar: tuple[Uyari, ...]

    def sayilar(self) -> dict[str, int]:
        return dict(Counter(s.sonuc for s in self.sonuclar))


@dataclass(frozen=True)
class _Aday:
    """Belgesinde giriş aranacak satır. `on_sonuc` doluysa (T-Base hesabı tutmuyor) sonucu belli ama girişleri yine sayılır."""

    sira: int  # girdideki sırası
    satir: VadeliSatiri
    gunluk: HesapSonucu
    belge: GunBelgesi
    tam: tuple[int, ...]  # belgedeki tam tutarlı girişlerin yerleri
    on_sonuc: VadeliSonucu | None


def _sonuc(satir: VadeliSatiri, hesap: BeklenenHesap | None, sonuc: str, kod: str, degerler: dict[str, object],
           belge: GunBelgesi | None = None, hareket: Hareket | None = None) -> VadeliSonucu:
    banka = hareket.tutar if hareket is not None else None
    fark = topla([banka, -satir.donus_tutari]) if banka is not None else None
    notlu = hareket is not None and OKUMA_NOTU in hareket.aciklama
    if notlu:  # kayıttaki ayrıntı da söylesin; cümleye girmez (ekran ve rapor bayraktan gösterir, iki kez yazılmasın — aciklama_yatirim.py)
        degerler = {**degerler, "okuma_notu": True}
    return VadeliSonucu(satir, hesap, sonuc, satir.donus_tutari, banka, fark, belge, hareket, notlu, {"kod": kod, "degerler": degerler})


def _tbase_denetimi(satir: VadeliSatiri, hesap: BeklenenHesap) -> VadeliSonucu | None:
    """T-Base'in kendi hesabı tutmuyorsa sonucu; tutuyorsa None."""
    hesaplanan_donus = topla([satir.anapara, satir.faiz, -satir.stopaj, -satir.diger_vergi, -satir.fon])
    hesaplanan_net = topla([satir.donus_tutari, -satir.anapara])
    denetimler = (("donus", satir.donus_tutari == hesaplanan_donus), ("net", satir.net_kazanc == hesaplanan_net))
    tutmayanlar = [ad for ad, tuttu in denetimler if not tuttu]
    if not tutmayanlar:
        return None
    return _sonuc(satir, hesap, "tbase_tutmuyor", "vadeli_tbase_tutmuyor", {
        "donus": duz_yaz(satir.donus_tutari), "hesaplanan_donus": duz_yaz(hesaplanan_donus), "net_kazanc": duz_yaz(satir.net_kazanc),
        "hesaplanan_net": duz_yaz(hesaplanan_net), "tutmayanlar": tutmayanlar})


def _belge_denetimi(satir: VadeliSatiri, gunluk: HesapSonucu) -> GunBelgesi | VadeliSonucu:
    """Günlük motorun seçtiği belge bu denetimde kullanılabiliyorsa belge; kullanılamıyorsa nedeniyle sonuç."""
    belge = gunluk.belge
    if belge is None:
        if gunluk.sonuc == "ekstre_yok":
            return _sonuc(satir, gunluk.hesap, "ekstre_yok", "vadeli_ekstre_yok", {})
        # T-171 incelemesi: günlük nedenin eki (T-Base ile SAP farklı) gömülmez — vadeli tablosunun kendi farkı var, karışmasın
        gunluk_nedeni = {a: d for a, d in gunluk.ayrinti.items() if a != "ek"}
        return _sonuc(satir, gunluk.hesap, "ekstre_guvenilmez", "vadeli_ekstre_guvenilmez", {"gunluk": gunluk_nedeni})
    birimler: dict[str, object] = {"satir": satir.para_birimi, "hesap": gunluk.hesap.para_birimi, "ekstre": belge.ekstre.para_birimi}
    if len(set(birimler.values())) > 1:
        return _sonuc(satir, gunluk.hesap, "incelenmeli", "vadeli_para_birimi_farkli", birimler, belge)
    # 🔴 Açılışsız belgede "açılış + hareketler = kapanış" denetlenemez: hareketlerin tam okunduğu bilinmez, eksik okunan bir
    # belgede ikinci giriş görünmeyebilir. Tek girişe bakıp OK demek yerine insana düşer (günlük sonuç da DOĞRULANAMADI der).
    if not any(d.ad == "hareketler" and d.durum == "tuttu" for d in belge.dogrulama.denetimler):
        return _sonuc(satir, gunluk.hesap, "ekstre_guvenilmez", "vadeli_hareketler_denetlenemedi", {}, belge)
    return belge


def _girisler(belge: GunBelgesi, gun: date) -> list[int]:
    """Belgedeki vade günü girişlerinin yerleri: tutarı artı, tarihi o gün (hareketin tarihi yoksa belgenin günü)."""
    return [yer for yer, h in enumerate(belge.ekstre.hareketler) if h.tutar > 0 and (h.islem_tarihi or belge.ekstre.tarih) == gun]


def _tam_girisler(satir: VadeliSatiri, belge: GunBelgesi, gun: date) -> tuple[int, ...]:
    """Tutarı tam Return Amount olan girişler — kuruşu kuruşuna, tolerans yok."""
    return tuple(yer for yer in _girisler(belge, gun) if belge.ekstre.hareketler[yer].tutar == satir.donus_tutari)


def _ters_kaydi(a: _Aday, giris: Hareket, gun: date) -> VadeliSonucu | None:
    """Girişle aynı gün aynı tutarlı çıkış varsa (ters kayıt / iptal olabilir) incelenmeli; yoksa None (kural 6-7, dosya başı)."""
    cikislar = [x.sira for x in a.belge.ekstre.hareketler if x.tutar == -giris.tutar and (x.islem_tarihi or a.belge.ekstre.tarih) == gun]
    if not cikislar:
        return None
    return _sonuc(a.satir, a.gunluk.hesap, "incelenmeli", "vadeli_ters_kayit", {"tutar": duz_yaz(giris.tutar), "sira": giris.sira,
                                                                                 "cikislar": cikislar}, a.belge, giris)


def _paylasilan(a: _Aday, yer: int, digerleri: list[int]) -> VadeliSonucu:
    """Aynı giriş listenin başka satır(lar)ına da uyuyor: hangisine ait olduğu tahmin edilmez."""
    giris = a.belge.ekstre.hareketler[yer]
    return _sonuc(a.satir, a.gunluk.hesap, "incelenmeli", "vadeli_hareket_paylasiliyor",
                  {"tutar": duz_yaz(giris.tutar), "sira": giris.sira, "satirlar": sorted(digerleri)}, a.belge, giris)


def _eslesme(a: _Aday, isteyenler: dict[int, list[_Aday]], ipuclari: list[int], tamsizlar: list[_Aday], gun: date) -> VadeliSonucu:
    """Bir adayın sonucu (kural 6 ve 7), aynı belgedeki öteki adaylarla birlikte: bir giriş yalnız bir satıra."""
    h, hesap, beklenen = a.belge.ekstre.hareketler, a.gunluk.hesap, duz_yaz(a.satir.donus_tutari)
    if len(a.tam) > 1:
        return _sonuc(a.satir, hesap, "birden_cok_hareket", "vadeli_birden_cok_hareket",
                      {"adet": len(a.tam), "tutar": beklenen, "siralar": [h[y].sira for y in a.tam]}, a.belge)
    if a.tam:
        digerleri = [b.satir.satir_no for b in isteyenler[a.tam[0]] if b is not a]
        if digerleri:
            return _paylasilan(a, a.tam[0], digerleri)
        giris = h[a.tam[0]]
        return _ters_kaydi(a, giris, gun) or _sonuc(a.satir, hesap, "ok", "vadeli_ok", {"tutar": beklenen, "sira": giris.sira}, a.belge, giris)
    if not ipuclari:
        return _sonuc(a.satir, hesap, "hareket_yok", "vadeli_hareket_yok", {"beklenen": beklenen}, a.belge)
    if len(ipuclari) > 1:
        return _sonuc(a.satir, hesap, "birden_cok_hareket", "vadeli_birden_cok_ipucu", {
            "adet": len(ipuclari), "beklenen": beklenen, "tutarlar": [duz_yaz(h[y].tutar) for y in ipuclari],
            "siralar": [h[y].sira for y in ipuclari]}, a.belge)
    digerleri = [b.satir.satir_no for b in tamsizlar if b is not a]
    if digerleri:
        return _paylasilan(a, ipuclari[0], digerleri)
    giris = h[ipuclari[0]]
    return _ters_kaydi(a, giris, gun) or _sonuc(a.satir, hesap, "fark", "vadeli_fark", {
        "beklenen": beklenen, "banka": duz_yaz(giris.tutar), "fark": duz_yaz(topla([giris.tutar, -a.satir.donus_tutari])), "sira": giris.sira},
        a.belge, giris)


def _eslestir(adaylar: list[_Aday], gun: date) -> dict[int, VadeliSonucu]:
    """Aynı hesabın adayları birlikte çözülür (bir hesap = günlük motorun seçtiği tek belge)."""
    gruplar: dict[str, list[_Aday]] = {}
    for a in adaylar:
        gruplar.setdefault(a.gunluk.hesap.iban, []).append(a)
    sonuclar: dict[int, VadeliSonucu] = {}
    for grup in gruplar.values():
        belge = grup[0].belge
        isteyenler: dict[int, list[_Aday]] = {}  # giriş → onu tam tutarıyla isteyen satırlar
        for a in grup:
            for yer in a.tam:
                isteyenler.setdefault(yer, []).append(a)
        ipuclari = [yer for yer in _girisler(belge, gun)
                    if yer not in isteyenler and IPUCU in duz_yazi(belge.ekstre.hareketler[yer].aciklama)]
        tamsizlar = [a for a in grup if not a.tam]  # ipucu adayları (T-Base hesabı tutmayan satır dahil)
        for a in grup:
            sonuclar[a.sira] = a.on_sonuc or _eslesme(a, isteyenler, ipuclari, tamsizlar, gun)
    return sonuclar


def karsilastir(satirlar: Sequence[VadeliSatiri], gunluk: GunSonucu, baska_sirketin: Mapping[str, str] | None = None,
                liste_dosyasi: str = "") -> VadeliGunSonucu:
    """Günün vadeli satırlarının sonuçları (satırların sırasıyla) ve uyarılar. `gunluk`: aynı günün günlük karşılaştırması
    (karsilastirma.karsilastir); `baska_sirketin`: öteki şirketlerin hesapları (IBAN → şirket kodu); `liste_dosyasi`: uyarıda
    görünen dosya adı."""
    gun = gunluk.tarih
    hesaplar = {esitle(s.hesap.iban): s for s in gunluk.sonuclar}
    baska = {esitle(k): v for k, v in (baska_sirketin or {}).items()}
    sonuclar: dict[int, VadeliSonucu] = {}
    uyarilar: dict[str, Uyari] = {}  # başka şirketin hesabı: IBAN başına bir uyarı
    adaylar: list[_Aday] = []
    for sira, satir in enumerate(satirlar):
        no = esitle(satir.iban)
        hs = hesaplar.get(no)
        if hs is None:
            if no in baska:
                uyarilar.setdefault(no, Uyari("baska_sirketin_hesabi", f"{liste_dosyasi} ({no} → {baska[no]})".strip()))
            else:
                sonuclar[sira] = _sonuc(satir, None, "listede_olmayan_hesap", "vadeli_listede_olmayan_hesap", {"iban": no})
            continue
        if satir.vade_tarihi != gun:
            sonuclar[sira] = _sonuc(satir, hs.hesap, "incelenmeli", "vadeli_vade_gunu_farkli",
                                    {"vade": satir.vade_tarihi.isoformat(), "gun": gun.isoformat()})
            continue
        tbase = _tbase_denetimi(satir, hs.hesap)
        belge = _belge_denetimi(satir, hs)
        if isinstance(belge, VadeliSonucu):
            sonuclar[sira] = tbase or belge  # T-Base'in kendi hesabı ekstreden önce söylenir
            continue
        adaylar.append(_Aday(sira, satir, hs, belge, _tam_girisler(satir, belge, gun), tbase))
    sonuclar |= _eslestir(adaylar, gun)
    return VadeliGunSonucu(gun, tuple(sonuclar[k] for k in sorted(sonuclar)), tuple(uyarilar.values()))
