"""
Standart Excel (T-116) — kurumun günlük mutabakat Excel'inin (Tuğçe'nin "PMPS Daily Bank Reconcilation.xlsx") BİREBİR düzeni,
hücreleri Parity'nin sonuçlarından dolar.

Şablon: sablon/standart.xlsx — Tuğçe'nin dosyasından verisi silinmiş kopya (araclar/standart_sablon_temizle.py): sayfa adları ve
sırası, sütun genişlikleri, gizli sütunlar, dondurma, Parameters bloğu, grup/sütun başlıkları, her tablonun örnek satırının biçimi,
koşullu biçim kuralları, tema. Burada yalnız hücreler yazılır; biçim şablondan gelir (örnek satırın biçimi her veri satırına kopyalanır).

Sayfalar:
- "Daily Transactions - Screen": Tuğçe T-Base ekranının resmini yapıştırır; Parity'de ekran yok — yerine T-Base dökümünün Parity
  görünümü resim olarak (ekran_resmi.py; başlığı "Parity görünümü" der, ekran görüntüsü gibi görünmez; ürün sahibi 03.10), tek parça,
  Tuğçe'nin 05.08 resminin çapasında: A5 + 461 818 / 11 547 EMU (T-129).
- "Daily Transactions": her hesap bir satır, Tuğçe'nin sütunları ve FORMÜLLERİ (Q =+M, R =+O, S =+Q−R, V =L−M, W =N−O; Parameters'ta
  para birimi başına =+SUMIF(I:I,B,Q:Q)). T-Base'in yazımı: para birimi "TL" (TRY değil), IBAN dörtlü boşluklu, banka adı T-Base'in
  metni, Begin/End Amount T-Base dökümünden. KONTROL: ay sonu istisnası işaretli hesapta "PAYROLL" (Tuğçe'nin etiketi). Banka:
  payroll (ay sonu istisnası) hesapta HEP boş — ekstresi gelse de, hesap listesinde yazı olsa da (T-129: Tuğçe'nin 05.08 ve Eylül
  dosyalarında PAYROLL olan 64 satırın 64'ünde boş; Garanti TL payroll'un ekstresi geldiği gün de). Öteki hesaplarda hesap listesinde
  bu hesap için sabitlenen yazı (standart_banka_yazisi — Tuğçe'nin o hesap için hep yazdığı metin; ürün sahibi 03.10 "onun yazdığı gibi
  sabitle") olduğu gibi; yazı boşsa ekstrenin geldiği e-postanın konusu → dosya adı → "Mail ile talep ediliyor: <gönderici>".
  Koşullu biçim (S:T ≠ 0 kırmızı) satır sayısına göre uzatılır. Günün ekstre dosyaları tablonun altına simge olarak gömülür
  (gomme.py), Tuğçe'nin dizilişiyle (simge_dizilisi.py: son satırın 6 altında tek sıra, G'den başlar, H'den 95 pt aralıkla).
- "Investment (Vadeli)" ve FX'in kontrol formülleri: standart_islem.py (T-Base vadeli listesi; Tuğçe'nin W:Z 6–14 ve AB 6–11
  formülleri veri olmasa da). Investment'ta satır varsa listenin Parity görünümü resim olarak tablonun (kontrol satırları dahil) 3
  altında F'de — 1–9 satırda F17 (Tuğçe'nin ekran görüntüsünün yeri: 05.08 E17, Eylül F17–F21); resim formüllerin üstüne binmez.
- "Loan (Kredi)", "FX (Döviz)": başlıklar ve Parameters; bu sürümde liste yok. F6'da (Tuğçe'nin resminin yeri) boş listenin Parity
  görünümü: sütun başlıkları + tek durum satırı ("işlem yok" beyanı ya da "kontrol edilmedi"; Loan/FX sayfasıyla aynı cümle, Türkçe).
- Resimler yalnız T-Base verisi varken (sonuç yoksa hiç resim yok). Daily Transactions'a resim KONMAZ: oraya gomme.py OLE nesneleri
  koyar; openpyxl çizimi + OLE aynı sayfada denenmedi.
- Investment / Loan / FX'te "Attachment File" (B16) arşiv klasörüne köprü: ayar STANDART_ARSIV_BAGLANTISI (boşsa köprü yok).

Dosya her çalıştırma için aynı baytları verir (excel.sabit_zip). Tutarlar SAYI hücresi (Decimal; 15 anlamlı haneyi aşan metin,
stil.tutar_degeri). Kullanıcıdan gelen yazı formül olmaz (stil.tutar_degeri / düz metin).
"""

from __future__ import annotations

import io
from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from openpyxl import load_workbook
from openpyxl.drawing.image import Image as Resim
from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.worksheet import Worksheet

from .ekran_resmi import baslik as resim_basligi
from .ekran_resmi import bos_liste_png, tbase_tablosu_png, vadeli_tablosu_png
from .excel import sabit_zip
from .gomme import nesneleri_gom
from .islem_etiketleri import DOVIZ_KOLONLARI, ISLEM, KREDI_KOLONLARI
from .islem_sayfalari import _liste_durumu  # noqa: PLC2701 — Loan / FX sayfasının durum cümlesiyle tek kaynak
from .simge_dizilisi import simge_yerleri
from .standart_islem import kontrol_formulleri, vadeli_listesi, vadeli_sayfasi
from .standart_ortak import (DOVIZ, EKRAN, GUNLUK, ILK_SATIR, KREDI, SAYFALAR, VADELI, iban_bosluklu, kosullu_bicimi_uzat,  # buradan da açık
                             ornek_bicimi_kopyala, sayi, tbase_para_birimi)
from .veri import RaporVerisi

SABLON = Path(__file__).with_name("sablon") / "standart.xlsx"
GUNLUK_SUTUNLAR = range(6, 24)  # F..W
PARAMETRE_PARA_SATIRLARI = {"CHF": 16, "EUR": 17, "GBP": 18, "TL": 19, "USD": 20}  # Parameters bloğundaki SUMIF satırları
ISTEKLE = "Mail ile talep ediliyor"
PAYROLL = "PAYROLL"
EKRAN_RESMI_HUCRESI, EKRAN_RESMI_OFSETI = "A5", (461818, 11547)  # Tuğçe'nin 05.08 T-Base görüntüsünün çapası (EMU; B'nin ~8 pt solu)
LISTE_RESMI_HUCRESI, VADELI_RESMI_BOSLUK = "F6", 3  # görünüm resimleri: Tuğçe'nin ekran görüntülerinin yerleri
LISTE_RESIMLERI = {KREDI: ("kredi", resim_basligi("T-Base Loan listesi"), KREDI_KOLONLARI),
                   DOVIZ: ("doviz", resim_basligi("T-Base FX listesi"), DOVIZ_KOLONLARI)}  # sayfa → (liste, resmin başlığı, T-Base sütunları)


@dataclass(frozen=True)
class GomulecekBelge:
    ad: str
    icerik: bytes


def _sap_hesap_no(deger: object) -> object:
    metin = str(deger or "").strip()
    if not metin:
        return None
    return int(metin) if metin.isdigit() else metin  # T-Base dökümünde sayı hücresi


def _banka_kaynagi(s: dict[str, object]) -> str | None:
    """Tuğçe'nin "Banka" (U) hücresi: payroll (ay sonu istisnası) hesapta HEP boş — ekstresi gelse de, listede yazı olsa da; öteki
    hesaplarda hesap listesinde sabitlenen yazı varsa o — olduğu gibi, kırpılmaz (Tuğçe her hesap için hep aynı metni yazar); yoksa
    ekstrenin kaynağı (konu → dosya adı → istek satırı)."""
    if s.get("istisna"):
        # 🔴 T-129 (05.08 kıyası): Garanti TL payroll'un ekstresi gelmişti, Parity dosya adını yazıyordu; Tuğçe payroll satırına hiç
        # yazmıyor (05.08 ve Eylül'de PAYROLL olan 64 satırın 64'ü boş, ekstreli günler dahil). KONTROL'e PAYROLL yazılır.
        return None
    k = s["kaynak"]  # type: ignore[index]
    sabit = k.get("standartBankaYazisi")  # type: ignore[union-attr]
    if sabit:
        return str(sabit)
    konu = k.get("epostaKonusu") or k.get("ekstreDosyasi")  # type: ignore[union-attr]
    if konu:
        return str(konu)
    if s["banka"] is None:
        gonderici = str(k.get("postaGondericisi") or "")  # type: ignore[union-attr]
        return f"{ISTEKLE}: {gonderici}" if gonderici else ISTEKLE
    return None


def _gunluk_sayfasi(ws: Worksheet, veri: RaporVerisi) -> int:
    """Daily Transactions satırlarını yazar; son veri satırının numarasını döner."""
    satir = ILK_SATIR - 1
    for sira, s in enumerate(veri.sonuclar, start=1):
        satir += 1
        h, k = s["hesap"], s["kaynak"]  # type: ignore[index]
        ornek_bicimi_kopyala(ws, satir, GUNLUK_SUTUNLAR)
        degerler = {
            6: sira, 7: k.get("bankaMetni") or h.get("banka") or None, 8: k.get("sube") or None,  # type: ignore[union-attr]
            9: tbase_para_birimi(str(h["paraBirimi"])), 10: iban_bosluklu(str(h["iban"])), 11: _sap_hesap_no(k.get("sapHesapNo")),  # type: ignore[union-attr]
            12: sayi(k.get("tbaseAcilis")), 13: sayi(s["tbase"]), 14: sayi(k.get("sapAcilis")), 15: sayi(s["sap"]),  # type: ignore[union-attr]
            17: f"=+M{satir}", 18: f"=+O{satir}", 19: f"=+Q{satir}-R{satir}", 20: PAYROLL if s.get("istisna") else None,
            21: _banka_kaynagi(s), 22: f"=L{satir}-M{satir}", 23: f"=N{satir}-O{satir}",
        }
        for sutun, deger in degerler.items():
            ws.cell(row=satir, column=sutun, value=deger)
    son = max(satir, ILK_SATIR)
    kosullu_bicimi_uzat(ws, "S6:T37", f"S{ILK_SATIR}:T{son}")
    # Parameters: şablondaki beş para birimi kalır (SUMIF); günde başka para birimi varsa altına eklenir
    ekstra = sorted({tbase_para_birimi(str(s["hesap"]["paraBirimi"])) for s in veri.sonuclar} - set(PARAMETRE_PARA_SATIRLARI))  # type: ignore[index]
    for i, pb in enumerate(ekstra):
        r = max(PARAMETRE_PARA_SATIRLARI.values()) + 1 + i
        for sutun in (2, 3):
            ws.cell(row=r, column=sutun)._style = copy(ws.cell(row=PARAMETRE_PARA_SATIRLARI["USD"], column=sutun)._style)  # noqa: SLF001
        ws.cell(row=r, column=2, value=pb)
        ws.cell(row=r, column=3, value=f"=+SUMIF(I:I,B{r},Q:Q)")
    return son


def _kopru(ws: Worksheet, adres: str) -> None:
    if adres:
        ws["B16"].hyperlink = adres


def _resim_ekle(ws: Worksheet, png: bytes, hucre: str, ofset: tuple[int, int] = (0, 0)) -> None:
    """PNG'yi gerçek piksel boyutuyla hücrenin sol üst köşesine (+ ofset: sütun, satır içi EMU) çapalar (sayfa.logo_ekle deseni;
    çapa openpyxl'in hücre adresinden kurduğuyla aynı, yalnız uzaklık eklenir)."""
    resim = Resim(io.BytesIO(png))
    satir, sutun = coordinate_to_tuple(hucre)
    capa = OneCellAnchor()
    capa._from.row, capa._from.col = satir - 1, sutun - 1  # noqa: SLF001
    capa._from.colOff, capa._from.rowOff = ofset  # noqa: SLF001
    capa.ext.width, capa.ext.height = pixels_to_EMU(resim.width), pixels_to_EMU(resim.height)
    resim.anchor = capa
    ws.add_image(resim)


def _liste_cumlesi(veri: RaporVerisi, liste: str) -> str:
    """Kredi / döviz listesinin durum cümlesi (Türkçe): "işlem yok" beyanı ya da "kontrol edilmedi" — işlem mutabakatı kapalıyken ya da
    liste bilgisi yokken de "kontrol edilmedi" (liste de beyan da yok)."""
    bilgi = (veri.islemler or {}).get(liste) or {"durum": "yuklenmedi"}
    return _liste_durumu(bilgi, liste, ISLEM["tr"])[0]  # type: ignore[arg-type]


def _gorunum_resimleri(wb, veri: RaporVerisi, vadeli_son: int) -> None:  # type: ignore[no-untyped-def]
    """T-Base görünüm resimleri (ekran_resmi.py), Tuğçe'nin ekran görüntülerinin yerlerine: Screen A5 (+ Tuğçe'nin uzaklığı); Investment
    satır varsa tablonun (kontrol formülü satırları dahil) VADELI_RESMI_BOSLUK altında F'de (satır yoksa resim yok, başlıklar kalır);
    Loan / FX F6'da tek durum satırıyla. Yalnız T-Base verisi varken (sonuç yoksa hiç resim yok). ⚠️ Daily Transactions'a resim
    konmaz: gomme.py OLE nesneleri oraya koyar."""
    if not veri.sonuclar:
        return
    _resim_ekle(wb[EKRAN], tbase_tablosu_png(veri), EKRAN_RESMI_HUCRESI, EKRAN_RESMI_OFSETI)
    satirlar, dosya_adi = vadeli_listesi(veri)
    if satirlar:
        _resim_ekle(wb[VADELI], vadeli_tablosu_png(satirlar, dosya_adi), f"F{vadeli_son + VADELI_RESMI_BOSLUK}")
    for ad, (liste, baslik, sutunlar) in LISTE_RESIMLERI.items():
        _resim_ekle(wb[ad], bos_liste_png(baslik, sutunlar, _liste_cumlesi(veri, liste)), LISTE_RESMI_HUCRESI)


def standart_olustur(veri: RaporVerisi, belgeler: Sequence[GomulecekBelge] = (), *, arsiv_baglantisi: str = "") -> bytes:
    """Günün standart Excel'i: şablon + sonuçlar (+ gömülü belgeler). Aynı çalıştırma → aynı baytlar."""
    wb = load_workbook(SABLON)
    assert [ws.title for ws in wb.worksheets] == list(SAYFALAR), "şablonun sayfaları"
    son = _gunluk_sayfasi(wb[GUNLUK], veri)
    vadeli_son = vadeli_sayfasi(wb[VADELI], veri)
    kontrol_formulleri(wb[DOVIZ], ILK_SATIR)  # FX'te liste yok (bu sürüm): Tuğçe'nin AB6:AB11 formülleri yine durur
    simgeler = simge_yerleri(wb[GUNLUK], belgeler, son)  # sütun genişlikleri şablondan, kaydetmeden önce
    for ad in (VADELI, KREDI, DOVIZ):
        _kopru(wb[ad], arsiv_baglantisi)
    _gorunum_resimleri(wb, veri, vadeli_son)  # gömmeden ÖNCE: resimler openpyxl'in kaydıyla pakete girer, OLE nesneleri sonra eklenir
    wb.active = wb.worksheets.index(wb[GUNLUK])
    p = wb.properties
    p.creator = p.lastModifiedBy = "Parity"
    p.created = p.modified = veri.zaman.replace(tzinfo=None)
    akis = io.BytesIO()
    wb.save(akis)
    icerik = akis.getvalue()
    if simgeler:
        icerik = nesneleri_gom(icerik, GUNLUK, simgeler)
    return sabit_zip(icerik, veri.zaman)
