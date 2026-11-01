"""
Günün mutabakat raporu (Excel) — Özet · Sonuçlar · Dosyalar · Daily Transactions sayfaları; işlem mutabakatı açıkken (T-42,
ISLEM_MUTABAKATI; veri.islemler dolu) ardından Investment (Vadeli) · Loan (Kredi) · FX (Döviz) (islem_sayfalari.py). Kapalıyken bu
sayfalar hiç eklenmez: rapor bugünküyle bayt bayt aynı.

- Tutarlar SAYI hücresidir (Excel'de toplanabilir, biçimi "#,##0.00"). Excel en çok 15 anlamlı haneyi kesin tutar;
  daha uzun tutar (pratikte olmaz) kuruş kaybolmasın diye METİN yazılır (stil.tutar_degeri; burada `_tutar` adıyla da).
- Görünüm ortak katmandan (stil.py hücre, sayfa.py sayfa düzeyi; T-57): marka renkleri, ekrandaki durum renkleri (OK dışı satır açık
  tonda, sonuç hücresi rozet, OK satırı dolgusuz), ızgarasız tablolar, eksi tutar kırmızı / farkta sıfır soluk, yazdırma ayarı.
  Özet (gun_ozet.py) ve Daily Transactions (gunluk_islemler.py) ayrı dosyada; Sonuçlar ve Dosyalar burada.
- Yazdırma: 15 sütunlu Sonuçlar ve Daily Transactions iki kâğıt enine (kimlik sütunu her kâğıtta); Özet ve Dosyalar tek kâğıt enine.
  🔴 T-57 denetimi (29.09): tek kâğıda sığdırılan geniş sayfalar %52 ölçekle, 5,2 pt yazıyla basılıyordu (sayfa.py).
- Sonuçlar'da hesap sütunu başlıkla birlikte donuk (B2): sağa kaydırınca satırın hangi hesaba ait olduğu görünür (T-57 denetimi).
- Sayfa ve başlıklar seçilen dilde (tr/en); tarih hücreleri gerçek tarih, görünen saatler Türkiye saati (gerçek tarih-saat hücresi);
  kişiler kullanıcı adıyla (veri.py: kanıt sonradan değişmesin).
- Dosyanın iç zaman damgaları çalıştırmanın zamanıdır (UTC): aynı çalıştırma için aynı dosya çıkar (kanıt paketi bunu kullanır).
- Kullanıcıdan gelen her yazı (onay notu, dosya adı, bildiren…) METİN hücresidir: "=" ile başlasa da formül olmaz (GPT S8).
- Sonuçlar sayfası makinece okunur (test_rapor, kabul): başlık 1. satırda, her hesaba bir satır, altında satır yok; sütun yerleri sabit.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime, timezone

from openpyxl import Workbook

from .etiketler import DOSYA_TURU, GOMME, METIN, SONUC, TUTMAYAN, dil_sec
from .gun_ozet import alt_baslik, ozet_sayfasi
from .gunluk_islemler import BASLIK_SATIRI, GUNLUK_ISLEMLER, gunluk_islemler_sayfasi
from .islem_sayfalari import islem_sayfalari
from .sayfa import belge_ozellikleri, sayfa_duzeni, tutar_renkleri
from .stil import GRI, TUTAR_BICIMI, Marka, RaporStili, baslik_bandi, genislikler, rozet, satir_bicimle, satir_tonu, tutar_degeri, yerel_saat
from .veri import RaporVerisi

__all__ = ["TUTAR_BICIMI", "GUNLUK_ISLEMLER", "excel_olustur", "sabit_zip"]

_tutar = tutar_degeri  # testler (test_rapor) bu adla kullanır

_SONUC_ALANLARI = ("hesap", "iban", "para_birimi", "sap", "tbase", "banka", "f_bs", "f_bt", "f_ts", "sonuc", "tutmayan", "neden",
                   "rapor_satiri", "ekstre", "hucre")
_SONUC_TURLERI = "wkottttttomwowm"  # stil.satir_bicimle: w sarmalı, k IBAN (Consolas), o ortalı, t tutar, m metin
# Genişlikler Calibri/Consolas ölçüsüyle (T-57): hesap 20 ("H5 Tahsilat ve POS" gibi adlar iki satıra kaymasın), kapanış tutarı 17
# (sığmayan sayı "####" olur; -9.999.999.999,99 sığar), IBAN 29 (Consolas 9, 26 karakter), sonuç 21 ("DUPLICATE DOCUMENT" rozeti),
# neden 56 (tipik neden tek satır, uzunu iki; iki kâğıt enine basıldığı için kâğıtta yer var)
_SONUC_GENISLIK = (20, 29, 9, 17, 17, 17, 16, 16, 16, 21, 12, 56, 9, 28, 16)
_DOSYA_ALANLARI = ("ad", "tur", "bicim", "boyut", "ozet_sha", "eklendi", "yukleyen", "gorunen_ad", "standart_excel")
_DOSYA_TURLERI = "wmoaksmww"  # a boyut ("#,##0"), k SHA-256 (Consolas), s yerel saat
# E: SHA-256, 64 karakter Consolas 9 (≈460 px); H: "07102026 AKBANK 6 HESAP TRY.pdf"; I: T-187 durumu — uzun cümle iki satıra sarılır
_DOSYA_GENISLIK = (40, 16, 9, 13, 67, 17, 16, 34, 44)
_DEGISTIRILME = re.compile(rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)")


def sabit_zip(icerik: bytes, zaman: datetime) -> bytes:
    """Zip içindeki bütün parçaların zaman damgasını sabitler (aynı içerik → aynı bayt).
    🔴 27.09.2026: Excel kütüphanesi kaydederken "değiştirilme zamanı"nı (docProps/core.xml) o anın saatiyle kendisi
    yazıyor, verilen zamanı eziyor; iki indirme farklı saniyeye düşünce paket farklı çıkıyordu (test ara sıra yakaladı).
    O alan da burada çalıştırmanın zamanına sabitlenir."""
    damga = zaman.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ").encode("ascii") if zaman.tzinfo else \
        zaman.strftime("%Y-%m-%dT%H:%M:%SZ").encode("ascii")
    cikti = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(icerik)) as giris, zipfile.ZipFile(cikti, "w", zipfile.ZIP_DEFLATED) as yeni:
        for parca in giris.infolist():
            bilgi = zipfile.ZipInfo(parca.filename, date_time=zaman.timetuple()[:6])
            bilgi.compress_type, bilgi.create_system, bilgi.external_attr = zipfile.ZIP_DEFLATED, 3, 0o644 << 16
            veri = giris.read(parca.filename)
            if parca.filename == "docProps/core.xml":
                veri = _DEGISTIRILME.sub(lambda e: e.group(1) + damga + e.group(2), veri)
            yeni.writestr(bilgi, veri)
    return cikti.getvalue()


def _neden(s: dict[str, object]) -> str:
    """Neden hücresi. FARK satırında farkın izi (T-126) aynı hücreye " · " ile eklenir (aciklama.metin'in "ek" ayracı): sütun düzeni,
    başlıklar ve öteki satırlar değişmez; izi olmayan satırda (OK, eski kayıt, uydurma veri) hücre eskisi gibi yalnız neden."""
    iz = s.get("farkinIzi")
    return f"{s['sebep']} · {iz['aciklama']}" if isinstance(iz, dict) and iz.get("aciklama") else str(s["sebep"])


def _sonuc_sayfasi(ws, veri: RaporVerisi, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    m = METIN[dil]
    for sutun, alan in enumerate(_SONUC_ALANLARI, start=1):
        ws.cell(row=1, column=sutun, value=m[alan])
    baslik_bandi(ws, 1, len(_SONUC_ALANLARI), stil)
    for satir, s in enumerate(veri.sonuclar, start=2):
        f, k = s["farklar"], s["kaynak"]
        for sutun, deger in enumerate(
                [s["hesap"]["ad"], s["hesap"]["iban"], s["hesap"]["paraBirimi"], _tutar(s["sap"]), _tutar(s["tbase"]),  # type: ignore[index]
                 _tutar(s["banka"]), _tutar(f["bankaSap"]), _tutar(f["bankaTbase"]), _tutar(f["tbaseSap"]),  # type: ignore[index]
                 SONUC[dil][str(s["sonuc"])], TUTMAYAN[dil][str(s["tutmayan"])], _neden(s), k["raporSatiri"],  # type: ignore[index]
                 k["ekstreDosyasi"], k["kapanisHucresi"]], start=1):  # type: ignore[index]
            ws.cell(row=satir, column=sutun, value=deger)
        satir_bicimle(ws, satir, _SONUC_TURLERI, stil, satir_tonu(str(s["sonuc"])))
        rozet(ws.cell(row=satir, column=10), str(s["sonuc"]))
    if veri.sonuclar:
        son = len(veri.sonuclar) + 1
        tutar_renkleri(ws, f"D2:I{son}", f"G2:I{son}")
    ws.freeze_panes, ws.auto_filter.ref = "B2", ws.dimensions
    genislikler(ws, *_SONUC_GENISLIK)


def _dosya_sayfasi(ws, veri: RaporVerisi, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Kanıt listesi: günün dosyaları (banka → IBAN sırasında, T-189), özetleri (SHA-256), güne ekleniş zamanı (Türkiye saati), yükleyen
    (kullanıcı adı), görünen ad (T-188: "GGAAYYYY BANKA SON4 PB" — standart Excel'deki simgenin ve kanıt paketindeki kaynak
    dosyanın adı; ekstresi olmayan ya da bankası bilinmeyen dosyada boş) ve standart Excel'e nasıl girdiği (T-187, etiketler.GOMME:
    gömüldü / e-postasıyla gömüldü / e-posta yerine bu ek gömüldü / gömülmedi; bilinmeyen kod kendisiyle görünür — sessizce
    kaybolmasın; kodsuz uydurma veride boş). Dosya adı (A) yüklendiği gibi kalır."""
    m = METIN[dil]
    for sutun, alan in enumerate(_DOSYA_ALANLARI, start=1):
        ws.cell(row=1, column=sutun, value=m[alan])
    baslik_bandi(ws, 1, len(_DOSYA_ALANLARI), stil)
    for satir, d in enumerate(veri.dosyalar, start=2):
        gorunen, gomme = d.get("gorunenAd"), d.get("gomme")
        for sutun, deger in enumerate([d["ad"], DOSYA_TURU[dil].get(str(d["tur"]), d["tur"]), d["bicim"], d["boyut"], d["ozet"],
                                       yerel_saat(d["eklendi"]), d["yukleyen"], gorunen if gorunen and gorunen != d["ad"] else None,
                                       GOMME[dil].get(str(gomme), str(gomme)) if gomme else None], start=1):
            ws.cell(row=satir, column=sutun, value=deger)
        satir_bicimle(ws, satir, _DOSYA_TURLERI, stil)
    ws.freeze_panes = "A2"
    genislikler(ws, *_DOSYA_GENISLIK)


def _metin_hucrelerini_sabitle(kitap: Workbook) -> None:
    """"=" ile başlayan yazıları formül değil metin yapar (rapordaki hiçbir hücre formül değildir).
    🔴 GPT incelemesi (27.09.2026, S8): "=1+1" onay notu Excel'e formül olarak yazılıyordu; raporu açan yazılım notu
    hesaplanacak ifade sanabilirdi, notun metni de kayboluyordu."""
    for sayfa in kitap.worksheets:
        for satir in sayfa.iter_rows():
            for hucre in satir:
                if hucre.data_type == "f" and isinstance(hucre.value, str):
                    hucre.data_type = "s"


def excel_olustur(veri: RaporVerisi, dil: str = "tr", logo: bytes | None = None, marka: Marka | None = None) -> bytes:
    """Raporun Excel dosyası (bayt). `logo`: kurum logosu (PNG) — Özet'in sağ üstünde ve Daily Transactions'ın başında (T-41, T-57);
    `marka`: renkler (MARKA_KLASORU/marka.json; verilmezse ekranın varsayılan renkleri)."""
    dil = dil_sec(dil)
    m, stil = METIN[dil], RaporStili(marka)
    kitap = Workbook()
    ozet = kitap.active
    ozet.title = m["ozet"]
    ozet_sayfasi(ozet, veri, dil, stil, logo)
    sonuclar, dosyalar = kitap.create_sheet(m["sonuclar"]), kitap.create_sheet(m["dosyalar"])
    _sonuc_sayfasi(sonuclar, veri, dil, stil)
    _dosya_sayfasi(dosyalar, veri, dil, stil)
    islemler = kitap.create_sheet(GUNLUK_ISLEMLER)
    gunluk_islemler_sayfasi(islemler, veri, dil, stil, logo)
    ek = islem_sayfalari(kitap, veri, dil, stil, logo)  # T-42: yalnız işlem mutabakatı açıkken (yoksa boş)
    ust_bilgi, renk, dt_baslik = f"{m['baslik']} · {alt_baslik(veri)}", stil.marka, f"{BASLIK_SATIRI}:{BASLIK_SATIRI}"
    for ws, sekme, yatay, tekrar, sutun, sigdir in ((ozet, renk.ana, False, None, None, (1, 0)),
                                                    (sonuclar, renk.vurgu, True, "1:1", "A:A", (2, 0)),
                                                    (dosyalar, GRI, True, "1:1", None, (1, 0)),
                                                    (islemler, renk.ana_koyu, True, dt_baslik, "A:B", (2, 0)),
                                                    *((s, renk.ana_koyu, True, t, c, g) for s, t, c, g in ek)):
        sayfa_duzeni(ws, sekme=sekme, yatay=yatay, ust_bilgi=ust_bilgi, sayfa_no=m["sayfa_no"], alt_bilgi=m["alt_bilgi"], tekrar=tekrar,
                     tekrar_sutun=sutun, sigdir=sigdir)
    _metin_hucrelerini_sabitle(kitap)
    belge_ozellikleri(kitap, f"{m['baslik']} · {veri.tarih:%d.%m.%Y}", alt_baslik(veri), veri.zaman)
    akis = io.BytesIO()
    kitap.save(akis)
    return sabit_zip(akis.getvalue(), veri.zaman)
