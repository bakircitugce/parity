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
- "Daily Transactions": her hesap bir satır, Tuğçe'nin sütunları ve FORMÜLLERİ — T-193'ten beri Q'dan sonrası bir sağda (şablonda
  Q =+M, R =+O, S =+Q−R, V =L−M, W =N−O; üretilen Excel'de R =+M, S =+O, T =+R−S, W =L−M, X =N−O; Parameters'ta para birimi başına
  =+SUMIF(I:I,B,R:R)). T-Base'in yazımı: para birimi "TL" (TRY değil), IBAN dörtlü boşluklu, banka adı T-Base'in
  metni, Begin/End Amount T-Base dökümünden. KONTROL: ay sonu istisnası işaretli hesapta "PAYROLL" (Tuğçe'nin etiketi). Banka:
  payroll (ay sonu istisnası) hesapta HEP boş — ekstresi gelse de, hesap listesinde yazı olsa da (T-129: Tuğçe'nin 05.08 ve Eylül
  dosyalarında PAYROLL olan 64 satırın 64'ünde boş; Garanti TL payroll'un ekstresi geldiği gün de). Öteki hesaplarda hesap listesinde
  bu hesap için sabitlenen yazı (standart_banka_yazisi — Tuğçe'nin o hesap için hep yazdığı metin; ürün sahibi 03.10 "onun yazdığı gibi
  sabitle") olduğu gibi; yazı boşsa ekstrenin geldiği e-postanın konusu → dosya adı → "Mail ile talep ediliyor: <gönderici>".
  Koşullu biçim (S:T ≠ 0 kırmızı) satır sayısına göre uzatılır. Günün ekstre dosyaları tablonun altına simge olarak gömülür
  (gomme.py), Tuğçe'nin dizilişiyle (simge_dizilisi.py: son satırın 6 altında tek sıra, G'den başlar, H'den 95 pt aralıkla).
  T-193 (Tuğçe 10.10 "geliştirme önerileri"; 01.11 cevabı: P'ye banka bakiyesi, yanına yeni sütun, "kaydırma yapabiliriz"): şablonun
  dar "#" ayracı P "Bank Statement Balance" olur = o hesabın ekstresinden okunan banka kapanışı (sonuç satırındaki; sayı hücresi);
  Q'da yeni sütun açılır "Bank Statement Balance Control" = SAP = T-Base = Banka mı — motorun kararı yeniden hesaplanmaz: sonuç OK ise
  "OK" (çalıştırmanın toleransıyla eşit), banka kapanışı varken OK değilse "NOT OK" (FARK; PARA BİRİMİ FARKLI, BAKİYE BOŞ, RAPORDA
  YOK'ta da karşılaştırma tutmamıştır), banka kapanışı yoksa (ekstre yok, payroll, okunamadı, mükerrer, yanlış gün) ikisi de BOŞ.
  Tuğçe'nin Q..W'si R..X'e kayar (_p_q_sutunlarini_ac: hücreler, genişlikler, S:T → T:U koşullu biçimi, SUMIF Q:Q → R:R; 🔴 openpyxl
  insert_cols yalnız hücreleri kaydırır — formül ve koşullu biçim kaydırılmazsa Parameters toplamları sessizce Q'daki yazıya bakar).
  Başlıklar Control bloğunun biçimiyle; "NOT OK" T:U'nun ≠ 0 kuralıyla aynı kırmızı (şablonun dxf'i; PAYROLL'un rengi). Genişleyen P ve
  yeni Q simgelerin (sütun, ofset) çapasını değiştirir, mutlak yerini değil (simge_dizilisi.py mutlak x'ten hesaplar;
  test_standart_tugce_birebir mutlak yerle kıyaslar).
- "Investment (Vadeli)" ve FX'in kontrol formülleri: standart_islem.py (T-Base vadeli listesi; Tuğçe'nin W:Z 6–14 ve AB 6–11
  formülleri veri olmasa da). Investment'ta satır varsa listenin Parity görünümü resim olarak tablonun (kontrol satırları dahil) 3
  altında F'de — 1–9 satırda F17 (Tuğçe'nin ekran görüntüsünün yeri: 05.08 E17, Eylül F17–F21); resim formüllerin üstüne binmez.
  T-217: vadeli satırlarına bağlanan talimatların sayfa resmi o resmin altında, yan yana (talimat_belgesi.py; Tuğçe'nin elle yaptığı gibi);
  döviz işlemlerine bağlananlarınki FX'te F6'daki görünümün altında.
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
from openpyxl.formatting.formatting import ConditionalFormattingList
from openpyxl.formatting.rule import Rule
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_to_tuple, range_boundaries
from openpyxl.worksheet.worksheet import Worksheet
from PIL import Image

from .ekran_resmi import baslik as resim_basligi
from .ekran_resmi import bos_liste_png, tbase_tablosu_png, vadeli_tablosu_png
from .excel import sabit_zip
from .gomme import nesneleri_gom
from .islem_etiketleri import DOVIZ_KOLONLARI, ISLEM, KREDI_KOLONLARI
from .islem_sayfalari import _liste_durumu  # noqa: PLC2701 — Loan / FX sayfasının durum cümlesiyle tek kaynak
from .simge_dizilisi import simge_yerleri
from .standart_islem import kontrol_formulleri, vadeli_listesi, vadeli_sayfasi
from .standart_ortak import (DOVIZ, EKRAN, GUNLUK, ILK_SATIR, KREDI, SAYFALAR, VADELI, iban_bosluklu, kosullu_bicimi_uzat,  # buradan da açık
                             ornek_bicimi_kopyala, resim_ekle, sayi, tbase_para_birimi)
from .talimat_belgesi import GomulecekTalimat, talimat_resimlerini_ekle
from .veri import RaporVerisi

SABLON = Path(__file__).with_name("sablon") / "standart.xlsx"
BANKA_BAKIYESI, BANKA_KONTROLU = 16, 17  # P, Q — T-193 (Tuğçe 01.11): P şablonun "#" ayracı yerine, Q araya açılır
GUNLUK_SUTUNLAR = range(6, 25)  # F..X — üretilen sayfada Tuğçe'nin sütunları (şablonda F..W; Q'dan sonrası bir sağa kaymış)
GUNLUK_YAZILAN = GUNLUK_SUTUNLAR  # biçimi örnek satırdan kopyalanan sütunlar
YENI_BASLIKLAR = {BANKA_BAKIYESI: "Bank Statement Balance", BANKA_KONTROLU: "Bank Statement Balance Control"}
YENI_GENISLIKLER = {BANKA_BAKIYESI: 24, BANKA_KONTROLU: 30}  # başlık tek satırda sığsın (Tuğçe'nin başlıkları sarılmaz)
KONTROL_OK, KONTROL_NOT_OK = "OK", "NOT OK"  # Tuğçe'nin sözleri (01.11 cevabı: "Sonuç OK / NOT OK olarak gösterilebilir")
SABLON_KOSULLU, SABLON_SUMIF, SABLON_KONTROL = "S6:T37", "Q:Q", 20  # şablondaki (Tuğçe'nin) yerler; üretilen sayfada bir sağda
PARAMETRE_PARA_SATIRLARI = {"CHF": 16, "EUR": 17, "GBP": 18, "TL": 19, "USD": 20}  # Parameters bloğundaki SUMIF satırları
ISTEKLE = "Mail ile talep ediliyor"
PAYROLL = "PAYROLL"
EKRAN_RESMI_HUCRESI, EKRAN_RESMI_OFSETI = "A5", (461818, 11547)  # Tuğçe'nin 05.08 T-Base görüntüsünün çapası (EMU; B'nin ~8 pt solu)
LISTE_RESMI_HUCRESI, VADELI_RESMI_BOSLUK = "F6", 3  # görünüm resimleri: Tuğçe'nin ekran görüntülerinin yerleri
LISTE_RESIMLERI = {KREDI: ("kredi", resim_basligi("T-Base Loan listesi"), KREDI_KOLONLARI),
                   DOVIZ: ("doviz", resim_basligi("T-Base FX listesi"), DOVIZ_KOLONLARI)}  # sayfa → (liste, resmin başlığı, T-Base sütunları)


@dataclass(frozen=True)
class GomulecekBelge:
    ad: str  # simgenin altındaki yazı ve nesnenin içindeki dosya adı — T-188 görünen ad ("07102026 ZIRAAT 6001 TRY.pdf"; veri.gomulecek_dosyalar)
    icerik: bytes


def _sap_hesap_no(deger: object) -> object:
    metin = str(deger or "").strip()
    if not metin:
        return None
    return int(metin) if metin.isdigit() else metin  # T-Base dökümünde sayı hücresi


def _banka_kaynagi(s: dict[str, object]) -> str | None:
    """Tuğçe'nin "Banka" (şablonda U, üretilen sayfada V) hücresi: payroll (ay sonu istisnası) hesapta HEP boş — ekstresi gelse de, listede yazı olsa da; öteki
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


def _banka_kontrolu(s: dict[str, object]) -> str | None:
    """T-193 "Bank Statement Balance Control": motorun kararı — OK ise üçü eşittir (çalıştırmanın toleransıyla), banka kapanışı varken
    OK değilse eşit değildir (FARK; PARA BİRİMİ FARKLI, BAKİYE BOŞ, RAPORDA YOK'ta da karşılaştırma tutmamıştır); kapanış yoksa boş."""
    if s["banka"] is None:
        return None
    return KONTROL_OK if s["sonuc"] == "ok" else KONTROL_NOT_OK


def _sagda(sutun: int) -> int:
    """Şablondaki sütun numarası → üretilen sayfadaki (Q ve sonrası bir sağa; T-193)."""
    return sutun + 1 if sutun >= BANKA_KONTROLU else sutun


def _araligi_kaydir(aralik: str) -> str:
    """Koşullu biçim aralığı (ör. S6:T37) açılan sütuna göre; Q'nun solundakiler (K1:K1048576) olduğu gibi."""
    ilk_s, ilk_r, son_s, son_r = range_boundaries(aralik)
    return f"{get_column_letter(_sagda(ilk_s))}{ilk_r}:{get_column_letter(_sagda(son_s))}{son_r}"


def _sumif_sutunu() -> str:
    """Parameters'ın SUMIF'inin baktığı T-Base End Amount sütunu, üretilen sayfada (şablonda Q:Q)."""
    harf = get_column_letter(_sagda(17))
    return f"{harf}:{harf}"


def _p_q_sutunlarini_ac(ws: Worksheet) -> None:
    """T-193 (Tuğçe 01.11): Q'da bir sütun açılır — Tuğçe'nin Q..W'si R..X'e kayar: hücreler (openpyxl insert_cols), sütun genişlikleri,
    koşullu biçim aralıkları ve Parameters'ın SUMIF'i (Q:Q → R:R) burada elle (openpyxl bunları kaydırmaz). Sonra P "Bank Statement
    Balance" (tutar; R6'nın — şablonda Q6 — biçimi) ve Q "Bank Statement Balance Control" (yazı; KONTROL'ün biçimi); başlıklar Control
    bloğunun son başlığının (X5) biçimiyle; Control bandı (3. ve 4. satır) ve "Control" yazısı P'den başlar; genişlik başlık sığsın diye."""
    ws.insert_cols(BANKA_KONTROLU)
    for sutun in range(GUNLUK_SUTUNLAR[-1], BANKA_KONTROLU, -1):  # X ← W, …, R ← Q
        ws.column_dimensions[get_column_letter(sutun)].width = ws.column_dimensions[get_column_letter(sutun - 1)].width
    for sutun, genislik in YENI_GENISLIKLER.items():
        ws.column_dimensions[get_column_letter(sutun)].width = genislik
    for sutun in range(BANKA_BAKIYESI, GUNLUK_SUTUNLAR[-1] + 1):
        ws.column_dimensions[get_column_letter(sutun)].reindex()  # min/max kaydederken dolar; simge_dizilisi genişliği önce okur
    eski = [(str(cf.sqref), list(cf.rules)) for cf in ws.conditional_formatting]
    ws.conditional_formatting = ConditionalFormattingList()
    for aralik, kurallar in eski:
        for kural in kurallar:
            ws.conditional_formatting.add(" ".join(_araligi_kaydir(parca) for parca in aralik.split()), kural)
    for satir in PARAMETRE_PARA_SATIRLARI.values():
        hucre = ws.cell(row=satir, column=3)
        hucre.value = str(hucre.value).replace(SABLON_SUMIF, _sumif_sutunu())
    baslik_satiri = ILK_SATIR - 1
    sagdaki = BANKA_KONTROLU + 1  # şablonun Q'su (Control bloğunun ilk sütunu), kaymış hâliyle
    for sutun, baslik in YENI_BASLIKLAR.items():
        for band in (baslik_satiri - 2, baslik_satiri - 1):  # Control bandı
            ws.cell(row=band, column=sutun)._style = copy(ws.cell(row=band, column=sagdaki)._style)  # noqa: SLF001
        ws.cell(row=baslik_satiri, column=sutun, value=baslik)._style = copy(ws.cell(row=baslik_satiri, column=GUNLUK_SUTUNLAR[-1])._style)  # noqa: SLF001
    bant = ws.cell(row=baslik_satiri - 2, column=sagdaki)  # "Control" yazısı şablonda Q3'teydi → bandın yeni başına (P3)
    ws.cell(row=baslik_satiri - 2, column=BANKA_BAKIYESI, value=bant.value)
    bant.value = None
    ws.cell(row=ILK_SATIR, column=BANKA_BAKIYESI)._style = copy(ws.cell(row=ILK_SATIR, column=sagdaki)._style)  # noqa: SLF001 — tutar
    ws.cell(row=ILK_SATIR, column=BANKA_KONTROLU)._style = copy(ws.cell(row=ILK_SATIR, column=_sagda(SABLON_KONTROL))._style)  # noqa: SLF001 — yazı


def _not_ok_bicimi(ws: Worksheet, son: int) -> None:
    """T-193: Q'daki "NOT OK" T:U'nun (şablonda S:T) ≠ 0 kuralıyla AYNI kırmızı — şablonun dxf'i yeniden kullanılır (PAYROLL'un rengi);
    satır sayısına göre. Öncelik mevcut kuralların sonrası (çakışmasın)."""
    kurallar = [(str(cf.sqref), k) for cf in ws.conditional_formatting for k in cf.rules]
    baslangic = _araligi_kaydir(SABLON_KOSULLU).split(":")[0]
    _, ornek = next((aralik, k) for aralik, k in kurallar if aralik.startswith(baslangic))
    oncelik = max(int(k.priority or 0) for _, k in kurallar) + 1
    harf = get_column_letter(BANKA_KONTROLU)
    ws.conditional_formatting.add(f"{harf}{ILK_SATIR}:{harf}{son}",
                                  Rule(type="cellIs", operator="equal", formula=[f'"{KONTROL_NOT_OK}"'], dxf=ornek.dxf, priority=oncelik))


def _gunluk_sayfasi(ws: Worksheet, veri: RaporVerisi) -> int:
    """Daily Transactions satırlarını yazar; son veri satırının numarasını döner."""
    _p_q_sutunlarini_ac(ws)
    tbase_son, sap_son = get_column_letter(_sagda(17)), get_column_letter(_sagda(18))  # Tuğçe'nin Q ve R'si, kaymış hâliyle (R, S)
    satir = ILK_SATIR - 1
    for sira, s in enumerate(veri.sonuclar, start=1):
        satir += 1
        h, k = s["hesap"], s["kaynak"]  # type: ignore[index]
        ornek_bicimi_kopyala(ws, satir, GUNLUK_YAZILAN)
        # Tuğçe'nin formülleri şablondaki sütun numarasıyla anılır, Q'dan sonrası bir sağa yazılır (T-193): =+Q−R → =+R−S
        degerler = {
            6: sira, 7: k.get("bankaMetni") or h.get("banka") or None, 8: k.get("sube") or None,  # type: ignore[union-attr]
            9: tbase_para_birimi(str(h["paraBirimi"])), 10: iban_bosluklu(str(h["iban"])), 11: _sap_hesap_no(k.get("sapHesapNo")),  # type: ignore[union-attr]
            12: sayi(k.get("tbaseAcilis")), 13: sayi(s["tbase"]), 14: sayi(k.get("sapAcilis")), 15: sayi(s["sap"]),  # type: ignore[union-attr]
            BANKA_BAKIYESI: sayi(s["banka"]), BANKA_KONTROLU: _banka_kontrolu(s),  # T-193: P, Q
            _sagda(17): f"=+M{satir}", _sagda(18): f"=+O{satir}", _sagda(19): f"=+{tbase_son}{satir}-{sap_son}{satir}",
            _sagda(SABLON_KONTROL): PAYROLL if s.get("istisna") else None, _sagda(21): _banka_kaynagi(s),
            _sagda(22): f"=L{satir}-M{satir}", _sagda(23): f"=N{satir}-O{satir}",
        }
        for sutun, deger in degerler.items():
            ws.cell(row=satir, column=sutun, value=deger)
    son = max(satir, ILK_SATIR)
    kosullu = _araligi_kaydir(SABLON_KOSULLU)  # T6:U37
    kosullu_bicimi_uzat(ws, kosullu, f"{kosullu.split(':')[0]}:{kosullu.split(':')[1].rstrip('0123456789')}{son}")
    _not_ok_bicimi(ws, son)
    # Parameters: şablondaki beş para birimi kalır (SUMIF); günde başka para birimi varsa altına eklenir
    ekstra = sorted({tbase_para_birimi(str(s["hesap"]["paraBirimi"])) for s in veri.sonuclar} - set(PARAMETRE_PARA_SATIRLARI))  # type: ignore[index]
    for i, pb in enumerate(ekstra):
        r = max(PARAMETRE_PARA_SATIRLARI.values()) + 1 + i
        for sutun in (2, 3):
            ws.cell(row=r, column=sutun)._style = copy(ws.cell(row=PARAMETRE_PARA_SATIRLARI["USD"], column=sutun)._style)  # noqa: SLF001
        ws.cell(row=r, column=2, value=pb)
        ws.cell(row=r, column=3, value=f"=+SUMIF(I:I,B{r},{_sumif_sutunu()})")
    return son


def _kopru(ws: Worksheet, adres: str) -> None:
    if adres:
        ws["B16"].hyperlink = adres


def _liste_cumlesi(veri: RaporVerisi, liste: str) -> str:
    """Kredi / döviz listesinin durum cümlesi (Türkçe): "işlem yok" beyanı ya da "kontrol edilmedi" — işlem mutabakatı kapalıyken ya da
    liste bilgisi yokken de "kontrol edilmedi" (liste de beyan da yok)."""
    bilgi = (veri.islemler or {}).get(liste) or {"durum": "yuklenmedi"}
    return _liste_durumu(bilgi, liste, ISLEM["tr"])[0]  # type: ignore[arg-type]


def _gorunum_resimleri(wb, veri: RaporVerisi, vadeli_son: int, talimatlar: Sequence[GomulecekTalimat]) -> None:  # type: ignore[no-untyped-def]
    """T-Base görünüm resimleri (ekran_resmi.py), Tuğçe'nin ekran görüntülerinin yerlerine: Screen A5 (+ Tuğçe'nin uzaklığı); Investment
    satır varsa tablonun (kontrol formülü satırları dahil) VADELI_RESMI_BOSLUK altında F'de (satır yoksa resim yok, başlıklar kalır) ve
    altında satırlara bağlanan talimatların sayfa resmi (T-217); Loan / FX F6'da tek durum satırıyla. Yalnız T-Base verisi varken (sonuç
    yoksa hiç resim yok). ⚠️ Daily Transactions'a resim konmaz: gomme.py OLE nesneleri oraya koyar."""
    if not veri.sonuclar:
        return
    resim_ekle(wb[EKRAN], tbase_tablosu_png(veri), EKRAN_RESMI_HUCRESI, EKRAN_RESMI_OFSETI)
    satirlar, dosya_adi = vadeli_listesi(veri)
    if satirlar:
        png, satir = vadeli_tablosu_png(satirlar, dosya_adi), vadeli_son + VADELI_RESMI_BOSLUK
        resim_ekle(wb[VADELI], png, f"F{satir}")
        talimat_resimlerini_ekle(wb[VADELI], [t for t in talimatlar if t.liste == "vadeli"], satir, _boy(png))
    for ad, (liste, baslik, sutunlar) in LISTE_RESIMLERI.items():
        png = bos_liste_png(baslik, sutunlar, _liste_cumlesi(veri, liste))
        resim_ekle(wb[ad], png, LISTE_RESMI_HUCRESI)
        bagli = [t for t in talimatlar if t.liste == liste]  # T-217: döviz işlemine bağlanan talimat FX'te (kredi talimatı henüz yok)
        talimat_resimlerini_ekle(wb[ad], bagli, coordinate_to_tuple(LISTE_RESMI_HUCRESI)[0], _boy(png))


def _boy(png: bytes) -> int:
    """Resmin pikselle boyu (altına dizilen talimat resimlerinin yeri için)."""
    return Image.open(io.BytesIO(png)).height


def standart_olustur(veri: RaporVerisi, belgeler: Sequence[GomulecekBelge] = (), *, arsiv_baglantisi: str = "",
                     talimatlar: Sequence[GomulecekTalimat] = ()) -> bytes:
    """Günün standart Excel'i: şablon + sonuçlar (+ gömülü belgeler, + vadelilere bağlanan talimatların sayfa resmi — T-217). Aynı
    çalıştırma → aynı baytlar."""
    wb = load_workbook(SABLON)
    assert [ws.title for ws in wb.worksheets] == list(SAYFALAR), "şablonun sayfaları"
    son = _gunluk_sayfasi(wb[GUNLUK], veri)
    vadeli_son = vadeli_sayfasi(wb[VADELI], veri)
    kontrol_formulleri(wb[DOVIZ], ILK_SATIR)  # FX'te liste yok (bu sürüm): Tuğçe'nin AB6:AB11 formülleri yine durur
    simgeler = simge_yerleri(wb[GUNLUK], belgeler, son)  # sütun genişlikleri şablondan, kaydetmeden önce
    for ad in (VADELI, KREDI, DOVIZ):
        _kopru(wb[ad], arsiv_baglantisi)
    _gorunum_resimleri(wb, veri, vadeli_son, talimatlar)  # gömmeden ÖNCE: resimler openpyxl'in kaydıyla pakete girer, OLE nesneleri sonra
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
