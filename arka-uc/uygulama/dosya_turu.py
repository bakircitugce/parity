"""
Dosya türü tespiti — biçim (xlsx, csv, pdf, mt940, msg…) İÇERİKTEN, belge türü (T-Base raporu, ekstre, e-posta) başlıklardan.

- Biçim dosya adına değil içeriğe bakılarak bulunur: uzantısı .xlsx olup içi düz metin olan dosya "txt" çıkar (yarım
  indirme, yanlış kaydetme). Adla içerik uyuşmuyorsa `uzanti_uyusmuyor` uyarısı döner; dosya yine kaydedilir (kanıt).
- Belge türü (T-Base raporu mu, ekstre mi) OKUYUCULARIN kendi tanıma kuralıyla bulunur (okuyucular/tanima.py): okuyucunun
  okuyabildiği her belgeyi tespit de tanır, ayrı bir işaret listesi yoktur (GPT S9, 27.09.2026).
- Günün klasöründe girdilerin yanında duran iki belge de içerikten tanınır (T-98; Tuğçe klasörü olduğu gibi yükler):
  Tuğçe'nin kendi çalışma kitabı `calisma_dosyasi` (girdi değil; okuyuculardan ÖNCE sorulur, çünkü ilk sayfası "Daily
  Transactions" olan kitabı rapor okuyucusu T-Base raporu sanıyordu — okuyucular/calisma_kitabi.py) ve T-Base'in vadeli
  mevduat dökümü `investment` (hiçbir okuyucunun tanımadığı tabloya SONRA sorulur — okuyucular/investment.py).
- Tahmin edilemeyen "bilinmiyor" olur; sessizce bir türe zorlanmaz.
- Tespit dosyanın içeriği yüzünden ÇÖKMEZ: tablo okunurken beklenmedik bir hata çıkarsa (ör. sayfası yarıda kesilmiş Excel —
  paylaşılan hücre katmanı yalnız açılışı yakalıyor, sayfanın okunmasını değil) tür "bilinmiyor" olur ve günlüğe uyarı yazılır;
  dosya yine saklanır, günün okunmasında "tanınmadı" diye insana düşer. 🔴 Denetim (30.09.2026): bu hata tespitten dışarı
  taşıyordu → yüklemede 500; güne girmiş dosyada günün okunması bütünüyle düşerdi (hazirlik.py tespiti yakalamanın dışında çağırır).
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from dataclasses import dataclass

from .metin import metin_coz
from .okuyucular.calisma_kitabi import calisma_kitabi_mi
from .okuyucular.investment import investment_mi
from .okuyucular.tbase_doviz import doviz_listesi_mi
from .okuyucular.tanima import belge_turu, pdf_turu
from .talimat import zarf as talimat_zarf  # T-197: e-imza zarfı (biçim 'cms') ve talimat türü
from .talimat.okuma import talimat_mi

__all__ = ["OLE2", "Tespit", "bicim_bul", "metin_coz", "tespit_et", "tur_bul", "uzanti_uyarilari"]

_logger = logging.getLogger("parity.tespit")
OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # eski Office kabı: .xls ve Outlook .msg
# Uzantının kabul edilebilir içerikleri (tek satırlık CSV "txt" görünür; MT940 da düz metindir)
_UZANTILAR = {"xlsx": {"xlsx"}, "xlsm": {"xlsx"}, "xls": {"xls"}, "csv": {"csv", "txt"}, "txt": {"txt", "csv", "mt940"},
              "sta": {"mt940", "txt"}, "mt940": {"mt940", "txt"}, "940": {"mt940", "txt"}, "msg": {"msg"}, "eml": {"eml"}, "pdf": {"pdf", "cms"},
              "cms": {"cms"}}  # T-197: Tuğçe'nin talimatları ".pdf" adıyla gelen e-imza zarfı olabilir — uzantı uyarısı verilmez
_BAKILAN_SATIR = 40
_EML_BASLIGI = re.compile(r"^(From|To|Subject|Date|Received|Return-Path|MIME-Version|Message-ID|Content-Type):", re.I)


@dataclass(frozen=True)
class Tespit:
    bicim: str  # xlsx · xls · csv · mt940 · msg · eml · pdf · txt · bilinmiyor
    tur: str  # tbase_raporu · ekstre · eposta · investment · doviz_listesi · calisma_dosyasi · talimat · bilinmiyor
    uyarilar: tuple[str, ...] = ()


def _xlsx_mi(icerik: bytes) -> bool:
    if not icerik.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(icerik)) as arsiv:
            adlar = set(arsiv.namelist())
    except zipfile.BadZipFile:
        return False
    return "[Content_Types].xml" in adlar and "xl/workbook.xml" in adlar


def _mt940_mi(satirlar: list[str]) -> bool:
    return all(any(s.startswith(etiket) for s in satirlar) for etiket in (":20:", ":25:")) and \
        any(s.startswith((":60F:", ":60M:")) for s in satirlar)


def _eml_mi(satirlar: list[str]) -> bool:
    """İnternet e-postası (RFC 822; web Outlook'un indirdiği .eml): ilk boş satıra kadar en az üç ayrı başlık ve Message-ID,
    MIME-Version ya da Received başlıklarından biri."""
    basliklar: set[str] = set()
    for satir in satirlar[:200]:
        if not satir.strip():
            break
        e = _EML_BASLIGI.match(satir)
        if e:
            basliklar.add(e.group(1).lower())
    return len(basliklar) >= 3 and bool(basliklar & {"message-id", "mime-version", "received"})


def _csv_mi(satirlar: list[str]) -> bool:
    dolu = [s for s in satirlar if s.strip()][:_BAKILAN_SATIR]
    if len(dolu) < 2:
        return False
    return any(sum(1 for s in dolu if ayrac in s) >= max(2, len(dolu) // 2) for ayrac in (";", "\t", ","))


def bicim_bul(icerik: bytes) -> str:
    """İçeriğin biçimi (dosya adına bakmadan)."""
    if icerik.startswith(b"%PDF-"):
        return "pdf"
    if talimat_zarf.zarf_mi(icerik):
        return "cms"  # T-197: e-imza zarfı (içinde PDF talimat)
    if _xlsx_mi(icerik):
        return "xlsx"
    if icerik.startswith(OLE2):
        return "msg" if "__substg1.0_".encode("utf-16-le") in icerik else "xls"
    metin = metin_coz(icerik)
    if metin is None or not metin.strip():
        return "bilinmiyor"
    satirlar = metin.splitlines()
    if _eml_mi(satirlar):
        return "eml"
    if _mt940_mi(satirlar):
        return "mt940"
    return "csv" if _csv_mi(satirlar) else "txt"


def tur_bul(icerik: bytes, bicim: str) -> str:
    """Belge türü: T-Base raporu mu, ekstre mi, e-posta mı, Investment dökümü mü, Tuğçe'nin çalışma kitabı mı; bilinmiyorsa
    "bilinmiyor". Tablo dosyalarında karar okuyucuların; çalışma kitabı onlardan önce, Investment onlardan sonra sorulur."""
    if bicim in ("msg", "eml"):
        return "eposta"
    if bicim == "mt940":
        return "ekstre"
    if bicim == "cms":  # T-197: zarfın içindeki metinli PDF bir talimatsa "talimat"; başka her şey bilinmiyor (tahmin yok)
        pdf = talimat_zarf.icerik(icerik)
        return "talimat" if pdf is not None and pdf.startswith(b"%PDF-") and talimat_mi(pdf) else "bilinmiyor"
    if bicim == "pdf":
        tur = pdf_turu(icerik)  # metinli PDF ekstreleri (Yapı Kredi, T-34e); metinsiz/tanınmayan PDF bilinmiyor
        return "talimat" if tur == "bilinmiyor" and talimat_mi(icerik) else tur  # T-197: zarfsız talimat PDF'i
    if bicim not in ("xlsx", "xls", "csv", "txt"):
        return "bilinmiyor"
    try:
        if bicim == "xlsx" and calisma_kitabi_mi(icerik):
            return "calisma_dosyasi"  # rapor okuyucusundan ÖNCE: ilk sayfası "Daily Transactions" olan kitap rapor sanılıyordu (T-98)
        tur = belge_turu(icerik, bicim)  # xls (eski Excel): T-Base dışa aktarımı, İş Bankası hesap özeti (T-30)
        if tur == "bilinmiyor" and investment_mi(icerik, bicim):
            return "investment"  # okuyucuların tanımadığı tabloya sorulur: bir okuyucunun okuduğu belge Investment sayılmaz
        if tur == "bilinmiyor" and doviz_listesi_mi(icerik, bicim):
            return "doviz_listesi"  # T-42c: T-Base FX dökümü (Rate, Corr. Amount…); vadeli listesiyle imzaları ayrı
        return tur
    except Exception as hata:  # noqa: BLE001 — içerik yüzünden tespit çökmez (bkz. dosya başı): tür bilinmiyor, uyarı günlükte
        _logger.warning("belge türü bulunamadı, tablo okunurken hata: %s (%s)", type(hata).__name__, bicim)
        return "bilinmiyor"


def uzanti_uyarilari(ad: str, bicim: str) -> tuple[str, ...]:
    """Adın uzantısı içerikten bulunan biçimle uyuşmuyorsa `uzanti_uyusmuyor`. Dosya ADINA bağlıdır: okuma önbelleği (T-58) yalnız
    içeriğe bağlı biçimi ve türü saklar, bu uyarı her okumada addan yeniden kurulur."""
    uzanti = ad.rsplit(".", 1)[-1].casefold() if "." in ad else ""
    beklenen = _UZANTILAR.get(uzanti)
    return ("uzanti_uyusmuyor",) if beklenen is not None and bicim not in beklenen else ()


def tespit_et(icerik: bytes, ad: str) -> Tespit:
    """Biçim + belge türü + uyarılar (adın uzantısı içerikle uyuşmuyorsa `uzanti_uyusmuyor`)."""
    bicim = bicim_bul(icerik)
    return Tespit(bicim, tur_bul(icerik, bicim), uzanti_uyarilari(ad, bicim))
