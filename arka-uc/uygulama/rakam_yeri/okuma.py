"""
Rakamın kaynağı (T-132) — belgeyi günün okumasıyla AYNI yoldan yeniden okur, ekstreyi ve alanın kaynağını (satır/sayfa) bulur,
türetilmiş değerleri ayırır, yeri biçime göre ilgili bulucuya sorar.

- Okuma: okuyucular/ekstre.okuma_sonucu (günün okuması — mutabakat/hazirlik.dosyayi_oku — bunu kullanır). Ekstre, dosyadaki sırasıyla
  (saklanan `sira`) alınır; IBAN'ı saklananla tutmazsa (okuyucu sonradan değişmiş) aynı IBAN'lı TEK ekstre aranır, yoksa "okunamadi".
  Hareket, okuyucunun verdiği sıra numarasıyla (saklanan `sira`; dönem ekstresinin güne çekilmesi hareket ayıklasa da numara aynı kalır).
- Türetilmiş değer işaretlenmez (yanlış yer yasak; sayfa/satırlar yine gösterilir):
  · açılışın kaynağı bir hareketin satırıysa ("turetilmis"): okuyucu açılışı ilk hareketin bakiyesinden ve tutarından çıkardı
    (VakıfBank, Denizbank, Garanti döviz, Akbank hareket dökümü; Excel'de İş Bankası, Garanti). O satırda açılış yazmaz; tutar
    tesadüfen başka bir hücreye eşit olsa da orası değildir.
  · görüntüden okunan hareketin tutarı bakiye sütunundan düzeltildiyse ("duzeltilmis"; ocr.tutari_bakiyeden_duzelt açıklamaya not düşer).
- Kapanış belgede bu haliyle yoksa ve ekstre dönem ekstresiyse ("donem"): günün kapanışı dönem kapanışından, günden sonraki hareketler
  çıkarılarak hesaplandı (mutabakat/hazirlik.gune_cek).
- Süreç içi iki önbellek: belgenin okunuşu (içerik özeti + biçim; aynı belgenin öteki rakamına tıklanınca yeniden okunmaz) ve yer (özet
  + alan + değer; ekran önce yeri, sonra sayfa görüntüsünü ister). Görüntüden okunan belgede okuyucunun hücre yeniden okumaları
  (Tesseract) böylece bir kez yapılır. Özet içeriğin SHA-256'sıdır (dosya tablosunda tekil): aynı özet aynı belgedir.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal

from ..okuyucular import ekstre as ekstre_okuyucu
from ..okuyucular import pdf as pdf_okuyucu
from ..okuyucular.ekstre import Ekstre, Kaynak, OkumaSonucu
from ..okuyucular.tablo import OkumaHatasi
from . import metin_yeri, ocr_yeri, pdf_yeri
from .yer import Yer, okunamadi

_logger = logging.getLogger("parity.rakam_yeri")
# ocr.tutari_bakiyeden_duzelt'in açıklamaya düştüğü not (testler/test_rakam_yeri_metin.py bu metnin hâlâ üretildiğini denetler)
DUZELTME_NOTU = "tutar bakiye sütunundan düzeltildi"
_ONBELLEK_BOYU = 64
_OKUMA_BOYU = 8


@dataclass(frozen=True)
class Istenen:
    """Ekranın sorduğu rakam: hangi belgenin hangi ekstresinin hangi alanı, ekranda görünen değeriyle."""

    ozet: str  # dosyanın içerik özeti (önbellek anahtarı)
    bicim: str  # dosya biçimi (pdf, xlsx, mt940…)
    ekstre_sira: int
    iban: str
    alan: str  # kapanis · acilis · hareket
    deger: Decimal
    hareket_sira: int | None = None
    kayitli: tuple[int, int] | None = None  # saklanan kaynak [satır, sütun]: belge şu an okunamazsa sayfası buradan


def _ekstre(ekstreler: tuple[Ekstre, ...], sira: int, iban: str) -> Ekstre | None:
    aday = ekstreler[sira - 1] if 1 <= sira <= len(ekstreler) else None
    if aday is not None and (aday.iban == iban or not aday.iban):  # IBAN'sız belge (hesap no): hesap okumada bağlandı, sıra yeter
        return aday
    ayni = [e for e in ekstreler if e.iban == iban]
    return ayni[0] if len(ayni) == 1 else None


def _ayni_satir(a: Kaynak, b: Kaynak, bicim: str) -> bool:
    """PDF'te kaynak (satır, sayfa): ikisi de aynı olmalı; tablo ve MT940'ta (satır, sütun): satır yeter."""
    return a == b if bicim == "pdf" else a.satir == b.satir


def _alanin_kaynagi(e: Ekstre, istenen: Istenen) -> tuple[Kaynak | None, str | None]:
    """(kaynak, türetilmişse nedeni)."""
    if istenen.alan == "kapanis":
        return e.kaynaklar.get("kapanis"), None
    if istenen.alan == "acilis":
        k = e.kaynaklar.get("acilis")
        if k is not None and any(_ayni_satir(k, h.kaynak, istenen.bicim) for h in e.hareketler):
            return k, "turetilmis"
        return k, None
    h = next((h for h in e.hareketler if h.sira == istenen.hareket_sira), None)
    if h is None:
        return None, None
    return h.kaynak, ("duzeltilmis" if DUZELTME_NOTU in h.aciklama else None)


def _konum(icerik: bytes, bicim: str, okuyucu: str, k: Kaynak, deger: Decimal) -> Yer:
    if bicim != "pdf":
        return metin_yeri.bul(icerik, bicim, k.satir, k.sutun, deger)
    metinli = {f"{o.ad}/{o.surum}": o for o in pdf_okuyucu.okuyucular()}
    if okuyucu in metinli:
        return pdf_yeri.bul(icerik, k.sutun, k.satir, metinli[okuyucu].duzen, deger)
    if okuyucu in {f"{o.ad}/{o.surum}" for o in pdf_okuyucu.ocr_okuyucular()}:
        return ocr_yeri.bul(icerik, k.sutun, k.satir, deger)
    return okunamadi(k.sutun, pdf_yeri.sayfa_sayisi(icerik))  # bilinmeyen okuyucu: hangi metin kipiyle okunduğu bilinmez


def _okunamadi(icerik: bytes, istenen: Istenen) -> Yer:
    """Belge şu an aynı biçimde okunamıyor: PDF'te saklanan kaynağın sayfası işaretsiz, öteki biçimlerde satırları işaretsiz."""
    if istenen.kayitli is None:
        return okunamadi()
    satir, sutun = istenen.kayitli
    if istenen.bicim == "pdf":
        sayisi = pdf_yeri.sayfa_sayisi(icerik)
        return okunamadi(sutun if sayisi and 1 <= sutun <= sayisi else None, sayisi)
    return metin_yeri.bul(icerik, istenen.bicim, satir, sutun, istenen.deger).isaretsiz("okunamadi")


_okumalar: OrderedDict[tuple[str, str], OkumaSonucu | OkumaHatasi] = OrderedDict()
# T-166 incelemesi: geniş PDFium kilidi kalkınca okuma önbelleği korumasız kalmıştı — aynı belgenin iki rakamına aynı anda tıklanınca
# belge iki kez okunurdu (görüntüden okunan belgede hücre yeniden okumaları ikiye katlanır). Belge başına kilit: aynı belge bir kez
# okunur, başka belgeler ve önbellekteki belgeler beklemez. Sözlükler _sozluk_kilidi ile, yalnız kısa anlarda tutulur. Belge kilidi
# altındayken PDFium kilidi alınabilir; tersi hiçbir yerde yok (kilitlenme olmaz).
_sozluk_kilidi = threading.Lock()


class _BelgeKilidi:
    """Bir belgenin okuma kilidi ve onu tutan / bekleyen istek sayısı (sayı sıfıra inince sözlükten düşer: sözlük büyümez)."""

    __slots__ = ("kilit", "kullanan")

    def __init__(self) -> None:
        self.kilit, self.kullanan = threading.Lock(), 0


_belge_kilitleri: dict[tuple[str, str], _BelgeKilidi] = {}


def _okuma(icerik: bytes, istenen: Istenen) -> OkumaSonucu:
    """Belgenin günün okumasıyla aynı yoldan okunuşu; aynı belgenin öteki rakamı için yeniden okunmaz (en çok _OKUMA_BOYU belge;
    görüntüden okunan çok hesaplı belgede okuyucunun hücre yeniden okumaları saniyeler sürer). Okunamama da hatırlanır."""
    anahtar = (istenen.ozet, istenen.bicim)
    with _sozluk_kilidi:
        belge = _belge_kilitleri.setdefault(anahtar, _BelgeKilidi())
        belge.kullanan += 1
    try:
        with belge.kilit:
            with _sozluk_kilidi:
                sonuc = _okumalar.get(anahtar)
                if sonuc is not None:
                    _okumalar.move_to_end(anahtar)
            if sonuc is None:
                try:
                    sonuc = ekstre_okuyucu.okuma_sonucu(icerik, istenen.bicim)
                except OkumaHatasi as hata:
                    sonuc = hata
                with _sozluk_kilidi:
                    _okumalar[anahtar] = sonuc
                    while len(_okumalar) > _OKUMA_BOYU:
                        _okumalar.popitem(last=False)
    finally:
        with _sozluk_kilidi:
            belge.kullanan -= 1
            if belge.kullanan == 0:
                del _belge_kilitleri[anahtar]
    if isinstance(sonuc, OkumaHatasi):
        raise OkumaHatasi(sonuc.kod, str(sonuc), sonuc.satir)
    return sonuc


def yer_bul(icerik: bytes, istenen: Istenen) -> Yer:
    """Rakamın yeri (dosya başındaki adımlar). Okunamayan belge — okuyucu hatası ya da çökmesi — "okunamadi"dır (günün okumasındaki
    gibi: mutabakat/hazirlik.dosyayi_oku); bu dosyanın kendi hatası 500 olur (gizlenmez)."""
    try:
        sonuc = _okuma(icerik, istenen)
    except OkumaHatasi as hata:
        _logger.warning("rakamın yeri: belge yeniden okunamadı (%s)", hata.kod)
        return _okunamadi(icerik, istenen)
    except Exception:  # noqa: BLE001 — okuyucu beklenmedik hatayla çöktü: günün okumasında da belge insana düşer, burada yer gösterilmez
        _logger.exception("rakamın yeri: okuyucu çöktü (%s)", istenen.bicim)
        return _okunamadi(icerik, istenen)
    e = _ekstre(sonuc.ekstreler, istenen.ekstre_sira, istenen.iban)
    kaynak, neden = (None, None) if e is None else _alanin_kaynagi(e, istenen)
    if e is None or kaynak is None:
        _logger.warning("rakamın yeri: ekstre ya da alanın kaynağı yeniden okumada yok (%s)", istenen.alan)
        return _okunamadi(icerik, istenen)
    yer = _konum(icerik, istenen.bicim, e.okuyucu, kaynak, istenen.deger)
    if neden is not None:
        return yer.isaretsiz(neden)
    if yer.neden == "bulunamadi" and istenen.alan == "kapanis" and e.donem_basi is not None and e.kapanis != istenen.deger:
        return yer.isaretsiz("donem")
    return yer


_onbellek: OrderedDict[Istenen, Yer] = OrderedDict()
_kilit = threading.Lock()
# PDFium iş parçacığına dayanıklı değildir: süreç çapında TEK kilit okuyucular/pdfium_kilidi.py'de (T-166). Eskiden bu paketin kendi
# kilidiydi ve okuma yolunu (ocr) kapsamıyordu. PDFium'a dokunan yerler (pdf_yeri, resim, ocr) kilidi kendileri alır.


def yer_bul_onbellekli(icerik: bytes, istenen: Istenen) -> Yer:
    """yer_bul, süreç içi önbellekle (en çok _ONBELLEK_BOYU; en eski düşer). Aynı özet aynı içeriktir (dosya tablosunda tekil)."""
    with _kilit:
        if istenen in _onbellek:
            _onbellek.move_to_end(istenen)
            return _onbellek[istenen]
    yer = yer_bul(icerik, istenen)  # PDFium çağrıları kendi içlerinde kilitli (T-166); görüntüden okuma başkalarını bekletmez
    with _kilit:
        _onbellek[istenen] = yer
        while len(_onbellek) > _ONBELLEK_BOYU:
            _onbellek.popitem(last=False)
    return yer
