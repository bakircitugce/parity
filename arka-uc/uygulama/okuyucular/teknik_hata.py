"""
Okuyucuların teknik hataları (T-102) — dosya açılamadı, çözülemedi, görüntüden okuma aracı çalışmadı, hücrede beklenmeyen tür:
kullanıcıya sade Türkçe cümle; teknik ayrıntı (istisnanın türü ve iletisi, aracın hata çıktısı) YALNIZ günlükte.

🔴 T-96 denetimi (30.09): okuyucular Python'un istisna adını cümleye yazıyordu ("Excel dosyası açılamadı: BadZipFile", "PDF okunamadı:
PdfReadError"); görüntüden okuma aracının İngilizce hata çıktısı, CSV ayrıştırıcısının İngilizce iletisi ve hücrenin Python tür adı
("datetime") da cümleye giriyordu. Türkçe ekranda (Oku adımı, Sonuç → Uyarılar, Hesaplar → liste yükleme) ve Türkçe raporda (Özet →
Uyarılar, kanıt paketi) görünüyordu.

Hata KOD + DEĞER olarak kurulur (aciklama.py / aciklama_uyari.py deseni):
- `kod`: okuma hatasının kodu (OkumaHatasi.kod: dosya · tutar …) — Türkçe dışındaki dil bunun başlığını yazar
  (aciklama_uyari.OKUMA_HATASI; ekranda okumaHatasi.* sözlüğü). Kodlar değişmedi: başlıklar bu hataları zaten doğru anlatıyor.
- `kalip` + `degerler`: Türkçe cümlenin kalıbı ve değerleri, hatanın üstünde taşınır (OkumaHatasi.kalip / .degerler); cümle burada
  kurulur (`cumle`). Okumayı saklayan bir katman (önbellek, T-58) cümleyi değil kodu + kalıbı + değerleri saklayıp cümleyi yeniden
  kurabilir: cümle bir gün değişirse eski okuma da yenisiyle görünür.
Okuyucunun iş kuralı cümleleri ("tutar okunamadı: …", "tablo başlığı bulunamadı …") burada değil, okuyucunun kendisindedir.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # OkumaHatasi tablo.py'de; tablo.py bu dosyayı kullanır — döngü olmasın diye içe aktarma fonksiyonun içinde
    from .tablo import OkumaHatasi

_logger = logging.getLogger("parity.okuma")

# Kalıp → Türkçe cümle. Cümle ne olduğunu ve (biliniyorsa) olası nedenini söyler; teknik ad, kod, yol içermez.
KALIP: dict[str, str] = {
    "xlsx_acilamadi": "Excel dosyası açılamadı (dosya bozuk ya da Excel dosyası değil)",
    "xls_acilamadi": "eski Excel (.xls) dosyası açılamadı (dosya bozuk ya da eski Excel dosyası değil)",
    "csv_tablo_degil": "metin dosyası tablo olarak okunamadı (satırları tablo düzeninde değil)",
    "msg_acilamadi": "Outlook e-postası (.msg) açılamadı (dosya bozuk ya da Outlook e-postası değil)",
    "eml_cozulemedi": "e-posta (.eml) çözülemedi (dosya bozuk ya da e-posta dosyası değil)",
    "pdf_acilamadi": "PDF okunamadı (dosya bozuk ya da PDF değil)",
    "pdf_goruntulenemedi": "PDF sayfaları görüntüye çevrilemedi (dosya bozuk olabilir)",
    "ocr_calismadi": "görüntüden okuma aracı (Tesseract) çalıştırılamadı ya da süresi içinde yanıt vermedi",
    "ocr_hata_verdi": "görüntüden okuma aracı (Tesseract) bu sayfayı okurken hata verdi",
    "tutar_tarih_saat": "tutar hücresinde tutar yerine tarih ya da saat var",
    "tutar_turu_bilinmiyor": "tutar hücresinde tutar olarak okunamayan türde bir değer var",
}
_AYRINTI_SINIRI = 300  # günlüğe giden teknik ayrıntının en çok uzunluğu (aracın uzun çıktısı günlüğü doldurmasın)


def cumle(kalip: str, degerler: Mapping[str, object]) -> str:
    """Kalıbın Türkçe cümlesi, değerleriyle. Bilinmeyen kalıp ya da eksik değer açık hatadır (KeyError): yarım cümle kurulmaz."""
    return KALIP[kalip].format(**{ad: str(deger) for ad, deger in degerler.items()})


def teknik_hata(kalip: str, hata: BaseException | None = None, *, kod: str = "dosya", ayrinti: str = "",
                **degerler: object) -> OkumaHatasi:
    """Okuyucunun teknik hatası: sade cümleli OkumaHatasi (kodu `kod`, kalıbı ve değerleri üstünde). `hata`: altta yatan istisna —
    türü ve iletisi yalnız günlüğe; `ayrinti`: istisnası olmayan teknik ayrıntı (aracın çıkış kodu ve hata çıktısı, hücrenin türü) —
    o da yalnız günlüğe. Günlük satırının değerleri: (kalıp, istisnanın türü ya da "-", ileti)."""
    from .tablo import OkumaHatasi  # noqa: PLC0415 — döngüsel içe aktarma (bkz. dosya başı)

    tur, ileti = (type(hata).__name__, str(hata)) if hata is not None else ("-", ayrinti)
    _logger.warning("okuma hatası %s: %s — %s", kalip, tur, ileti[:_AYRINTI_SINIRI])
    return OkumaHatasi(kod, cumle(kalip, degerler), kalip=kalip, degerler=degerler)
