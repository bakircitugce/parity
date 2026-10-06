"""
Pano dönem raporu (Excel, T-69; görünüm T-57) — Özet · Günler · Bankalar · Hesaplar · Dağılımlar.

- Sayılar dönem analizinden (pano_donem.donem_analizi) geldiği gibi yazılır; burada hesap yapılmaz. Ekran, Excel ve müdürün
  gördüğü rakam aynı kaynaktan çıkar (iki yerde hesap = iki ayrı hata).
- Tutarlar SAYI hücresidir ("#,##0.00", 15 haneye kadar; günün raporuyla aynı kural), oranlar YÜZDE hücresidir ("0.0%"), adetler
  binlik ayraçlı sayı, tarihler gerçek tarihtir. Kullanıcıdan gelen yazılar (neden cümlesi, hesap adı) metin kalır; "=" ile başlasa
  da formül olmaz.
- Görünüm günün raporuyla aynı katmandan (stil.py, sayfa.py): marka renkleri (MARKA_KLASORU/marka.json), ekrandaki durum renkleri (OK
  dışı hesap satırı açık tonda, sonuç hücresi rozet, OK satırı dolgusuz), ızgarasız tablolar, başlık bandı yalnız tablonun sütunlarında,
  oran ve sayı sütunlarında düz dolgulu veri çubuğu (pano_hucre.py, cubuk.py), yazdırma ayarı. Özet pano_ozet.py'de, Günler grafiği ve
  kâğıt planı pano_grafik.py'de.
- Tek kademe onayda (T-62; dönemin bütün çalıştırmaları) Günler'in "Kontrol eden" ve "Onaylayan" sütunları gizlenir: hep boş kalıp
  tablonun üçte birini boş gösteriyor, "onay yapılmamış" izlenimi veriyordu (T-57 denetimi). Başlıkları ve boş hücreleri yerinde kalır.
- Sayfaların makinece okunan düzeni korunur (test_pano_rapor): Günler / Bankalar / Hesaplar'da 1. satır başlık, veri 2. satırdan,
  altında satır yok; Günler'de I'nın sağında hücre yok; Hesaplar'da OK dışı satırın A hücresi düz dolgulu, OK satırı dolgusuz, süzgeç
  ve donuk başlık; Dağılımlar'da kova adı A'da, sayısı B'de.
- Dosyanın iç zaman damgası hazırlanma anıdır, UTC (sabit_zip ile bütün parçalar aynı ana çekilir; aynı girdi → aynı bayt);
  görünen hazırlanma günü Türkiye günüdür.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone

from openpyxl import Workbook

from ..sirketler import Sirket
from .cubuk import duz_cubuklar
from .etiketler import METIN, PANO, PAYROLL, SONUC, dil_sec
from .excel import _metin_hucrelerini_sabitle, sabit_zip
from .ozet_ortak import bosluk
from .pano_grafik import gun_yukseklikleri, gunler_grafigi, gunler_kagidi, kagit_plani
from .pano_hucre import CUBUK_AMBER, CUBUK_KIRMIZI, CUBUK_YESIL, gun, veri_cubugu, yuzde
from .pano_ozet import donem_metni, ozet_sayfasi, sirket_metni
from .sayfa import belge_ozellikleri, sayfa_duzeni
from .stil import (GRI, TARIH_BICIMI, YUZDE_BICIMI, Marka, RaporStili, baslik_bandi, bolum_basligi, genislikler, rozet, satir_bicimle,
                   satir_tonu, yerel_saat)

__all__ = ["TARIH_BICIMI", "YUZDE_BICIMI", "pano_excel_olustur"]

Donem = dict[str, object]
Onaylar = dict[str, dict[str, str]]  # tarih → kademe → kişi(ler)

# Sütun türleri (stil.satir_bicimle): d tarih · a adet · y yüzde · o ortalı · w sarmalı metin · k IBAN (Consolas) · m metin.
# Genişlikler Calibri/Consolas ölçüsüyle (T-57): sonuç rozeti 21 ("DUPLICATE DOCUMENT"), IBAN 28 (26 karakter Consolas 9), oran 16
# (çubuk solda, yazı sağda: ikisi üst üste binmez), onay adları 24 (iki kişinin adı yan yana tek satırda kalsın; kâğıt planı
# satır yüksekliğini buna göre tahmin eder — pano_grafik.AD_PX).
_GUN_TURLERI, _GUN_GENISLIK = "daaayowww", (12, 10, 8, 12, 16, 12, 24, 24, 24)
_BANKA_TURLERI, _BANKA_GENISLIK = "waaaayo", (28, 10, 12, 9, 12, 16, 21)
# Hesaplar C banka 28 ve J neden 56: Excel yazdırırken (yazıcının yazı ölçüsü) 22 / 50 genişlikte "Uydurma Yatırım Bankası" ve
# tipik neden cümlesi iki satıra sarılıp satırları düzensiz yapıyordu (Excel PDF önizlemesinde görüldü; LibreOffice göstermedi)
_HESAP_TURLERI, _HESAP_GENISLIK = "wkwoaayoaw", (16, 28, 28, 10, 7, 8, 16, 21, 10, 56)


def _tablo_basligi(ws, basliklar: list[str], stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    for sutun, metin in enumerate(basliklar, start=1):
        ws.cell(row=1, column=sutun, value=metin)
    baslik_bandi(ws, 1, len(basliklar), stil)


def _satir(ws, satir: int, degerler: list[object], turler: str, stil: RaporStili, ton: str | None = None) -> None:  # type: ignore[no-untyped-def]
    for sutun, deger in enumerate(degerler, start=1):
        ws.cell(row=satir, column=sutun, value=deger)
    satir_bicimle(ws, satir, turler, stil, ton)


def _gunler_sayfasi(ws, d: Donem, onaylar: Onaylar, dil: str, stil: RaporStili, tek_kademe: bool):  # type: ignore[no-untyped-def]
    """Her karşılaştırma günü: oran (yeşil çubuk), durum (Kapandı yeşil, Açık çivit — ekrandaki "Onay bekliyor"), onay zinciri;
    altta oran grafiği. Kâğıt planını döner (gün yoksa None)."""
    m = PANO[dil]
    _tablo_basligi(ws, [m["tarih"], m["hesap_sayisi"], m["ok"], m["incelenecek"], m["oran"], m["durum"], m["hazirlayan"], m["kontrol"],
                        m["onaylayan"]], stil)
    gunler: list[dict[str, object]] = d["gunler"]  # type: ignore[assignment]
    adlar = []
    for satir, g in enumerate(gunler, start=2):
        o = onaylar.get(str(g["tarih"]), {})
        adlar.append((o.get("hazirlayan", ""), o.get("kontrol", ""), o.get("onaylayan", "")))
        _satir(ws, satir, [gun(g["tarih"]), g["toplam"], g["ok"], g["incelenecek"], yuzde(g["okOrani"]), m["kapandi"] if g["kapali"] else m["acik"],
                           *adlar[-1]], _GUN_TURLERI, stil)
        rozet(ws.cell(row=satir, column=6), "kapandi" if g["kapali"] else "onay_bekliyor", zeminli=False)  # değer aynen, yalnız renk
    veri_cubugu(ws, 5, 2, len(gunler) + 1, CUBUK_YESIL)
    ws.freeze_panes = "A2"
    genislikler(ws, *_GUN_GENISLIK)
    if tek_kademe:
        for harf in ("H", "I"):
            ws.column_dimensions[harf].hidden = True
    if not gunler:
        return None
    gunler_grafigi(ws, len(gunler), str(m["grafik"]), stil, len(_GUN_GENISLIK))
    plan = kagit_plani(gun_yukseklikleri(adlar))
    gunler_kagidi(ws, plan, len(gunler), len(_GUN_GENISLIK))
    return plan


def _bankalar_sayfasi(ws, d: Donem, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Bankalar OK oranı en düşük önde (ekranla aynı sıra). Satır boyanmaz: T-69'da dönemde bir kez OK dışı günü olan her banka
    sarıydı, tablo bütünüyle sarı görünüyordu; oran çubukla, en sık sorun rozetle görünür."""
    m = PANO[dil]
    _tablo_basligi(ws, [m["banka"], m["hesap_sayisi"], m["hesap_gun"], m["ok"], m["incelenecek"], m["oran"], m["en_sik_sorun"]], stil)
    bankalar: list[dict[str, object]] = d["bankalar"]  # type: ignore[assignment]
    for satir, b in enumerate(bankalar, start=2):
        sorun = str(b["enSikSorun"]) if b["enSikSorun"] else ""
        _satir(ws, satir, [b["ad"], b["hesap"], b["hesapGun"], b["ok"], b["incelenecek"], yuzde(b["okOrani"]), SONUC[dil].get(sorun, "") if sorun else ""],
               _BANKA_TURLERI, stil)
        if sorun:
            rozet(ws.cell(row=satir, column=7), sorun)
    veri_cubugu(ws, 6, 2, len(bankalar) + 1, CUBUK_YESIL)
    ws.freeze_panes = "A2"
    genislikler(ws, *_BANKA_GENISLIK)


def _hesaplar_sayfasi(ws, d: Donem, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Hesaplar en kötü önde. Son sonucu OK dışı olan satır o sonucun açık tonunda (FARK ile EKSTRE YOK ayrı renkte; T-69'da hepsi
    aynı sarıydı), sonuç hücresi rozet; OK satırı dolgusuz."""
    m = PANO[dil]
    _tablo_basligi(ws, [m["hesap"], m["iban"], m["banka"], m["para_birimi"], m["gun"], m["ok_gun"], m["oran"], m["son_sonuc"], m["acik_yas"],
                        m["neden"]], stil)
    hesaplar: list[dict[str, object]] = d["hesaplar"]  # type: ignore[assignment]
    for satir, h in enumerate(hesaplar, start=2):
        # T-147: payroll hesabı PAYROLL; rozeti gri (DURUM_RENKLERI'nde yok → bilinmeyenin grisi, ekrandaki gri rozet gibi).
        # T-171: son günde T-Base ≠ SAP ise (sonTbaseSapFarki) etiket yine PAYROLL, rengi ve satır tonu FARK'ın kırmızısı — ekrandaki gibi.
        # Neden sütunu kayıttaki cümledir (ekran payroll'da kendi yazısını gösterir): T-171'den sonra çalıştırılan günde cümlede
        # "T-Base ile SAP farklı: …" vardır; daha önce çalıştırılmış günde yoktur (gün "Yeniden çalıştır"la alır) — bilerek.
        kod = "payroll" if h.get("sonPayroll") else (str(h["sonSonuc"]) if h["sonSonuc"] else "")
        etiket = PAYROLL[dil] if kod == "payroll" else SONUC[dil].get(kod, "")
        # T-175: T-Base ya da SAP'ı boş payroll da (sonBosBakiye) kırmızı
        renk = "fark" if kod == "payroll" and (h.get("sonTbaseSapFarki") or h.get("sonBosBakiye")) else kod
        _satir(ws, satir, [h["hesap"], h["iban"], h["banka"], h["paraBirimi"], h["gun"], h["ok"], yuzde(h["okOrani"]),
                           etiket, h["acikYas"] or None, h["sonSebep"]], _HESAP_TURLERI, stil,
               satir_tonu(renk) if renk else None)
        if renk:
            rozet(ws.cell(row=satir, column=8), renk)
    veri_cubugu(ws, 7, 2, len(hesaplar) + 1, CUBUK_YESIL)
    ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions
    genislikler(ws, *_HESAP_GENISLIK)


def _dagilim_sayfasi(ws, d: Donem, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Fark dağılımı (tutar kovaları, ekrandaki kırmızı çubuk) ve açık kalem yaşı (amber çubuk); kova adı A'da, sayısı B'de."""
    m = PANO[dil]
    satir = 1
    for baslik, sutunlar, kovalar, adlar, anahtar, renk in (
            (m["fark_dagilimi"], [m["aralik"], m["sayi"]], d["farkDagilimi"], m["fark_kova"], "aralik", CUBUK_KIRMIZI),
            (m["yas_dagilimi"], [m["yas"], m["sayi"]], d["yasDagilimi"], m["yas_kova"], "yas", CUBUK_AMBER)):
        if satir > 1:
            satir = bosluk(ws, satir, 18)
        bolum_basligi(ws, satir, str(baslik), 2, stil)
        satir = bosluk(ws, satir + 1, 4)
        for sutun, metin in enumerate(sutunlar, start=1):
            ws.cell(row=satir, column=sutun, value=metin)
        baslik_bandi(ws, satir, 2, stil, yukseklik=22)
        ilk = satir + 1
        for k in kovalar:  # type: ignore[attr-defined]
            satir += 1
            _satir(ws, satir, [adlar.get(str(k[anahtar]), str(k[anahtar])), k["sayi"]], "ma", stil)  # type: ignore[attr-defined]
        veri_cubugu(ws, 2, ilk, satir, renk, oran=False)
        satir += 1
    genislikler(ws, 24, 36)


def pano_excel_olustur(d: Donem, sirketler: list[Sirket], onaylar: Onaylar, dil: str = "tr", logo: bytes | None = None,
                       zaman: datetime | None = None, marka: Marka | None = None, tek_kademe: bool = False) -> bytes:
    """Dönem raporunun Excel dosyası (bayt). `d`: pano_donem.donem_analizi çıktısı; `onaylar`: veri.donem_onaylari; `marka`: renkler
    (MARKA_KLASORU/marka.json; verilmezse ekranın varsayılan renkleri); `zaman`: hazırlanma anı (verilmezse şimdi, UTC); `tek_kademe`:
    dönemin bütün çalıştırmaları tek kademe onaylı (veri.donem_tek_kademe_mi) — Günler'de boş kalacak iki onay sütunu gizlenir."""
    dil = dil_sec(dil)
    zaman = zaman or datetime.now(timezone.utc)
    zaman = (zaman if zaman.tzinfo else zaman.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)  # iç zaman UTC
    m, stil = PANO[dil], RaporStili(marka)
    kitap = Workbook()
    ozet = kitap.active
    ozet.title = m["ozet"]
    yerel = yerel_saat(zaman)
    ozet_sayfasi(ozet, d, sirketler, dil, logo, yerel.date(), stil)  # type: ignore[union-attr]
    gunler, bankalar = kitap.create_sheet(str(m["gunler"])), kitap.create_sheet(str(m["bankalar"]))
    hesaplar, dagilimlar = kitap.create_sheet(str(m["hesaplar"])), kitap.create_sheet(str(m["dagilimlar"]))
    plan = _gunler_sayfasi(gunler, d, onaylar, dil, stil, tek_kademe)
    _bankalar_sayfasi(bankalar, d, dil, stil)
    _hesaplar_sayfasi(hesaplar, d, dil, stil)
    _dagilim_sayfasi(dagilimlar, d, dil, stil)
    renk, metin = stil.marka, METIN[dil]
    ust_bilgi = f"{m['baslik']} · {sirket_metni(sirketler)} · {donem_metni(d)}"
    gun_ayari = dict(sigdir=None, olcek=plan.olcek, tekrar="1:1" if plan.tekrar else None) if plan else dict(sigdir=(1, 0))
    for ws, sekme, yatay, ayar in ((ozet, renk.ana, False, dict(sigdir=(1, 0))), (gunler, renk.vurgu, True, gun_ayari),
                                   (bankalar, renk.vurgu, False, dict(sigdir=(1, 0), tekrar="1:1")),
                                   (hesaplar, renk.ana_koyu, True, dict(sigdir=(1, 0), tekrar="1:1")),
                                   (dagilimlar, GRI, False, dict(sigdir=(1, 0)))):
        sayfa_duzeni(ws, sekme=sekme, yatay=yatay, ust_bilgi=ust_bilgi, sayfa_no=metin["sayfa_no"], alt_bilgi=metin["alt_bilgi"],
                     **ayar)  # type: ignore[arg-type]
    _metin_hucrelerini_sabitle(kitap)
    belge_ozellikleri(kitap, f"{m['baslik']} · {donem_metni(d)}", sirket_metni(sirketler), zaman)
    akis = io.BytesIO()
    kitap.save(akis)
    return sabit_zip(duz_cubuklar(akis.getvalue()), zaman)
