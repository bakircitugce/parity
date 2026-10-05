"""
PDFium'un süreç çapında TEK kilidi (T-166; üretim farkı taraması 05.10.2026). pypdfium2'nin kendi belgesi: "PDFium is inherently not
thread-safe". Uçlar (def) iş parçacığı havuzunda paralel koşar ve PDFium çağrıları (ctypes) GIL'i bırakır: iki istek aynı anda PDF açar,
sayar ya da çizerse sunucu çökebilir ya da sayfa bozuk çizilir (ör. Oku ile Toplama aynı günü aynı anda okur; okuma sürerken "rakamın
yeri"ne tıklanır). 🔴 Eskiden kilit yalnız rakam_yeri paketindeydi ve yalnız kendi işlerini sıraya koyuyordu; okuma yolu
(ocr.sayfa_goruntuleri: yükleme tespiti, Oku, Toplama) kilitsizdi.

- PDFium'a dokunan HER yer bunu alır. Sayfa çizimi tek kapıdan: buradaki sayfa_resimleri (okuyucular/ocr.py sayfa_goruntuleri,
  rakam_yeri/resim.py _sayfa); rakam_yeri/pdf_yeri.py sayfa_sayisi ve bul kilidi kendisi alır (sayfa ve metin sayfası belgeyle birlikte
  kilit içinde kapanır). Yeni bir PDFium kullanımı da bunu almalı ve testler/test_pdfium_kilidi.py'deki yollara
  eklenmeli (test yalnız orada sayılan yolları çalıştırır; kendiliğinden yeni bir kullanımı bulmaz).
- Geçici sayfa (ve metin sayfası) kilidin içinde AÇIKÇA kapatılır ya da belgeyle birlikte kilit içinde kapanır: pypdfium2 5'te bu
  nesneler kendine bağlıdır, hemen silinmez; çöp toplayıcı onları başka bir iş parçacığında kilitsiz kapatır (FPDF_ClosePage).
- Kilit yalnız PDFium çağrılarını kapsar (belgeyi aç, say, çiz, metni al, kapat). Tesseract (görüntüden okuma) kilidin DIŞINDA koşar:
  paralel okuma sürer, yalnız çizimler sıraya girer.
- RLock: aynı iş parçacığı kilit altındayken yeniden alabilir (iç içe çağrı kendini bekletmesin).
"""

from __future__ import annotations

import threading

KILIT = threading.RLock()


def sayfa_resimleri(icerik: bytes, olcek: float, kip: str, sayfa_no: int | None = None) -> list:  # type: ignore[type-arg]
    """PDF sayfaları PIL görüntüsü olarak (`kip`: "L" gri, "RGB" renkli; `olcek`: PDF noktası başına piksel); `sayfa_no` verilirse
    yalnız o sayfa (1'den; yoksa []). Belge kilit altında açılır, çizilir ve kapanır; görüntüler kopyadır. Açılamazsa ya da
    çizilemezse pypdfium2'nin hatası yükselir (çağıran kendi hatasına çevirir).
    🔴 Geçici sayfa AÇIKÇA, kilit altında kapatılır: pypdfium2 5'te sayfa kendine bağlıdır, hemen silinmez — kapatılmazsa çöp
    toplayıcı onu başka bir iş parçacığında kilitsiz kapatır (FPDF_ClosePage; T-166 incelemesinde ölçüldü: 40 kapanışın 35'i)."""
    import pypdfium2 as pdfium  # noqa: PLC0415 — ağır bağımlılık yalnız gerektiğinde

    with KILIT:
        belge = pdfium.PdfDocument(icerik)
        try:
            sayfalar = range(len(belge)) if sayfa_no is None else range(sayfa_no - 1, min(sayfa_no, len(belge)))
            resimler = []
            for i in sayfalar:
                sayfa = belge[i]
                try:
                    resimler.append(sayfa.render(scale=olcek).to_pil().convert(kip))  # convert: kopya, belge kapanabilir
                finally:
                    sayfa.close()
            return resimler
        finally:
            belge.close()
