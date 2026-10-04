"""
Eksik ekstre e-postası taslakları (T-134) — konu, gövde, tablo ve dosya adı; .eml baytları rapor/eposta_taslagi.py'den. Saf.

- Bankaya talep: bir banka, onun eksik hesapları (Bank · Branch · Currency · Account No). Tek hesapta "hesaba / ekstresinin", birden
  çokta "hesaplara / ekstrelerinin".
- Kurum içi özet: bütün bankaların eksikleri tek tabloda (# · Bank · Branch · Currency · Account No · SAP Account No); "#" taslaktaki
  sıra numarasıdır (Tuğçe'nin e-postasında T-Base dökümündeki satır numarası — Parity onu saklamıyor, uydurmaz).
- Hücreler T-Base'in yazımıyla: para birimi "TL" (TRY değil), IBAN dörtlü boşluklu — rapor/standart_ortak.py (tek kaynak).
- Kapanış "Teşekkürler," ve altında oturumdaki kişinin adı (Tuğçe e-postayı kendi adıyla bitiriyor); ad boşsa yalnız kapanış.
- Alıcı yok (boş açılır): hesap listesinde bankanın talep adresi yok; posta_gondericisi bankanın GÖNDEREN adresidir, alıcı yapılmaz.
- Dosya adı "25.09.2026 Örnek Bank A.Ş. ekstre talebi.eml": Windows'un dosya adında kabul etmediği işaretler "_" olur (Outlook da
  konudaki "|"yi kaydederken "_" yapıyor).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date

from ..aciklama_eksik_ekstre import OZET_BASLIKLARI, TALEP_BASLIKLARI, yaz
from ..rapor.eposta_taslagi import taslak_yaz
from ..rapor.standart_ortak import iban_bosluklu, tbase_para_birimi
from .eksik_ekstre import EksikBanka, EksikHesap

_YASAK = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def dosya_adi(ad: str) -> str:
    """Windows'ta geçerli dosya adı (+ ".eml"): satır sonu ve art arda boşluk teke, yasak işaretler "_", sondaki nokta ve boşluk atılır."""
    return _YASAK.sub("_", " ".join(ad.split())).rstrip(". ") + ".eml"


def _kapanis(dil: str, imza: str) -> list[str]:
    return [yaz("kapanis", dil), imza] if imza.strip() else [yaz("kapanis", dil)]


def _hucreler(h: EksikHesap) -> tuple[str, str, str, str]:
    return h.banka, h.sube, tbase_para_birimi(h.para_birimi), iban_bosluklu(h.iban)


def _tek_satir(metin: str) -> str:
    """Konu tek satırdır: hesap listesinden gelen adlardaki satır sonu ve art arda boşluk teke iner (liste ucu ile .eml aynı konuyu söyler)."""
    return " ".join(metin.split())


def talep_konusu(banka: EksikBanka, sirket_adi: str, tarih: date, dil: str) -> str:
    return _tek_satir(yaz("talep_konu", dil, banka=banka.ad, tarih=tarih, sirket=sirket_adi))


def talep_dosya_adi(banka: EksikBanka, tarih: date, dil: str) -> str:
    return dosya_adi(yaz("dosya_talep", dil, tarih=tarih, banka=banka.ad))


def talep_taslagi(banka: EksikBanka, sirket_adi: str, tarih: date, dil: str, imza: str = "") -> bytes:
    """Bankaya ekstre talebinin taslağı (.eml)."""
    rica = yaz("talep_tek" if len(banka.hesaplar) == 1 else "talep_cok", dil, sirket=sirket_adi, tarih=tarih)
    return taslak_yaz(talep_konusu(banka, sirket_adi, tarih, dil), [yaz("selam", dil), rica], TALEP_BASLIKLARI,
                      [_hucreler(h) for h in banka.hesaplar], _kapanis(dil, imza))


def ozet_konusu(sirket_kodu: str, tarih: date, dil: str) -> str:
    return _tek_satir(yaz("ozet_konu", dil, tarih=tarih, sirket_kodu=sirket_kodu))


def ozet_dosya_adi(sirket_kodu: str, tarih: date, dil: str) -> str:
    return dosya_adi(yaz("dosya_ozet", dil, tarih=tarih, sirket_kodu=sirket_kodu))


def ozet_taslagi(bankalar: Sequence[EksikBanka], sirket_kodu: str, tarih: date, dil: str, imza: str = "") -> bytes:
    """Kurum içi "Eksik Ekstreler Hakkında" taslağı (.eml): bütün bankaların eksikleri tek tabloda, banka sırasıyla."""
    hesaplar = [h for b in bankalar for h in b.hesaplar]
    satirlar = [(str(sira), *_hucreler(h), h.sap_hesap_no) for sira, h in enumerate(hesaplar, start=1)]
    paragraflar = [yaz("selam", dil), yaz("ozet_durum", dil, tarih=tarih), yaz("ozet_rica", dil)]
    return taslak_yaz(ozet_konusu(sirket_kodu, tarih, dil), paragraflar, OZET_BASLIKLARI, satirlar, _kapanis(dil, imza))
