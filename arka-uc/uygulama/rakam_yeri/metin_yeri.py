"""
PDF olmayan belgede rakamın yeri (T-132) — MT940, düz metin (İş Bankası özeti, e-posta gövdesi), CSV ve Excel.

Görüntü yok: kaynak satırın üstünde ve altında birkaç satır (BAGLAM), hücreleriyle gösterilir. Satırlar okuyucunun gördüğü satırlardır:
tablo biçimlerinde tablo.satirlari_oku (okuyucuların ortak katmanı; kaynak = satır, sütun), MT940'ta metnin satırları (mt940.py'nin
saydığı gibi; kaynak = satır, sütun 1). İşaret:
- Kaynak hücrenin tamamı tutarı birebir tutuyorsa (Excel sayı hücresi, "1.234,56" metni) → hücre ("kutu").
- Kaynak hücrenin yazısında tutarı tutan tek yazım varsa (satırı tek hücre olan metin, MT940 ":62F:C260925TRY13000000,00") → hücre ve
  yazının aralığı ("kutu"); birden çok yazım → satırın tamamı ("satir").
- Kaynak hücrede yoksa aynı SATIRIN öteki hücrelerinde (okuyucu satırı doğru, sütunu başka gösterebilir: Ziraat Excel'inde kapanışın
  kaynağı son hareketin tutar hücresi, kapanış ise aynı satırın bakiye hücresidir): tek eşleşme → o hücre; birden çok → satır.
- Hiçbiri → işaret yok ("bulunamadi"): satırlar yine gösterilir, hiçbiri işaretlenmez (tutarı taşımayan satır "kaynak" diye boyanmaz).
Hücre yazısı: metin olduğu gibi, Excel sayısı dosyadaki ham yazımıyla ("1234.56"), tarih ISO; uzun hücre kısaltılır (işaretli hücre
hariç: aralığı bozulmasın), satır sondaki boş hücreler atılarak en çok EN_COK_HUCRE hücre (işaretli sütun her zaman içeride).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from .. import para
from ..metin import metin_coz
from ..okuyucular.tablo import HESAPLANMAMIS, HamSayi, OkumaHatasi, satirlari_oku, tutar_hucresi
from . import sayi
from .yer import MetinSatiri, Yer, okunamadi

BAGLAM = 3  # kaynak satırın üstünde ve altında gösterilen satır
EN_COK_HUCRE = 15
HUCRE_UZUNLUGU = 200


def _yazi(deger: object) -> str:
    """Hücrenin ekranda görünen yazısı."""
    if deger is None or deger is HESAPLANMAMIS:
        return ""
    if isinstance(deger, datetime):
        return deger.date().isoformat() if deger.time() == datetime.min.time() else deger.isoformat(sep=" ")
    if isinstance(deger, date):
        return deger.isoformat()
    return str(deger)  # HamSayi: dosyadaki ham yazım; metin olduğu gibi


def _tutarlari(deger: object) -> set[Decimal]:
    """Hücrenin TAMAMI bir tutarsa olası mutlak değerleri (metinde yazım belirsizse Türkçe ve İngilizce okunuşu); değilse boş."""
    if isinstance(deger, (HamSayi, int, float)) and not isinstance(deger, bool):
        try:
            tutar = tutar_hucresi(deger, "belirsiz")
            return set() if tutar is None else {abs(tutar)}
        except OkumaHatasi:
            return set()
    if not isinstance(deger, str) or not deger.strip():
        return set()
    degerler = set()
    for bicim in (None, "tr", "en"):
        try:
            degerler.add(abs(para.tutar_coz(deger.strip(), bicim)))  # type: ignore[arg-type]
        except para.TutarHatasi:
            continue
    return degerler


def _hucreler(satir: list[object], isaretli: int | None) -> tuple[str, ...]:
    yazilar = [_yazi(d) for d in satir]
    while yazilar and not yazilar[-1].strip() and len(yazilar) > (isaretli or 0):
        yazilar.pop()
    yazilar = yazilar[:max(EN_COK_HUCRE, isaretli or 0)]
    return tuple(y if i + 1 == isaretli or len(y) <= HUCRE_UZUNLUGU else y[:HUCRE_UZUNLUGU - 1] + "…" for i, y in enumerate(yazilar))


def _satirlari(icerik: bytes, bicim: str) -> list[list[object]]:
    if bicim == "mt940":
        metin = metin_coz(icerik)
        if metin is None:
            raise OkumaHatasi("dosya", "metin çözülemedi")
        return [[s.rstrip()] for s in metin.splitlines()]
    return satirlari_oku(icerik, bicim)


def _hucredekiler(hucre: object, bicim: str, deger: Decimal) -> list[tuple[int, int] | None]:
    """Hücrede tutarın geçtiği yerler: tamamıysa [None]; yoksa yazısındaki eşit yazımların [bas, son) aralıkları."""
    if bicim != "mt940" and abs(deger) in _tutarlari(hucre):
        return [None]
    yazi = _yazi(hucre)
    return [(p.bas, p.son) for p in sayi.esitler(sayi.mt940_tutarlari(yazi) if bicim == "mt940" else sayi.tutarlar(yazi), deger)]


def _isaret(satir: list[object], sutun: int, bicim: str, deger: Decimal) -> tuple[str, int | None, tuple[int, int] | None]:
    """(işaret, hücre, aralık): önce kaynak hücre, sonra aynı satırın öteki hücreleri (dosya başı)."""
    kaynak = _hucredekiler(satir[sutun - 1], bicim, deger) if 1 <= sutun <= len(satir) else []
    if len(kaynak) == 1:
        return "kutu", sutun, kaynak[0]
    if kaynak:
        return "satir", None, None
    otekiler = [(no, yer) for no, hucre in enumerate(satir, start=1) if no != sutun for yer in _hucredekiler(hucre, bicim, deger)]
    if len(otekiler) == 1:
        return "kutu", otekiler[0][0], otekiler[0][1]
    return ("satir", None, None) if otekiler else ("yok", None, None)


def bul(icerik: bytes, bicim: str, satir: int, sutun: int, deger: Decimal) -> Yer:
    """Okuyucunun (`satir`, `sutun`) hücresindeki `deger` tutarının yeri; çevresindeki satırlarla."""
    try:
        satirlar = _satirlari(icerik, bicim)
    except OkumaHatasi:
        return okunamadi()
    if not 1 <= satir <= len(satirlar):
        return okunamadi()
    isaret, hucre, parca = _isaret(satirlar[satir - 1], sutun, bicim, deger)
    pencere = tuple(MetinSatiri(no, _hucreler(satirlar[no - 1], hucre if no == satir else None))
                    for no in range(max(1, satir - BAGLAM), min(len(satirlar), satir + BAGLAM) + 1))
    if isaret == "yok":
        return Yer("satirlar", "yok", "bulunamadi", satirlar=pencere, kaynak_satiri=satir)
    return Yer("satirlar", isaret, satirlar=pencere, kaynak_satiri=satir, isaretli_satir=satir, isaretli_hucre=hucre, isaretli_parca=parca)
