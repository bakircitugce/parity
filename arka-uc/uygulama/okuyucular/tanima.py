"""
Belge türü tanıma — bir tablo dosyası (xlsx / csv / txt) T-Base raporu mu, ekstre mi?

Karar OKUYUCULARIN KENDİ tanıma kuralıyla verilir: rapor için tbase.basliklari_bul (aynı kolon adları, aynı yazım
esnekliği; zorunlu kolonu eksik ama SAP/T-Base kolonlu dosya da rapordur — okuyucu eksiği açıkça söyler), ekstre için her
okuyucunun `uygun_mu`su. Tür tespitinin ayrı bir "işaret" listesi yoktur.
🔴 GPT incelemesi (27.09.2026, S9): tespit kendi küçük harf/sabit yazı listesiyle bakıyordu; "KAPANIŞ BAKİYESİ",
"Closing Balance" ve kısa "SAP End" kolonlu dosyaları okuyucu okurken tespit "bilinmiyor" diyordu — dosya yükleme
akışından geçemiyordu. Artık okuyucunun tanıdığı her belgeyi tespit de tanır (ikisi tek kaynaktır).
"""

from __future__ import annotations

from . import pdf, tbase
from .ekstre import okuyucular
from .tablo import OkumaHatasi, satirlari_oku


def pdf_turu(icerik: bytes) -> str:
    """ekstre · bilinmiyor — PDF'i bir PDF okuyucusu tanıyorsa ekstredir (tanıma ve okuma aynı liste, T-34e)."""
    return "ekstre" if pdf.taniyor_mu(icerik) else "bilinmiyor"


def belge_turu(icerik: bytes, bicim: str) -> str:
    """tbase_raporu · ekstre · bilinmiyor. Dosya açılamazsa "bilinmiyor" (okuyucu ayrıca "okunamadı" der)."""
    try:
        satirlar = satirlari_oku(icerik, bicim)
    except OkumaHatasi:
        return "bilinmiyor"
    try:
        tbase.basliklari_bul(satirlar)
        return "tbase_raporu"
    except OkumaHatasi:
        if tbase.rapor_gibi_mi(satirlar):
            return "tbase_raporu"  # zorunlu kolonu eksik rapor: okuyucu hangi kolonların gerektiğini açıkça söyler
    return "ekstre" if any(o.uygun_mu(satirlar) for o in okuyucular()) else "bilinmiyor"
