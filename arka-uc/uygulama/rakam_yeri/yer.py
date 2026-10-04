"""
Rakamın yerinin biçimi (T-132) — bulucuların (pdf_yeri, ocr_yeri, metin_yeri) ortak sonucu ve ekrana giden JSON. Saf.

Gösterim: "sayfa" (PDF'in sayfası; ekran işaretli sayfa görüntüsünü ayrı adresten ister) · "satirlar" (MT940, metin, e-posta gövdesi,
Excel: kaynak satırın çevresindeki satırlar, hücreleriyle) · "yok" (belge şu an aynı biçimde okunamadı; gösterilecek yer yok).
İşaret: "kutu" (rakamın kendisi: PDF'te kutusu, satırlarda hücresi ya da hücredeki yazısı) · "satir" (aynı tutar okuyucunun satırında
birden çok kez geçiyor: satırın tamamı — rakam o satırdadır ama hangisi olduğu söylenmez) · "yok" (hiçbir yer işaretlenmez; `neden`
söyler). Yanlış yer işaretlemek yasaktır: emin olunmayan her durum "yok"tur.
Nedenler: bulunamadi (tutar okuyucunun satırında bu haliyle yazmıyor) · belirsiz (aynı yazım sayfada birden çok yerde, okunan yer
ayırt edilemedi) · turetilmis (açılış belgede ayrıca yazmıyor; okuyucu ilk hareketin bakiyesinden ve tutarından çıkardı) · duzeltilmis
(görüntüden okunan hareket tutarı bakiye sütunundan düzeltildi) · donem (dönem ekstresinin kapanışı bu güne hesaplandı) · okunamadi
(belge şu an aynı biçimde okunamadı ya da okuyucunun o satırı yok).
Kutu sayfa ölçüsüne göre orandır, sol üst köşeden: (x0, y0, x1, y1), 0–1; sayfa görüntüsü hangi büyüklükte çizilirse çizilsin aynı yeri
gösterir. Görüntüden okunan sayfada (`ocr`) oran OCR'ın gördüğü, yönü düzeltilmiş sayfaya göredir; resim.py de o görüntüyü çizer.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

NEDENLER = ("bulunamadi", "belirsiz", "turetilmis", "duzeltilmis", "donem", "okunamadi")


@dataclass(frozen=True)
class MetinSatiri:
    """Belgenin bir satırı: numarası (okuyucunun saydığı gibi, 1'den) ve hücreleri (MT940'ta tek hücre: satırın kendisi)."""

    no: int
    hucreler: tuple[str, ...]


@dataclass(frozen=True)
class Yer:
    gosterim: str  # sayfa · satirlar · yok
    isaret: str  # kutu · satir · yok
    neden: str | None = None
    sayfa: int | None = None
    sayfa_sayisi: int | None = None
    kutu: tuple[float, float, float, float] | None = None
    ocr: bool = False  # sayfa görüntüden okundu: çizim OCR'ın gördüğü görüntüden (resim.py)
    satirlar: tuple[MetinSatiri, ...] = ()
    kaynak_satiri: int | None = None  # okuyucunun satırı (PDF'te sayfadaki satır numarası)
    isaretli_satir: int | None = None
    isaretli_hucre: int | None = None  # 1'den; None: satırın tamamı
    isaretli_parca: tuple[int, int] | None = None  # işaretli hücrede yazının [bas, son) aralığı; None: hücrenin tamamı

    def isaretsiz(self, neden: str) -> Yer:
        """Aynı gösterim, işaretsiz: yalnız neden söylenir (sayfa ya da satırlar yine gösterilir)."""
        assert neden in NEDENLER
        return replace(self, isaret="yok", neden=neden, kutu=None, isaretli_satir=None, isaretli_hucre=None, isaretli_parca=None)

    def disari(self) -> dict[str, object]:
        """Ekrana giden biçim (camelCase); kutu 5 haneli oran."""
        return {
            "gosterim": self.gosterim, "isaret": self.isaret, "neden": self.neden, "sayfa": self.sayfa, "sayfaSayisi": self.sayfa_sayisi,
            "kutu": None if self.kutu is None else [round(v, 5) for v in self.kutu],
            "satirlar": [{"no": s.no, "hucreler": list(s.hucreler)} for s in self.satirlar] if self.gosterim == "satirlar" else None,
            "kaynakSatiri": self.kaynak_satiri, "isaretliSatir": self.isaretli_satir, "isaretliHucre": self.isaretli_hucre,
            "isaretliParca": None if self.isaretli_parca is None else list(self.isaretli_parca),
        }


def okunamadi(sayfa: int | None = None, sayfa_sayisi: int | None = None) -> Yer:
    """Belge şu an aynı biçimde okunamadı: sayfası biliniyorsa sayfa işaretsiz gösterilir, yoksa hiçbir şey."""
    return Yer("sayfa" if sayfa else "yok", "yok", "okunamadi", sayfa=sayfa, sayfa_sayisi=sayfa_sayisi)


def birlesik_kutu(kutular: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    """Kutuların hepsini içine alan kutu."""
    return (min(k[0] for k in kutular), min(k[1] for k in kutular), max(k[2] for k in kutular), max(k[3] for k in kutular))
