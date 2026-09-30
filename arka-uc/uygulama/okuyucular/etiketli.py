"""
Etiketli ekstre okuyucusu (T-12) — "Etiket | Değer" satırları ve bir hareket tablosundan oluşan Excel/CSV düzeni
(örnek banka biçimi, T-09; gerçek bankalar gelince her biri kendi okuyucusunu alır).

- Etiket satırın ilk dolu hücresidir, değeri sağındaki ilk dolu hücre. Tanınan etiketler: IBAN, Para Birimi, Ekstre
  Tarihi, Açılış Bakiyesi, Toplam Borç, Toplam Alacak, Kapanış Bakiyesi (İngilizce karşılıklarıyla).
- Hareket tablosu "İşlem Tarihi … Tutar …" başlığıyla başlar; boş satırda ya da bir etiket satırında biter.
- Etiket ve kolon adları büyük/küçük harf ve Türkçe İ/ı farkı gözetilmeden karşılaştırılır.
- Banka adı belgenin ilk dolu hücresidir (yalnız bilgi; hesap IBAN'la eşleşir).
- Metin tutarların yazımı belgenin tek anlamlı değerlerinden bulunur; sayı hücreleri kesin çevrilir (tablo.py).
- Bir etiket belgede birden çok kez geçiyorsa (ör. altta ikinci bir "Kapanış Bakiyesi") hepsi okunur; değerleri
  çelişirse belge OKUNAMADI (hangisinin doğru olduğu tahmin edilmez). 🔴 GPT incelemesi (27.09.2026, S1): önce ilk
  etiket sessizce alınıyordu; belgede açık çelişki varken OK çıkabiliyordu.
"""

from __future__ import annotations

from .. import iban
from .ekstre import Ekstre, Hareket, Kaynak
from .tablo import OkumaHatasi, bos_mu, etiket_yazimi, metin, tarih_hucresi, tutar_bicimi_sec, tutar_hucresi

_norm = etiket_yazimi  # karşılaştırma yazımı (tablo.py; İş Bankası okuyucusuyla ortak)


_ETIKETLER = {_norm(ad): alan for ad, alan in {
    "IBAN": "iban", "Para Birimi": "para_birimi", "Döviz Cinsi": "para_birimi", "Currency": "para_birimi",
    "Ekstre Tarihi": "tarih", "Statement Date": "tarih", "Açılış Bakiyesi": "acilis", "Devreden Bakiye": "acilis",
    "Opening Balance": "acilis", "Toplam Borç": "borc", "Total Debit": "borc", "Toplam Alacak": "alacak",
    "Total Credit": "alacak", "Kapanış Bakiyesi": "kapanis", "Gün Sonu Bakiyesi": "kapanis", "Closing Balance": "kapanis",
}.items()}
_HAREKET_KOLONLARI = {_norm(ad): alan for ad, alan in {
    "İşlem Tarihi": "islem_tarihi", "Transaction Date": "islem_tarihi", "Valör": "valor", "Value Date": "valor",
    "Açıklama": "aciklama", "Description": "aciklama", "Referans": "referans", "Reference": "referans",
    "Tutar": "tutar", "Amount": "tutar", "Bakiye": "bakiye", "Balance": "bakiye",
}.items()}
_ZORUNLU = {"iban": "IBAN", "tarih": "Ekstre Tarihi", "para_birimi": "Para Birimi", "kapanis": "Kapanış Bakiyesi"}
_TUTAR_ALANLARI = ("acilis", "borc", "alacak", "kapanis")


def _dolu(satir: list[object]) -> list[tuple[int, object]]:
    return [(k, h) for k, h in enumerate(satir) if not bos_mu(h)]


class EtiketliEkstre:
    ad = "etiketli_ekstre"
    surum = 1

    def uygun_mu(self, satirlar: list[list[object]]) -> bool:
        etiketler = {_ETIKETLER.get(_norm(metin(d[0][1]))) for s in satirlar[:60] if (d := _dolu(s))}
        return {"iban", "kapanis"} <= etiketler

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre]:
        tekrarlar: dict[str, list[tuple[Kaynak, object]]] = {}  # etiket → belgedeki BÜTÜN geçişleri
        baslik_satiri, kolonlar = None, {}
        for i, satir in enumerate(satirlar):
            dolu = _dolu(satir)
            if not dolu:
                continue
            adlar = {_HAREKET_KOLONLARI.get(_norm(metin(h))): k for k, h in dolu}
            if baslik_satiri is None and "tutar" in adlar and "islem_tarihi" in adlar:
                baslik_satiri, kolonlar = i, {alan: k for alan, k in adlar.items() if alan}
                continue
            alan = _ETIKETLER.get(_norm(metin(dolu[0][1])))
            if alan and len(dolu) > 1:
                tekrarlar.setdefault(alan, []).append((Kaynak(i + 1, dolu[1][0] + 1), dolu[1][1]))
        etiket = {alan: gecisler[0] for alan, gecisler in tekrarlar.items()}
        for alan, gorunen in _ZORUNLU.items():
            if alan not in etiket:
                raise OkumaHatasi("deger", f"'{gorunen}' belgede bulunamadı")
        hareket_satirlari = self._hareket_satirlari(satirlar, baslik_satiri)
        bicim = tutar_bicimi_sec([d for a in _TUTAR_ALANLARI for _, d in tekrarlar.get(a, [])] +
                                 [s[kolonlar[a]] for _, s in hareket_satirlari for a in ("tutar", "bakiye") if a in kolonlar and kolonlar[a] < len(s)])
        self._celiski_var_mi(tekrarlar, bicim)
        tutar = lambda alan: tutar_hucresi(etiket[alan][1], bicim) if alan in etiket else None  # noqa: E731
        try:
            hesap = iban.dogrula(metin(etiket["iban"][1]))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        para_birimi = metin(etiket["para_birimi"][1]).upper()
        if len(para_birimi) != 3 or not para_birimi.isascii() or not para_birimi.isalpha():
            raise OkumaHatasi("deger", f"para birimi okunamadı: '{para_birimi[:10]}'")
        kapanis = tutar("kapanis")
        if kapanis is None:
            raise OkumaHatasi("deger", "kapanış bakiyesi boş")
        banka = next((metin(h) for s in satirlar for _, h in _dolu(s)), "")
        return [Ekstre(
            okuyucu=f"{self.ad}/{self.surum}", banka=banka, iban=hesap, tarih=tarih_hucresi(etiket["tarih"][1]),
            para_birimi=para_birimi, acilis=tutar("acilis"), kapanis=kapanis,
            hareketler=tuple(self._hareket(sira, i, s, kolonlar, bicim) for sira, (i, s) in enumerate(hareket_satirlari, start=1)),
            banka_borc_toplami=tutar("borc"), banka_alacak_toplami=tutar("alacak"),
            kaynaklar={alan: kaynak for alan, (kaynak, _) in etiket.items()},
        )]

    @staticmethod
    def _celiski_var_mi(tekrarlar: dict[str, list[tuple[Kaynak, object]]], bicim: str) -> None:
        """Aynı etiket birden çok kez geçiyorsa değerleri aynı olmalı; değilse belge OKUNAMADI (satırları söylenir)."""
        for alan, gecisler in tekrarlar.items():
            if len(gecisler) < 2:
                continue
            cevir = (lambda h: tutar_hucresi(h, bicim)) if alan in _TUTAR_ALANLARI else (lambda h: metin(h).upper())
            # 🔴 GPT Y1 (27.09.2026): okunamayan ikinci değer yutulup ilk değerle devam ediliyordu; tekrarın HER değeri
            # okunmak zorunda — biri okunamıyorsa belge OKUNAMADI (hata olduğu gibi yükselir)
            degerler = [cevir(h) for _, h in gecisler]
            if len({str(v) for v in degerler}) > 1:
                satirlar = ", ".join(str(k.satir) for k, _ in gecisler)
                raise OkumaHatasi("deger", f"'{alan}' belgede birden çok kez ve farklı (satır {satirlar}): "
                                           + ", ".join(str(v) for v in degerler))

    @staticmethod
    def _hareket_satirlari(satirlar: list[list[object]], baslik_satiri: int | None) -> list[tuple[int, list[object]]]:
        if baslik_satiri is None:
            return []  # hareket tablosu yok: hareketsiz belge (doğrulamada ayrıca bakılır)
        sonuc = []
        for i in range(baslik_satiri + 1, len(satirlar)):
            dolu = _dolu(satirlar[i])
            if not dolu or _ETIKETLER.get(_norm(metin(dolu[0][1]))):
                break
            sonuc.append((i, satirlar[i]))
        return sonuc

    @staticmethod
    def _hareket(sira: int, i: int, satir: list[object], kolonlar: dict[str, int], bicim: str) -> Hareket:
        hucre = lambda alan: satir[kolonlar[alan]] if alan in kolonlar and kolonlar[alan] < len(satir) else None  # noqa: E731
        tarih = lambda alan: None if bos_mu(hucre(alan)) else tarih_hucresi(hucre(alan))  # noqa: E731
        try:
            tutar = tutar_hucresi(hucre("tutar"), bicim)
            if tutar is None:
                raise OkumaHatasi("tutar", "hareket tutarı boş")
            return Hareket(sira, tarih("islem_tarihi"), tarih("valor"), metin(hucre("aciklama")), metin(hucre("referans")),
                           tutar, tutar_hucresi(hucre("bakiye"), bicim), Kaynak(i + 1, kolonlar["tutar"] + 1))
        except OkumaHatasi as hata:
            raise OkumaHatasi(hata.kod, f"{i + 1}. satırdaki hareket okunamadı: {hata}") from None


ETIKETLI = EtiketliEkstre()
