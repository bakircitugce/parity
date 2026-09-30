"""
Ekstre okuyucu düzeni (T-12) — bütün banka okuyucularının ortak dili ve hangi dosyayı hangi okuyucunun okuyacağı.

- Her okuyucu tek bir belge düzenini bilir: `uygun_mu` o düzeni tanır, `oku` belgeden ekstreleri çıkarır (bir dosyada
  birden çok hesap ya da gün olabilir). Okuyucunun adı ve sürümü sonuçla birlikte saklanır ("hangi kural okudu?").
- Her değerin belgedeki yeri (`Kaynak`: satır, sütun) tutulur: ekranda "bu kapanış nereden geldi?" gösterilebilsin.
- Okuma zorunlu alanlardan birini (IBAN, tarih, para birimi, kapanış) çıkaramazsa ya da bir hareketin tutarı okunamazsa
  belge OKUNAMADI olur (OkumaHatasi); hiçbir değer tahminle doldurulmaz, hareket sessizce atlanmaz.
- Belgenin kendi içinde tutarlı olup olmadığı (açılış + hareketler = kapanış…) burada değil, doğrulamada (T-13) bakılır.
- Hiçbir okuyucu tanımazsa `okuyucu_yok`: bilinmeyen biçim de OKUNAMADI'dır, insana düşer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Protocol

from ..para import duz_yaz
from ..takvim import hafta_sonu_mu
from .tablo import OkumaHatasi


@dataclass(frozen=True)
class Kaynak:
    """Değerin belgedeki yeri; satır ve sütun 1'den başlar."""

    satir: int
    sutun: int

    def yazi(self) -> str:
        return f"satır {self.satir}, sütun {self.sutun}"


@dataclass(frozen=True)
class Hareket:
    sira: int
    islem_tarihi: date | None
    valor_tarihi: date | None
    aciklama: str
    referans: str
    tutar: Decimal  # işaretli: + giriş (alacak), − çıkış (borç)
    bakiye: Decimal | None
    kaynak: Kaynak


@dataclass(frozen=True)
class Ekstre:
    okuyucu: str  # "ad/sürüm"
    banka: str
    iban: str
    tarih: date
    para_birimi: str
    acilis: Decimal | None  # belgede yoksa None (süreklilik doğrulanamaz)
    kapanis: Decimal
    hareketler: tuple[Hareket, ...]
    banka_borc_toplami: Decimal | None  # bankanın belgeye kendi yazdığı toplamlar (varsa)
    banka_alacak_toplami: Decimal | None
    kaynaklar: dict[str, Kaynak] = field(default_factory=dict)  # iban, tarih, para_birimi, acilis, kapanis, …
    # Belge hesabı IBAN'la değil bankanın kendi kimliğiyle yazıyorsa (QNB/HSBC MT940 ":25:9999-99999/81518844", maskeli IBAN):
    # `iban` boş kalır, kimlik burada durur; hesaba bağlama eslesme.py'de (T-48). IBAN'lı belgede boştur.
    hesap_no: str = ""
    # Okuyucu belgenin bankasını biliyorsa (Citi: IBAN'ın yalnız son 2 hanesi görünür) hesap adayları bu bankayla daraltılır:
    # hesap listesindeki banka kodu ya da adında geçen ipucu ("CITI"). Boşsa bütün bankalar aday.
    banka_kodu: str = ""


def donem_gunu(bas: date, son: date) -> date | None:
    """Dönemli ekstrenin ait olduğu gün: aynı gün → o gün; ertesi güne uzanan → başladığı gün (bankanın günü sabah bitiyor); hafta
    sonuna uzanan dönem (Cuma 07.08 - Pazar 09.08: Ziraat, T-52) → başladığı gün, çünkü aradaki günler iş günü değildir. Başka çok
    günlü dönem → None (hangi güne ait olduğu tahmin edilmez; resmî tatil köprüsü de bilinmez, insana düşer)."""
    if son < bas:
        return None
    if son == bas or son == bas + timedelta(days=1):
        return bas
    if all(hafta_sonu_mu(bas + timedelta(days=k)) for k in range(1, (son - bas).days + 1)):
        return bas
    return None


def bakiye_zincirini_denetle(hareketler: list[Hareket], acilis: Decimal | None = None) -> None:
    """İşlem sonrası bakiye sütunu olan tablolarda (İş Bankası, Garanti, Yapı Kredi) her satırın bakiyesi = bir öncekinin bakiyesi +
    tutarı olmalı; tutmazsa OKUNAMADI (satır söylenir): sırası bozuk ya da satırı eksik tablo tahminle okunmaz. Açılış bu sütundan
    türetiliyorsa zincir kopuksa açılış da güvenilmezdir; belge açılışı yazıyorsa (`acilis`) zincir ondan başlar."""
    onceki = acilis
    for h in hareketler:
        if h.bakiye is None:
            raise OkumaHatasi("tutar", f"{h.kaynak.satir}. satırdaki hareketin bakiyesi boş")
        if onceki is not None and onceki + h.tutar != h.bakiye:
            raise OkumaHatasi("deger", f"{h.kaynak.satir}. satırda bakiye zinciri tutmuyor: {duz_yaz(onceki)} + {duz_yaz(h.tutar)} ≠ "
                                       f"{duz_yaz(h.bakiye)} (tablo sırası bozuk ya da satır eksik)")
        onceki = h.bakiye


class EkstreOkuyucu(Protocol):
    ad: str
    surum: int

    def uygun_mu(self, satirlar: list[list[object]]) -> bool: ...

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre]: ...


def okuyucular() -> tuple[EkstreOkuyucu, ...]:
    """Bilinen ekstre okuyucuları (tanıma ve okuma aynı listeyi kullanır)."""
    from .etiketli import ETIKETLI  # döngüsel içe aktarma olmasın diye burada
    from .garanti import GARANTI
    from .isbankasi import ISBANKASI
    from .isbankasi_metin import ISBANKASI_METIN
    from .ziraat_excel import ZIRAAT_EXCEL

    return (ISBANKASI, ISBANKASI_METIN, GARANTI, ZIRAAT_EXCEL, ETIKETLI)  # bankaya özel okuyucular önce; ortak etiketli düzen sonra


def oku(icerik: bytes, bicim: str) -> list[Ekstre]:
    """Dosyadaki ekstreler. Hiçbir okuyucu tanımazsa ya da okuma başarısızsa OkumaHatasi (belge OKUNAMADI)."""
    from .tablo import satirlari_oku

    if bicim == "mt940":  # düz metin SWIFT biçimi: tablo değil, kendi okuyucusu (T-22)
        from .mt940 import oku as mt940_oku

        return mt940_oku(icerik)
    if bicim == "pdf":  # metinli PDF: kendi okuyucu listesi (T-34e)
        from .pdf import oku as pdf_oku

        return pdf_oku(icerik)
    if bicim not in ("xlsx", "xls", "csv", "txt"):  # xls: İş Bankası hesap özeti (T-34c)
        raise OkumaHatasi("okuyucu_yok", f"{bicim} biçimi için ekstre okuyucusu henüz yok")
    satirlar = satirlari_oku(icerik, bicim)
    for okuyucu in okuyucular():
        if okuyucu.uygun_mu(satirlar):
            ekstreler = okuyucu.oku(satirlar)
            if not ekstreler:
                raise OkumaHatasi("deger", f"{okuyucu.ad} belgede ekstre bulamadı")
            return ekstreler
    raise OkumaHatasi("okuyucu_yok", "belge düzeni tanınmadı (bilinen bir banka ekstresi değil)")
