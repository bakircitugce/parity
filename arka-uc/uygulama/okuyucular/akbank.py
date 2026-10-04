"""
Akbank "Ticari Mevduat Hesap Özeti / Commercial Deposit Account Statement" PDF okuyucusu (T-53) — şirket başına günlük PDF,
ÇOK HESAPLI (2–5 sayfa). Metin katmanı kodlu bitmap yazı tipidir (Type3, ToUnicode yok): metin çıkmaz, belge GÖRÜNTÜDEN okunur (ocr.py).
Gerçek örnek: 05.08.2026, 5 sayfa, 139 hareket satırı (depoda değil). Alan okuyucuları (tarih, para birimi, IBAN, sütun, sayı, hareket)
akbank_alanlar.py'de; burada belgenin akışı ve hesap başına sonuç.

Yapı (OCR satırları): "Tarih/Date: 05.08.2026" (belgenin günü; Period: Günlük — bütün hareketler o gündür), sonra hesap blokları:
"Şube Adı-Kodu: … / Döviz Türü: TL …" (yeni hesap; para birimi), "Hesap No: …", "IBAN No: TR.. .... …", sütun başlığı "Tarih/Date
Valör/V. Date Tutar/Amount Bakiye/Balance Açıklama/Description", "###,###.## Devr. Bakiye/Balance Forward" (açılış), hareket satırları
"gg.aa.yyyy gg.aa.yyyy ±tutar bakiye açıklama" (İngilizce yazım: 1,234,567.89), sayfa geçişinde "… Hesap No-Döviz Türü: …-TL IBAN No: …"
(aynı hesabın devamı). Yasal metin, adres, parantezli İngilizce etiketler, altlık atlanır.
- Her hesap ayrı Ekstre: açılış Devr. Bakiye, kapanış son satırın bakiyesi (hareketsiz hesapta açılış), bakiye zinciri açılıştan
  denetlenir (OCR hatası zinciri koparır → o hesap OKUNAMADI, sessiz yanlış okuma yok).
- HESAP BAŞINA KISMİ SONUÇ (T-122): bir hesabın bir satırı okunamazsa yalnız O hesap düşer — ötekiler ekstre olur, okunamayan hesap
  `KismiHata` (IBAN ya da hesap no, satır, kod, neden) ile günün uyarısına gider ("hesap_okunamadi"). Düşen hesabın kalan satırları
  okunmaz; yalnız kimliği (Hesap No, IBAN) toplanır ki uyarı "hangi hesap" diyebilsin. 🔴 T-53 açığı, T-117'de gerçek belgede yine
  görüldü: 7 hesaplık PDF'te bir hücre okunamayınca 7 hesap birden OKUNAMADI oluyordu. Belge düzeyindeki hata (tarih satırı yok,
  hesap bloğu yok, devam başlığı açık hesapsız) yine belgenin tamamını düşürür; hiçbir hesap okunamadıysa da belge OKUNAMADI
  (ekstre.sonuclastir; okuyucu doğrudan çağrılsa da aynı hata).
- Kaynak: satır = sayfadaki OCR satırı, sütun = sayfa. Banka ipucu "AKBANK". Bankanın toplamları belgede yok.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from . import akbank_alanlar as alanlar
from . import ocr
from .ekstre import Ekstre, Kaynak, KismiHata, OkumaSonucu, bakiye_zincirini_denetle, sonuclastir
from .ocr_sayfa import TANIMA_SATIRI
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "akbank_ocr", 1
BANKA, BANKA_KODU = "Akbank", "AKBANK"
_BASLIK = "ticari mevduat hesap ozeti"
_TUTAR, _tutar = alanlar.TUTAR, alanlar.tutar  # testler/test_ocr.py bu adlarla kullanıyor (alanlar T-122'de ayrıldı)


@dataclass
class _Hesap:
    sira: int  # belgedeki hesap bloğu sırası (kimlik okunamadıysa uyarıda "#sıra")
    para_birimi: str
    para_kaynak: Kaynak
    hesap_no: str = ""
    iban: str = ""
    iban_kaynak: Kaynak | None = None
    acilis: Decimal | None = None
    acilis_kaynak: Kaynak | None = None
    hareketler: list = field(default_factory=list)  # type: ignore[type-arg]
    hata: OkumaHatasi | None = None  # T-122: hesabın ilk okuma hatası; doluysa kalan satırları okunmaz

    def kimlik(self) -> str:
        return self.iban or self.hesap_no or f"#{self.sira}"


def _satirli(hata: OkumaHatasi, s: ocr.OcrSatir) -> OkumaHatasi:
    """Hatanın satırı bilinmiyorsa hata hangi OCR satırında çıktıysa o (kısmi hatanın "hangi satır"ı)."""
    if hata.satir is None:
        hata.satir = s.no
    return hata


class AkbankOcr:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[ocr.OcrSatir]) -> bool:
        duzler = [duz_yazi(s.metin) for s in satirlar[:TANIMA_SATIRI]]  # tespit belgenin yalnız bu kadarını okur (T-58)
        return any(_BASLIK in d for d in duzler) and any(d.startswith("iban no") for d in duzler)

    def oku(self, goruntuler: list, satirlar: list[ocr.OcrSatir]) -> OkumaSonucu:  # type: ignore[type-arg]
        belge_tarihi, tarih_kaynak = alanlar.belge_tarihi(satirlar)
        hesaplar: list[_Hesap] = []
        sutunlar: alanlar.Sutunlar | None = None
        for s in satirlar:
            duz = duz_yazi(s.metin)
            resim = goruntuler[s.sayfa - 1]
            if duz.startswith("sube adi-kodu") and "hesap no-doviz" in duz:  # sayfa geçişi: aynı hesabın devamı
                if not hesaplar:
                    raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no}: hesap devam başlığı ama açık hesap yok")
                continue
            if duz.startswith("sube adi-kodu") and "doviz turu" in duz:  # yeni hesap bloğu
                hesaplar.append(self._yeni_hesap(len(hesaplar) + 1, s))
                continue
            if not hesaplar:
                continue  # belge başlığı, müşteri adı, adres
            hesap = hesaplar[-1]
            if hesap.hata is not None:  # bu hesap okunamadı: satırları okunmaz, yalnız kimliği toplanır (uyarı "hangi hesap" desin)
                self._kimlik_satiri(resim, s, duz, hesap)
                continue
            try:
                sutunlar = self._hesap_satiri(resim, s, duz, hesap, sutunlar, belge_tarihi)
            except OkumaHatasi as hata:  # T-122: yalnız bu hesap düşer, ötekiler devam
                hesap.hata = _satirli(hata, s)
        if not hesaplar:
            raise OkumaHatasi("deger", "hesap bloğu bulunamadı ('Şube Adı-Kodu … Döviz Türü' satırı yok)")
        ekstreler: list[Ekstre] = []
        kismi: list[KismiHata] = []
        for h in hesaplar:
            if h.hata is None:
                try:
                    ekstreler.append(self._ekstre(h, belge_tarihi, tarih_kaynak))
                    continue
                except OkumaHatasi as hata:
                    h.hata = hata
            kismi.append(KismiHata(h.kimlik(), h.hata.satir, h.hata.kod, str(h.hata)))
        return sonuclastir(AD, OkumaSonucu(tuple(ekstreler), tuple(kismi)))  # hiç hesap okunamadıysa OkumaHatasi (belge OKUNAMADI)

    @staticmethod
    def _yeni_hesap(sira: int, s: ocr.OcrSatir) -> _Hesap:
        """Hesap bloğunun ilk satırı: para birimi okunamazsa hesap daha başta düşer (kimliği sonraki satırlardan toplanır)."""
        hesap = _Hesap(sira, "", alanlar.kaynak(s))
        try:
            hesap.para_birimi = alanlar.para_birimi(s)
        except OkumaHatasi as hata:
            hesap.hata = _satirli(hata, s)
        return hesap

    @staticmethod
    def _kimlik_satiri(resim, s: ocr.OcrSatir, duz: str, hesap: _Hesap) -> None:  # type: ignore[no-untyped-def]
        """Düşmüş hesabın kimlik satırları (Hesap No, IBAN). Buradaki okuma hatası yutulur: hesabın hatası zaten kayıtlı, kimlik yalnız
        uyarının 'hangi hesap' kısmı için; okunamazsa "#sıra" yazılır."""
        try:
            if duz.startswith("hesap no") and not hesap.hesap_no:
                hesap.hesap_no = alanlar.hesap_no(s)
            elif duz.startswith("iban no") and not hesap.iban:
                hesap.iban = alanlar.iban_oku(resim, s)
        except OkumaHatasi:
            pass

    @staticmethod
    def _hesap_satiri(resim, s: ocr.OcrSatir, duz: str, hesap: _Hesap, sutunlar: alanlar.Sutunlar | None,  # type: ignore[no-untyped-def]
                      belge_tarihi: date) -> alanlar.Sutunlar | None:
        """Hesap bloğunun bir satırı hesaba işlenir; güncel sütun başlıkları döner (başlık satırında yenilenir)."""
        if duz.startswith("hesap no") and not hesap.hesap_no:
            hesap.hesap_no = alanlar.hesap_no(s)
            return sutunlar
        if duz.startswith("iban no"):
            hesap.iban, hesap.iban_kaynak = alanlar.iban_oku(resim, s), alanlar.kaynak(s)
            return sutunlar
        yeni_sutunlar = alanlar.sutunlar(s) if duz.startswith("tarih") else None
        if yeni_sutunlar:
            return yeni_sutunlar
        if "devr. bakiye" in duz or "balance forward" in duz:
            if sutunlar is None:
                raise OkumaHatasi("baslik", f"sayfa {s.sayfa} satır {s.no}: açılış satırından önce sütun başlığı yok")
            hesap.acilis, hesap.acilis_kaynak = alanlar.sayi(resim, s, sutunlar, "bakiye", "tutar"), alanlar.kaynak(s)
            return sutunlar
        if alanlar.hareket_gibi(s):
            if sutunlar is None:
                raise OkumaHatasi("baslik", f"sayfa {s.sayfa} satır {s.no}: hareket satırından önce sütun başlığı yok")
            hareket = alanlar.hareket(resim, s, sutunlar, belge_tarihi, len(hesap.hareketler) + 1)
            onceki = hesap.hareketler[-1].bakiye if hesap.hareketler else hesap.acilis
            if onceki is not None and hareket.bakiye is not None and onceki + hareket.tutar != hareket.bakiye:
                # OCR yazımı geçerli ama yanlış bir sayı okumuş olabilir (6 → 60): iki hücre görüntüden yeniden okunur; zincir yine
                # tutmazsa hesap OKUNAMADI (ekstre.bakiye_zincirini_denetle) — tahminle düzeltme yok
                hareket = alanlar.hareket(resim, s, sutunlar, belge_tarihi, hareket.sira, zorla=True)
            hesap.hareketler.append(hareket)
        return sutunlar

    @staticmethod
    def _ekstre(h: _Hesap, belge_tarihi: date, tarih_kaynak: Kaynak) -> Ekstre:
        if not h.iban:
            raise OkumaHatasi("deger", f"hesap bloğunda IBAN yok (sayfa {h.para_kaynak.sutun} satır {h.para_kaynak.satir} bloğu)")
        if h.acilis is None:  # hesabın kimliği kısmi hatada ayrıca durur (T-122): cümle IBAN'ın tamamını taşımaz
            raise OkumaHatasi("deger", f"'Devr. Bakiye' (açılış) satırı yok (sayfa {h.para_kaynak.sutun} satır {h.para_kaynak.satir} bloğu)")
        h.hareketler = ocr.bakiyeyi_turet(h.hareketler, h.acilis)  # okunamayan bakiye (None) önce: tanıklı türetme ya da OKUNAMADI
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
