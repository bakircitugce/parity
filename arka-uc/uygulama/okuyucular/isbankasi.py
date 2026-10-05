"""
İş Bankası hesap özeti okuyucusu (T-34c) — bankanın hesap başına e-postayla gönderdiği eski Excel (.xls) "HESAP ÖZETİ" eki
(gerçek akış: docs/gercek-akis.md; maskeli gerçek örnekler: testler/ornekler/eposta/isbankasi_*.msg).

Düzen: üstte "Etiket:" → sağındaki dolu hücre çiftleri (aynı satırda iki çift olabilir: solda "IBAN:", sağda "Belge Düzenleme
Tarihi:"), ortada "Tarih/Saat · Valör · Kanal/Şube · İşlem Tutarı* · Bakiye · … · Açıklama · Referans" başlıklı hareket tablosu,
altta tek hücreli dipnotlar.
- IBAN "IBAN:" etiketinden (sağlaması tutmalı).
- Kapanış ve para birimi "Mevcut Bakiye: 469,35 TL" değerinden (tutar + para birimi; "TL" → TRY). "Ürün-Döviz Tipi" para birimi
  taşımaz ("Vadesiz Hesap"); "Net Bakiye" (blokeler düşülmüş kullanılabilir tutar) okunmaz — mutabakat mevcut bakiyeyledir.
  Mevcut Bakiye belgenin DÜZENLENDİĞİ anın bakiyesidir ("Belge Düzenleme Tarihi"): belge dönem bittikten sonra düzenlendiyse ve
  ikisi ayrışıyorsa dönemin kapanışı son hareketin bakiyesidir (ekstre.donem_sonrasi_kapanis; 🔴 gerçek 04.03.2026 özeti).
- Tarih "Sorgulama Kriterleri: Tarih Aralığı: 05.08.2026 08:00-06.08.2026 07:59" döneminden. Bankanın günü sabah 08:00'de başlar,
  ertesi sabah 07:59'da biter; ekstre DÖNEMİN BAŞLADIĞI güne aittir (06.08 sabahı gelen belge 05.08'in banka bakiyesidir — Tuğçe'nin
  akışı, T-38 kararı). Aynı gün içinde başlayıp biten dönem o güne. Bunların dışında birden çok günü kapsayan dönem OKUNAMADI:
  hangi güne ait olduğu tahmin edilmez. (Ertesi sabah 08:00'den önceki hareketler belgede kalır; SAP o günü kapatmış olduğundan
  fark çıkar ve nedeniyle görünür — gerçek örnek gelince bakılır.)
- Hareketler tablo sırasıyla: "İşlem Tutarı*" işaretli (− çıkış), "Bakiye" işlem sonrası bakiye, "Tarih/Saat" 05/08/2026-14:30:08.
  🔴 T-151 (28.02.2026, 3 aylık Excel): banka tabloyu YENİDEN ESKİYE de yazar. İlk hareketin anı (tarih + saat) sonuncudan yeniyse
  tablo ters çevrilir (en eski önde); zincir yine her satırda tutmalı — tutmazsa OKUNAMADI. Anlar eşitse sıra olduğu gibi kalır.
- Çok sayfalı Excel'de her sayfa bir hesaptır (T-151; `cok_sayfali`, ekstre.okuma_sonucu): her sayfa ayrı okunur.
  Belgede açılış bakiyesi yazmaz: açılış = ilk hareketin bakiyesi − tutarı (bankanın kendi bakiye sütunundan); hareketsiz belgede
  açılış = kapanış (dönemde hareket olmadığını belgenin kendisi söyler; önceki günle süreklilik denetimi bağımsız kanıt olarak
  kalır). Bakiye zinciri her satırda tutmalı (önceki bakiye + tutar = bakiye); tutmazsa OKUNAMADI (satır söylenir) — sırası bozuk
  ya da satırı eksik tablo tahminle okunmaz (ekstre.bakiye_zincirini_denetle). Son bakiye = "Mevcut Bakiye" eşitliği doğrulamada bakılır
  (açılış + hareketler = kapanış) — dönemden sonra düzenlenmiş belgede kapanış son hareketin bakiyesi olduğundan bu eşitlik zincirden gelir.
- Sayı hücreleri Excel'in ikili sayısıdır, kesin çevrilir (tablo.excel_sayisi); metin tutarlar Türkçe yazımdır, İngilizce yazım OKUNAMADI.
- Bir etiket birden çok kez ve farklı değerle geçiyorsa OKUNAMADI (etiketli okuyucusuyla aynı kural; GPT S1, 27.09.2026).
- Bankanın borç/alacak toplamı belgede yoktur (doğrulamada "yapılamadı", zorunlu değil).
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu, donem_sonrasi_kapanis
from .tablo import OkumaHatasi, bos_mu, etiket_yazimi, metin, tarih_hucresi, tutar_bicimi_sec, tutar_hucresi

AD, SURUM = "isbankasi_hesap_ozeti", 1
BANKA = "Türkiye İş Bankası"
_BASLIK = etiket_yazimi("HESAP ÖZETİ")
_ETIKETLER = {etiket_yazimi(ad): alan for ad, alan in {"IBAN": "iban", "Mevcut Bakiye": "kapanis", "Sorgulama Kriterleri": "donem"}.items()}
_GORUNEN = {"iban": "IBAN", "kapanis": "Mevcut Bakiye", "donem": "Sorgulama Kriterleri"}
_KOLONLAR = {etiket_yazimi(ad): alan for ad, alan in {
    "Tarih/Saat": "islem_tarihi", "Valör": "valor", "İşlem Tutarı*": "tutar", "İşlem Tutarı": "tutar", "Bakiye": "bakiye",
    "Açıklama": "aciklama", "Referans": "referans",
}.items()}
_ZORUNLU_KOLONLAR = {"islem_tarihi", "tutar", "bakiye"}
_DONEM = re.compile(r"(\d{2}\.\d{2}\.\d{4})\s+(\d{2}):(\d{2})\s*-\s*(\d{2}\.\d{2}\.\d{4})\s+(\d{2}):(\d{2})")
_TARIH_SAAT = re.compile(r"^(\d{2})/(\d{2})/(\d{4})(?:-\d{2}:\d{2}:\d{2})?$")
_AN = re.compile(r"^(\d{2})/(\d{2})/(\d{4})-(\d{2}):(\d{2}):(\d{2})$")
_BAKIYE = re.compile(r"^(?P<tutar>.+?)\s*(?P<pb>[A-Za-z]{2,3})$")


def _dolu(satir: list[object]) -> list[tuple[int, object]]:
    return [(k, h) for k, h in enumerate(satir) if not bos_mu(h)]


def _etiketler(satirlar: list[list[object]]) -> dict[str, list[tuple[Kaynak, object]]]:
    """Etiket → belgedeki BÜTÜN geçişleri (kaynak, değer). Değer, etiketin sağındaki ilk dolu hücredir (kendisi etiket değilse)."""
    tekrarlar: dict[str, list[tuple[Kaynak, object]]] = {}
    for i, satir in enumerate(satirlar):
        dolu = _dolu(satir)
        for j, (_, hucre) in enumerate(dolu):
            alan = _ETIKETLER.get(etiket_yazimi(metin(hucre)))
            if alan and j + 1 < len(dolu) and not _ETIKETLER.get(etiket_yazimi(metin(dolu[j + 1][1]))):
                tekrarlar.setdefault(alan, []).append((Kaynak(i + 1, dolu[j + 1][0] + 1), dolu[j + 1][1]))
    return tekrarlar


def _celiski_var_mi(tekrarlar: dict[str, list[tuple[Kaynak, object]]]) -> None:
    for alan, gecisler in tekrarlar.items():
        degerler = {metin(h).upper() for _, h in gecisler}
        if len(degerler) > 1:
            satirlar = ", ".join(str(k.satir) for k, _ in gecisler)
            raise OkumaHatasi("deger", f"'{_GORUNEN[alan]}' belgede birden çok kez ve farklı (satır {satirlar}): " + ", ".join(sorted(degerler)))


def _donem_gunu(yazi: str) -> tuple[date, date | None]:
    """(gün, dönem başı): aynı gün içindeki dönem o gün; sabah başlayıp ertesi sabah daha erken saatte biten dönem (bankanın
    08:00–07:59 günü) başladığı gün; iki günden uzun dönem ay sonu ekstresidir (01.05 00:00 – 31.05 23:59, T-115) → dönemin son günü
    ve dönem başı (ekstre.donem_cozumu). 24 saatten uzun ama iki günü geçmeyen aralık OKUNAMADI (tahmin yok)."""
    e = _DONEM.search(yazi)
    if not e:
        raise OkumaHatasi("tarih", f"dönem okunamadı: '{yazi[:60]}' (beklenen 'Tarih Aralığı: 05.08.2026 08:00-06.08.2026 07:59')")
    bas, son = tarih_hucresi(e.group(1)), tarih_hucresi(e.group(4))
    bas_saat, son_saat = (int(e.group(2)), int(e.group(3))), (int(e.group(5)), int(e.group(6)))
    if son == bas or (son == bas + timedelta(days=1) and son_saat < bas_saat):
        return bas, None
    if son >= bas + timedelta(days=2):
        return donem_cozumu(bas, son)
    raise OkumaHatasi("tarih", f"dönem birden çok günü kapsıyor ({e.group(1)} {e.group(2)}:{e.group(3)} – {e.group(4)} "
                               f"{e.group(5)}:{e.group(6)}); ekstrenin hangi güne ait olduğu tahmin edilmez")


_DUZENLEME_ETIKETI = etiket_yazimi("Belge Düzenleme Tarihi")
_DUZENLEME = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})\D+(\d{2}):(\d{2})(?::(\d{2}))?")


def _duzenleme_ani(satirlar: list[list[object]]) -> datetime | None:
    """"Belge Düzenleme Tarihi:" etiketinin sağındaki ilk dolu hücre ("05.03.2026 - 09:31:12"); yoksa ya da okunamazsa None (kural
    uygulanmaz, kapanış Mevcut Bakiye kalır)."""
    for satir in satirlar:
        dolu = _dolu(satir)
        for j, (_, hucre) in enumerate(dolu):
            if etiket_yazimi(metin(hucre)) == _DUZENLEME_ETIKETI and j + 1 < len(dolu):
                e = _DUZENLEME.search(metin(dolu[j + 1][1]))
                try:
                    return datetime(int(e.group(3)), int(e.group(2)), int(e.group(1)), int(e.group(4)), int(e.group(5)),
                                    int(e.group(6) or 0)) if e else None
                except ValueError:
                    return None
    return None


def _donem_bitisi(yazi: str) -> datetime | None:
    e = _DONEM.search(yazi)
    if not e:
        return None
    son = tarih_hucresi(e.group(4))
    return datetime(son.year, son.month, son.day, int(e.group(5)), int(e.group(6)), 59)


def _bakiye(hucre: object, bicim: str) -> tuple[Decimal, str]:
    """"469,35 TL" → (tutar, para birimi kodu)."""
    yazi = metin(hucre)
    e = _BAKIYE.fullmatch(yazi)
    if not e:
        raise OkumaHatasi("deger", f"'Mevcut Bakiye' tutar ve para birimi olarak okunamadı: '{yazi[:30]}' (beklenen '469,35 TL')")
    try:
        para_birimi = para.para_birimi_kodu(e.group("pb"))
    except para.TutarHatasi as hata:
        raise OkumaHatasi("deger", str(hata)) from None
    tutar = tutar_hucresi(e.group("tutar"), bicim)
    if tutar is None:
        raise OkumaHatasi("deger", "'Mevcut Bakiye' boş")
    return tutar, para_birimi


def _tarih(hucre: object) -> date | None:
    if bos_mu(hucre):
        return None
    if isinstance(hucre, datetime):
        return hucre.date()
    if isinstance(hucre, date):
        return hucre
    yazi = metin(hucre)
    e = _TARIH_SAAT.fullmatch(yazi)
    if e:
        try:
            return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
        except ValueError:
            pass
    raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:30]}' (beklenen 05/08/2026-14:30:08)")


def _an(hucre: object, tarih: date | None) -> datetime | None:
    """Hareketin anı — yalnız tablonun sırasını anlamak için: "05/08/2026-14:30:08" saatiyle, saatsiz tarih gün başı."""
    if isinstance(hucre, datetime):
        return hucre
    e = _AN.fullmatch(metin(hucre))
    if e:
        try:
            return datetime(int(e.group(3)), int(e.group(2)), int(e.group(1)), int(e.group(4)), int(e.group(5)), int(e.group(6)))
        except ValueError:
            return None
    return datetime(tarih.year, tarih.month, tarih.day) if tarih else None


def _yazim(degerler: list[object]) -> str:
    bicim = tutar_bicimi_sec(degerler)
    if bicim == "en":
        raise OkumaHatasi("tutar", "belgede İngilizce tutar yazımı var; İş Bankası hesap özeti Türkçe yazımla gelir (469,35)")
    return bicim


def _baslik(satirlar: list[list[object]]) -> tuple[int, dict[str, int]]:
    for i, satir in enumerate(satirlar):
        kolonlar = {alan: k for k, h in _dolu(satir) if (alan := _KOLONLAR.get(etiket_yazimi(metin(h))))}
        if _ZORUNLU_KOLONLAR <= set(kolonlar):
            return i, kolonlar
    raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı (Tarih/Saat · İşlem Tutarı* · Bakiye)")


def _hareket_satirlari(satirlar: list[list[object]], baslik: int, tarih_kolonu: int) -> list[tuple[int, list[object]]]:
    """Başlığın altındaki hareket satırları; boş satır ya da tek hücreli dipnotta tablo biter. Tablo bittikten SONRA Tarih/Saat sütununda
    tarih taşıyan satır kalırsa OKUNAMADI: tablonun ortasındaki bir boşluk en yeni hareketleri sessizce düşürmesin (T-170 incelemesi —
    kapanış dönemden sonra düzenlenmiş belgede son hareketin bakiyesinden alındığı için kesik tablo başka yoldan yakalanmaz)."""
    sonuc = []
    bitis = len(satirlar)
    for i in range(baslik + 1, len(satirlar)):
        if len(_dolu(satirlar[i])) < 2:  # boş satır ya da tek hücreli dipnot: tablo bitti
            bitis = i
            break
        sonuc.append((i, satirlar[i]))
    for i in range(bitis + 1, len(satirlar)):
        hucre = satirlar[i][tarih_kolonu] if tarih_kolonu < len(satirlar[i]) else None
        try:
            tarihli = _tarih(hucre) is not None  # metin ("05/08/2026-14:30:08") ya da Excel'in tarih hücresi
        except OkumaHatasi:
            tarihli = False  # dipnot ya da başka yazı: hareket değil
        if tarihli and len(_dolu(satirlar[i])) >= 2:
            raise OkumaHatasi("deger", f"{i + 1}. satırda tablo bittikten sonra hareket satırı var (tablonun ortasında boşluk): "
                                       "hareketler eksik okunurdu", i + 1)
    return sonuc


def _hareketler(hareket_satirlari: list[tuple[int, list[object]]], kolonlar: dict[str, int], bicim: str) -> list[Hareket]:
    hareketler: list[Hareket] = []
    anlar: list[datetime | None] = []
    for sira, (i, satir) in enumerate(hareket_satirlari, start=1):
        hucre = lambda alan: satir[kolonlar[alan]] if alan in kolonlar and kolonlar[alan] < len(satir) else None  # noqa: E731
        try:
            tutar = tutar_hucresi(hucre("tutar"), bicim)
            if tutar is None:
                raise OkumaHatasi("tutar", "hareket tutarı boş")
            bakiye = tutar_hucresi(hucre("bakiye"), bicim)
            if bakiye is None:
                raise OkumaHatasi("tutar", "hareket sonrası bakiye boş")
            hareket = Hareket(sira, _tarih(hucre("islem_tarihi")), _tarih(hucre("valor")), metin(hucre("aciklama")), metin(hucre("referans")),
                              tutar, bakiye, Kaynak(i + 1, kolonlar["tutar"] + 1))
        except OkumaHatasi as hata:
            raise OkumaHatasi(hata.kod, f"{i + 1}. satırdaki hareket okunamadı: {hata}") from None
        hareketler.append(hareket)
        anlar.append(_an(hucre("islem_tarihi"), hareket.islem_tarihi))
    if len(hareketler) > 1 and anlar[0] is not None and anlar[-1] is not None and anlar[0] > anlar[-1]:
        # T-151: tablo yeniden eskiye — en eski önde olacak biçimde çevrilir; sıra numarası yeni sıradır, kaynak satırı belgedeki
        hareketler = [replace(h, sira=k) for k, h in enumerate(reversed(hareketler), start=1)]
    bakiye_zincirini_denetle(hareketler)  # ekstre.py; Garanti gövde okuyucusuyla ortak
    return hareketler


class IsBankasiHesapOzeti:
    ad = AD
    surum = SURUM
    cok_sayfali = True  # T-151: çok sayfalı Excel'de her sayfa bir hesap (ekstre.okuma_sonucu)

    def uygun_mu(self, satirlar: list[list[object]]) -> bool:
        return self.sayfa_benziyor_mu(satirlar) and {"iban", "kapanis"} <= set(_etiketler(satirlar[:60]))

    def sayfa_benziyor_mu(self, satirlar: list[list[object]]) -> bool:
        """Sayfanın üstünde "HESAP ÖZETİ" başlığı var mı. Çok sayfalı kitapta (T-151) böyle sayfa etiketleri eksik olsa da okunmaya
        çalışılır: okunamazsa o hesap "okunamayan hesap" olur, sessizce atlanmaz (ekstre._sayfa_sayfa_oku)."""
        return any(etiket_yazimi(metin(h)) == _BASLIK for s in satirlar[:60] for _, h in _dolu(s))

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre]:
        tekrarlar = _etiketler(satirlar)
        for alan, gorunen in _GORUNEN.items():
            if alan not in tekrarlar:
                raise OkumaHatasi("deger", f"'{gorunen}' belgede bulunamadı")
        _celiski_var_mi(tekrarlar)
        etiket = {alan: gecisler[0] for alan, gecisler in tekrarlar.items()}
        baslik_satiri, kolonlar = _baslik(satirlar)
        hareket_satirlari = _hareket_satirlari(satirlar, baslik_satiri, kolonlar["islem_tarihi"])
        kapanis_kaynak, kapanis_hucre = etiket["kapanis"]
        kapanis_yazisi = _BAKIYE.fullmatch(metin(kapanis_hucre))
        bicim = _yazim(([kapanis_yazisi.group("tutar")] if kapanis_yazisi else []) +
                       [s[kolonlar[a]] for _, s in hareket_satirlari for a in ("tutar", "bakiye") if kolonlar[a] < len(s)])
        kapanis, para_birimi = _bakiye(kapanis_hucre, bicim)
        try:
            hesap = iban.dogrula(metin(etiket["iban"][1]))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        tarih, donem_basi = _donem_gunu(metin(etiket["donem"][1]))
        hareketler = _hareketler(hareket_satirlari, kolonlar, bicim)
        kaynaklar = {"iban": etiket["iban"][0], "tarih": etiket["donem"][0], "para_birimi": kapanis_kaynak, "kapanis": kapanis_kaynak}
        if hareketler:
            acilis = hareketler[0].bakiye - hareketler[0].tutar  # type: ignore[operator]  # bakiye zorunlu (yukarıda)
            kaynaklar["acilis"] = Kaynak(hareketler[0].kaynak.satir, kolonlar["bakiye"] + 1)
        else:
            acilis = kapanis  # dönemde hareket yok: belge açılışın kapanışa eşit olduğunu söyler
        son = donem_sonrasi_kapanis(kapanis, hareketler, _duzenleme_ani(satirlar), _donem_bitisi(metin(etiket["donem"][1])))
        if son is not None:  # belge dönemden sonra düzenlenmiş, Mevcut Bakiye sonraki hareketleri de içeriyor
            kapanis = son.bakiye  # type: ignore[assignment]  # bakiye zorunlu (yukarıda)
            kaynaklar["kapanis"] = Kaynak(son.kaynak.satir, kolonlar["bakiye"] + 1)
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None, kaynaklar=kaynaklar, donem_basi=donem_basi,
        )]


ISBANKASI = IsBankasiHesapOzeti()
