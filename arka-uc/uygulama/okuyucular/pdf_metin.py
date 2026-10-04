"""
PDF metin katmanı (T-34e) — bankaların metinli PDF ekstreleri (Yapı Kredi; sırada Vakıfbank, Citi, Garanti döviz) için ortak okuma.

pypdf ile (saf Python, bağımlılığı yok, internetsiz) her sayfanın metni satır satır çıkarılır. PDF açılamıyorsa ya da şifreliyse
OkumaHatasi("dosya"). Metin katmanı yoksa (Ziraat gibi görüntü PDF) satır listesi boş döner: tanıma "bilinmiyor" der, okuma
"okuyucu_yok — PDF'te metin yok (görüntü olabilir)". Değerin yeri: Kaynak(satır = sayfadaki satır numarası, sütun = sayfa numarası).
Karşılaştırma yazımı `duz_yazi`: küçük harf, Türkçe harfler düzleştirilmiş (ş→s, ğ→g, ı/İ→i, ö→o, ü→u, ç→c), boşluklar tek —
aynı etiket PDF'te yazı tipine göre farklı kodlanabilir, test fikstürü de ASCII yazar; ikisi aynı kurala düşer.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import pypdf

from .tablo import OkumaHatasi
from .teknik_hata import teknik_hata

_TURKCE = str.maketrans({"ş": "s", "ğ": "g", "ı": "i", "ö": "o", "ü": "u", "ç": "c", "â": "a", "î": "i", "û": "u"})


def duz_yazi(yazi: str) -> str:
    """Etiket karşılaştırma yazımı: küçük harf, Türkçe harfler düz, tek boşluk."""
    for harf in ("İ", "I"):
        yazi = yazi.replace(harf, "i")
    return " ".join(yazi.casefold().translate(_TURKCE).split())


@dataclass(frozen=True)
class Satir:
    sayfa: int  # 1'den
    no: int  # sayfadaki satır numarası (1'den; boş satırlar sayılır, listeye alınmaz)
    metin: str  # kırpılmış


def satirlar(icerik: bytes, duzen: bool = False) -> list[Satir]:
    """PDF'in dolu satırları sayfa sırasıyla. Açılamıyorsa/şifreliyse OkumaHatasi("dosya"); metin katmanı yoksa boş liste.
    `duzen=True`: sayfadaki yerleşime göre (sütunlar boşlukla hizalı) — düz akışta satırları birbirine yapışan belgeler için (Citi)."""
    try:
        okuyucu = pypdf.PdfReader(io.BytesIO(icerik))
        if okuyucu.is_encrypted:
            raise OkumaHatasi("dosya", "PDF şifreli; şifresiz kopya gerekli")
        cikti: list[Satir] = []
        for sayfa_no, sayfa in enumerate(okuyucu.pages, start=1):
            metin = (sayfa.extract_text(extraction_mode="layout") if duzen else sayfa.extract_text()) or ""
            for no, satir in enumerate(metin.splitlines(), start=1):
                if satir.strip():
                    cikti.append(Satir(sayfa_no, no, satir.strip()))
        return cikti
    except OkumaHatasi:
        raise
    except Exception as hata:  # bozuk ya da PDF olmayan içerik (pypdf birçok özel hata türü fırlatır)
        raise teknik_hata("pdf_acilamadi", hata) from None  # T-102: istisnanın adı günlükte, cümlede değil
