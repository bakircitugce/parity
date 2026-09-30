"""
"Daily Transactions" sayfası (T-41; görünüm T-57) — Tuğçe'nin şablonunun düzeni: T-Base dökümünün sütunları (banka, şube, para
birimi, hesap, SAP hesap no, TBASE/SAP kapanış) + kontrol sütunları (fark, banka kapanışı, banka − TBASE, sonuç, KONTROL etiketi
için boş sütun, ekstrenin kaynağı: e-posta konusu / dosya / "Mail ile talep ediliyor", neden) + para birimi toplamları.

Görünüm (T-57): üstte başlık bloğu (logo A1, C1 başlık, C2 şirket, C3 tarih), başlık bandı, sonuç sütunu ekrandaki rozet renginde,
OK dışı satır açık tonda (OK satırı dolgusuz), toplam satırları üst çizgi + açık zemin + kalın; eksi tutar kırmızı, farkta sıfır soluk
(sayfa.tutar_renkleri). T-57 denetimi düzeltmeleri (29.09):
- "Difference (TBASE − SAP)" ve "Control (Bank − TBASE)" sütunları başlık tek satıra sığacak genişlikte: dar sütunda başlık
  "Difference (TBASE − / SAP)" diye parantezin içinden bölünüyordu (başlık metni testle sabit, satır sonu konamaz).
- Toplamlar TRY önde, sonra alfabetik; altlarında not: Bank Amount toplamı yalnız banka kapanışı okunan hesapları içerir (para birimi
  başına okunan / bütün hesap). Önceden USD'de TBASE 3,8 milyon, Bank 0,9 milyon yan yana duruyor, "3 milyon fark" diye okunuyordu.
  Not C sütunundan başlar: yazdırmada her kâğıtta tekrar eden A–B sütunlarına düşüp ikinci kâğıtta yarım kalmasın.
- Sağa kaydırınca satırın hangi hesaba ait olduğu kaybolmasın diye sıra no ve banka (A–B) başlıkla birlikte donuk (C6).
- İngilizce raporda kaynak sütununun başlığı "Bank (source)"; Türkçede şablonun adı ("Banka (kaynak)"). KONTROL Tuğçe'nin etiket
  sütunu, şablondaki adıyla kalır (anlamı ve çevirisi ona sorulacak).
- Şube sütunu (C) sabit değil, yazılan adların en uzununa göre (30.09 düzeltmesi); banka (B) sabit ve sarmalı — yazdırmada her
  kâğıtta tekrar eder, genişlerse baskı küçülür (T-96 denetimi; aşağıda _AD_UST_SINIRI).

Makinece okunan düzen korunur (test_rapor, kabul/belge_denetimi.py): logo A1'de ve sayfada TEK resim; A sütununda "#" olan ilk
satır başlık; veri hemen altında (araya satır girmez), hesap sırası ekranla aynı; B–L başlıkları ve N'ye kadar sütun sırası sabit;
verinin altında "Toplam …" / "Total …" ile başlayan satırlar yalnız para birimi toplamları (iki satırlık not C sütununda, A'sı boş).
Toplamlar iki bağımsız yoldan denetlenir: para.topla ve "satır farklarının toplamı = TBASE toplamı − SAP toplamı"; tutmazsa rapor
üretilmez (TutarHatasi; AGENTS kural 5).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from openpyxl.styles import Alignment

from ..para import TutarHatasi, topla
from .etiketler import METIN, SONUC
from .sayfa import logo_ekle, tutar_renkleri
from .stil import (TARIH_BICIMI, RaporStili, baslik_bandi, genislikler, rozet, satir_bicimle, satir_tonu, sutun_genisligi, toplam_satiri,
                   tutar_degeri, yazi)
from .veri import RaporVerisi

GUNLUK_ISLEMLER = "Daily Transactions"  # Tuğçe'nin şablonundaki sayfa adı (her dilde aynı: T-Base ile aynı dil)
# Şablonun sütunları: T-Base "Bank Reconciliation" dışa aktarımının düzeni + Tuğçe'nin kendi kurduğu kontrol sütunları. N (kaynak)
# sayfada raporun dilinde yazılır (etiketler "kaynak_basligi"; Türkçesi buradakiyle aynı); ötekiler iki dilde aynı.
GUNLUK_BASLIKLAR = ("#", "Bank", "Branch", "Currency", "Account No", "SAP Account No", "TBASE End Amount", "SAP End Amount",
                    "Difference (TBASE − SAP)", "Bank Amount", "Control (Bank − TBASE)", "Result", "KONTROL", "Banka (kaynak)", "Comment")
BASLIK_SATIRI = 5  # 1–3 başlık bloğu, 4 boşluk
_KAYNAK_SUTUNU, _SONUC_SUTUNU, _NOT_SUTUNU = 14, 12, 3
_TURLER = "owwokmtttttooww"  # stil.satir_bicimle sütun türleri (o ortalı, w sarmalı, m metin, k IBAN, t tutar)
# Kapanış tutarı 17 (sığmayan sayı "####" olur; -9.999.999.999,99 sığar), IBAN 29 (Consolas), sonuç 21 (en uzun rozet), fark ve
# kontrol 21 (başlık tek satır: Calibri kalın 10'da "Difference (TBASE − SAP)" ~138 px), açıklama 54 (neden cümlesi çoğunlukla tek
# satır). Yazdırma iki kâğıt enine, A–B her kâğıtta tekrar eder (excel.py, sayfa.py): kısa adlarla 1. kâğıt A–K, 2. kâğıt A–B + L–O,
# ölçek ~%77; 26 harflik şube adıyla 1. kâğıt A–J, ölçek ~%76 (Excel 16'nın kendi PDF'inde ölçüldü, 30.09).
_GENISLIK = (5, 20, 12, 9, 29, 15, 17, 17, 21, 17, 21, 21, 10, 30, 54)
# Şube (C): yukarıdaki 12 alt sınır; sütun yazılan adların en uzununa göre genişler (stil.sutun_genisligi), en çok 34, sarmalı.
# 🔴 T-57 düzeltmesi (30.09, ürün sahibi gerçek 3 Ağustos raporunda): şube 12 genişlikte 'ÖRNEKTEPE KURUMSAL' gibi 18–26 harflik adları
# kesiyordu (sağındaki para birimi dolu olduğu için yazı taşamıyordu). Üst sınırı aşan ad kesilmez, alt satıra geçer.
# Banka (B) 20'de SABİT ve sarmalı: uzun banka adı iki satıra geçer (hücre dikeyde ortalı). 🔴 T-96 denetimi (30.09): B de ada göre
# genişliyordu; B yazdırmada her kâğıtta tekrar ettiği için her karakteri iki kez yer tutuyor, 29'a genişleyince ölçek ~%76'dan ~%70'e
# düşüyordu (aynı uzun adlarla, Excel PDF'i).
_AD_UST_SINIRI = 34


def _toplamlar(veri: RaporVerisi, pb: str) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Para biriminin TBASE, SAP, fark ve banka toplamı — fark iki bağımsız yoldan (satır farklarının toplamı = toplamların farkı)."""
    satirlar = [s for s in veri.sonuclar if s["hesap"]["paraBirimi"] == pb]  # type: ignore[index]
    tbase = topla([Decimal(str(s["tbase"])) for s in satirlar if s["tbase"] is not None])
    sap = topla([Decimal(str(s["sap"])) for s in satirlar if s["sap"] is not None])
    banka = topla([Decimal(str(s["banka"])) for s in satirlar if s["banka"] is not None])
    tam = [s for s in satirlar if s["tbase"] is not None and s["sap"] is not None and s["farklar"]["tbaseSap"] is not None]  # type: ignore[index]
    fark = topla([Decimal(str(s["farklar"]["tbaseSap"])) for s in tam])  # type: ignore[index]
    kontrol = topla([Decimal(str(s["tbase"])) for s in tam]) - topla([Decimal(str(s["sap"])) for s in tam])
    if fark != kontrol:
        raise TutarHatasi("toplam", f"{pb}: fark toplamı {fark} ≠ toplamların farkı {kontrol}")
    return tbase, sap, fark, banka


def para_birimi_sirasi(birimler: set[str]) -> list[str]:
    """Toplamların sırası: TRY önde (günün ana para birimi), sonra alfabetik."""
    return sorted(birimler, key=lambda pb: (pb != "TRY", pb))


def _banka_notu(veri: RaporVerisi, birimler: list[str], dil: str) -> tuple[str, str]:
    """Toplamların altındaki iki satırlık not: banka toplamının kapsamı ve para birimi başına okunan / bütün hesap sayısı."""
    m = METIN[dil]
    kapsam = ", ".join(m["kapsam"].format(pb=pb, okunan=sum(1 for s in veri.sonuclar if s["hesap"]["paraBirimi"] == pb  # type: ignore[index]
                                                                and s["banka"] is not None),
                                          toplam=sum(1 for s in veri.sonuclar if s["hesap"]["paraBirimi"] == pb))  # type: ignore[index]
                       for pb in birimler)
    return m["banka_notu"], m["kapsam_notu"].format(kapsam=kapsam)


def gunluk_islemler_sayfasi(ws, veri: RaporVerisi, dil: str, stil: RaporStili, logo: bytes | None) -> None:  # type: ignore[no-untyped-def]
    m = METIN[dil]
    sube = sutun_genisligi((s["kaynak"].get("sube") for s in veri.sonuclar), _GENISLIK[2], _AD_UST_SINIRI)  # type: ignore[union-attr]
    genislikler(ws, *_GENISLIK[:2], sube, *_GENISLIK[3:])  # banka (B) sabit: her kâğıtta tekrar eder (yukarıda _AD_UST_SINIRI notu)
    logo_ekle(ws, logo)  # A1 (sayfada tek resim)
    ws["C1"] = m["baslik"]
    ws["C2"] = f"{veri.sirket_adi} ({veri.sirket_kodu})" if veri.sirket_kodu else ""
    ws["C3"] = datetime(veri.tarih.year, veri.tarih.month, veri.tarih.day)
    ws["C1"].font, ws["C2"].font, ws["C3"].font = yazi(16, stil.marka.ana, kalin=True), stil.alt_baslik, stil.alt_baslik
    ws["C3"].number_format = TARIH_BICIMI
    for hucre in ("C1", "C2", "C3"):  # tarih de metinle aynı kenarda (sola)
        ws[hucre].alignment = Alignment(horizontal="left", vertical="center")
    for satir, yukseklik in ((1, 24), (2, 17), (3, 17), (4, 10)):
        ws.row_dimensions[satir].height = yukseklik
    for sutun, baslik in enumerate(GUNLUK_BASLIKLAR, start=1):
        ws.cell(row=BASLIK_SATIRI, column=sutun, value=m["kaynak_basligi"] if sutun == _KAYNAK_SUTUNU else baslik)
    baslik_bandi(ws, BASLIK_SATIRI, len(GUNLUK_BASLIKLAR), stil)
    satir = BASLIK_SATIRI
    for sira, s in enumerate(veri.sonuclar, start=1):
        satir += 1
        h, f, k = s["hesap"], s["farklar"], s["kaynak"]  # type: ignore[index]
        kaynak = k.get("epostaKonusu") or k.get("ekstreDosyasi") or (m["istekle"] if s["banka"] is None else "")  # type: ignore[union-attr]
        for sutun, deger in enumerate(
                [sira, h.get("banka", ""), k.get("sube", ""), h["paraBirimi"], h["iban"], k.get("sapHesapNo", ""),  # type: ignore[union-attr]
                 tutar_degeri(s["tbase"]), tutar_degeri(s["sap"]), tutar_degeri(f["tbaseSap"]), tutar_degeri(s["banka"]),  # type: ignore[index]
                 tutar_degeri(f["bankaTbase"]), SONUC[dil][str(s["sonuc"])], "", kaynak, s["sebep"]], start=1):  # type: ignore[index]
            ws.cell(row=satir, column=sutun, value=deger)
        satir_bicimle(ws, satir, _TURLER, stil, satir_tonu(str(s["sonuc"])))
        rozet(ws.cell(row=satir, column=_SONUC_SUTUNU), str(s["sonuc"]))
    satir += 1  # şablondaki gibi: veri ile toplamlar arasında bir boş satır
    birimler = para_birimi_sirasi({str(s["hesap"]["paraBirimi"]) for s in veri.sonuclar})  # type: ignore[index]
    for pb in birimler:
        satir += 1
        tbase, sap, fark, banka = _toplamlar(veri, pb)
        for sutun, deger in ((1, m["toplam_pb"].format(pb=pb)), (4, pb), (7, tbase), (8, sap), (9, fark), (10, banka)):
            ws.cell(row=satir, column=sutun, value=deger)
        satir_bicimle(ws, satir, _TURLER, stil)
        toplam_satiri(ws, satir, len(GUNLUK_BASLIKLAR), stil)
        ws.cell(row=satir, column=1).alignment = Alignment(horizontal="left", vertical="center")  # etiket dar A'dan sağa taşsın; tutarlarla aynı hizada
    if veri.sonuclar:
        son, ilk = satir, BASLIK_SATIRI + 1
        tutar_renkleri(ws, f"G{ilk}:K{son}", f"I{ilk}:I{son} K{ilk}:K{son}")
        for metin in _banka_notu(veri, birimler, dil):  # C'den: yazdırmada her kâğıtta tekrar eden A–B'ye düşüp kesilmesin
            satir += 1
            ws.cell(row=satir, column=_NOT_SUTUNU, value=metin).font = stil.not_yazisi
    ws.freeze_panes = ws.cell(row=BASLIK_SATIRI + 1, column=3)
