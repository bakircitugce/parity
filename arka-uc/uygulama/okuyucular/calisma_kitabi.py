"""
Çalışma kitabı tanıma (T-98) — Tuğçe'nin kendi günlük mutabakat Excel'i ("… PMPS Daily Bank Reconcilation.xlsx") GİRDİ DEĞİLDİR:
T-Base dökümünü ve banka bakiyelerini elle birleştirdiği, kontrol sütunlu çalışma dosyasıdır. Günün klasöründe girdilerin
yanında durur; klasör olduğu gibi bırakılınca ekrana da gelir. Sunucu onu saklamaz (dosyalar.py: 422 calisma_dosyasi).

- Tanıma İÇERİKTEN, iki imzanın birlikte bulunmasıyla: (1) sayfa adları — "Daily Transactions" sayfası ve şablonun
  Investment / Loan / FX sayfalarından en az biri; (2) "Daily Transactions" sayfasının başlık satırlarında şablonun kontrol
  sütunları "T-Base End Amount" ve "SAP End Amount". Sayfa SIRASINA bakılmaz.
  🔴 Gerçek veri denetimi (30.09.2026): 05.08'in çalışma kitabında Tuğçe sayfaların yerini değiştirmiş, ilk sayfa "Daily
  Transactions" olmuş; ilk sayfaya bakan tespit onu T-Base raporu sandı → günde iki rapor, karşılaştırma başlamazdı. Öteki
  günlerde ilk sayfa "Daily Transactions - Screen" olduğu için "tanınmadı / okunamadı" diyordu.
- ADINA GÜVENİLMEZ: T-Base dışa aktarımının adı da "Daily Bank Reconcilation" içerir ve o bir GİRDİDİR (tek sayfa, bu imzalar yok).
- Parity'nin kendi raporunda da "Daily Transactions" sayfası var (T-57) ama Investment / Loan / FX sayfaları yok: çalışma kitabı
  sayılmaz. Katı tanımanın nedeni: yanlışlıkla "çalışma kitabı" denen bir girdi hiç saklanmaz; oysa tanınmayan bir çalışma
  kitabı en kötü "okunamadı" uyarısı verir (görünür, insana düşer).
- Yalnız .xlsx (şablonun biçimi). Açılamayan kitap çalışma kitabı sayılmaz; olağan tespit yoluna düşer, sorunu orası söyler.
  Kitap açıldıktan sonra sayfası okunamazsa da (bozuk sayfa) karar "değil"dir ve günlüğe uyarı yazılır.
  🔴 Denetim (30.09.2026): yalnız açılış korunuyordu; sayfa adları şablona uyan ama "Daily Transactions" sayfası bozuk bir kitapta
  okuma hatası tespit_et'ten dışarı taşıyordu → yüklemede 500; günün okunmasında bütün gün düşerdi (hazirlik.py tespit_et'i
  okuma hatası yakalamasının dışında çağırır).
"""

from __future__ import annotations

import io
import logging

from openpyxl import load_workbook

from .tablo import etiket_yazimi, metin

_logger = logging.getLogger("parity.tespit")

GUNLUK_SAYFA = "daily transactions"
EK_SAYFA_ONEKLERI = ("investment", "loan", "fx")  # şablonun "Investment (Vadeli)", "Loan (Kredi)", "FX (Döviz)" sayfaları
KONTROL_SUTUNLARI = frozenset({"t-base end amount", "sap end amount"})
_BAKILAN_SATIR = 12  # şablonda başlık 5. satırda; üstünde grup satırı (Parameters · Daily Transactions · TBASE · SAP · Control)


def sayfa_imzasi(sayfa_adlari: list[str]) -> str | None:
    """Kitabın sayfa adları şablonunkine uyuyorsa "Daily Transactions" sayfasının gerçek adı; uymuyorsa None."""
    yazimlar = {etiket_yazimi(ad): ad for ad in sayfa_adlari}
    gunluk = yazimlar.get(GUNLUK_SAYFA)
    if gunluk is None or not any(y.startswith(EK_SAYFA_ONEKLERI) for y in yazimlar if y != GUNLUK_SAYFA):
        return None
    return gunluk


def baslik_imzasi(satirlar: list[tuple[object, ...]]) -> bool:
    """Başlık satırlarından birinde şablonun iki kontrol sütunu da var mı?"""
    return any(KONTROL_SUTUNLARI <= {etiket_yazimi(metin(h)) for h in satir} for satir in satirlar[:_BAKILAN_SATIR])


def calisma_kitabi_mi(icerik: bytes) -> bool:
    """İçerik Tuğçe'nin çalışma kitabı mı (xlsx; iki imza birlikte)?"""
    try:
        kitap = load_workbook(io.BytesIO(icerik), read_only=True, data_only=True)
    except Exception as hata:  # noqa: BLE001 — açılamayan kitap: karar "değil"; olağan tespit yolu dosyayı ayrıca dener ve söyler
        _logger.debug("çalışma kitabı denetimi için açılamadı: %s", type(hata).__name__)
        return False
    try:
        gunluk = sayfa_imzasi(list(kitap.sheetnames))
        if gunluk is None:
            return False
        return baslik_imzasi(list(kitap[gunluk].iter_rows(max_row=_BAKILAN_SATIR, values_only=True)))
    except Exception as hata:  # noqa: BLE001 — bozuk sayfa: karar "değil" (bkz. dosya başı); olağan tespit yolu dosyayı yine dener
        _logger.warning("çalışma kitabı denetimi sayfayı okuyamadı: %s", type(hata).__name__)
        return False
    finally:
        kitap.close()
