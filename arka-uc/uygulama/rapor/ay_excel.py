"""
Ay raporu (Excel, T-90) — Özet · Ay sonu · Günler · Açık hesaplar; Aylık mutabakat sayfasının (/aylik) indirilen belgesi.

- Bilgi ay_veri.py'den: ekrandaki ayın AYNI gövdesi (takvim, ay sonu kartı, açık hesaplar, özet) ve ay sonu gününün sonuç satırları
  (günün sonuç ucuyla aynı sorgu). Burada sayım yapılmaz. Tutarlar SAYI hücresi ("#,##0.00", 15 haneye kadar; stil.tutar_degeri),
  adetler sayı, tarihler gerçek tarih, saatler Türkiye saati. Kullanıcıdan gelen yazı (hesap adı, neden, tatil adı) metin kalır; "=" ile
  başlasa da formül olmaz (excel._metin_hucrelerini_sabitle).
- Sonuç hücresi ekrandaki rozetle aynı: payroll hesabı (ekstresi gelmeyen işaretli hesap, T-143) PAYROLL — kayıtları tutmuyorsa (T-Base
  ≠ SAP ya da biri boş; T-174 / T-175) FARK'ın kırmızısıyla, tutuyorsa gri (pano_excel ile aynı); öteki sonuçlar sonuç adıyla.
- Ay sonu: ay sonu gününün bütün hesapları — SAP / T-Base / banka kapanışı, sonuç (ekrandaki rozet rengi), hesabın ay sonu durumu ve
  neden; hesap listesi sırasıyla (günün sonuç tablosu gibi). Ay sonu durumu kuralı ikinci kez yazmaz: OK = ay_sonu.denk_mi, açık = kartın
  açık listesinde, kalanı ay sonu istisnası (kartın istisna sayısıyla aynı tanım). Karşılaştırma yoksa başlığın altında bunu söyleyen tek
  satır: kapanışlar bilinmiyor.
- Günler: ayın mutabakat günleri (takvimin açılabilir günleri; hafta sonuna ya da tatile düşen ay sonu dahil — T-105), tarih sırasıyla:
  durum (ekrandaki rozetin adı ve rengi), hesap / OK / incelenecek (motorun ham sayıları; karşılaştırması olmayan günde boş), kapatan ve
  kapanış zamanı (kayıttan, ay_veri.py), not (ay sonu, hafta sonu, tatil).
- Açık hesaplar: ekrandaki listenin aynısı ve sırası (en uzun süredir açık önde). Ay sonu karşılaştırılmadıysa "açık hesap yok" DEĞİL,
  "bilinmiyor" yazılır: karşılaştırılmamış ay sonu denk görünmesin.
- Görünüm günün ve pano raporlarıyla aynı katmandan (stil.py, sayfa.py; T-57): marka renkleri (MARKA_KLASORU/marka.json), ızgarasız
  bantlı tablolar, OK dışı satır sonucun açık tonunda, yazdırma ayarı (geniş Ay sonu iki kâğıt enine, hesap sütunu her kâğıtta).
- Makinece okunan düzen (test_ay_raporu): veri sayfalarında 1. satır başlık, veri 2. satırdan, altında satır yok; boş tabloda 2. satırda
  durumu söyleyen tek yazı.
- Bayt bayt aynı: iç zaman veriden (ay_veri.veri_zamani), zip damgaları ve belge özellikleri o ana sabit (excel.sabit_zip).
"""

from __future__ import annotations

import io

from openpyxl import Workbook

from ..mutabakat.ay_sonu import denk_mi
from ..mutabakat.sorgular import payroll_hesabi_mi
from .ay_etiketleri import AY_RAPORU, GUN_DURUMU, ROL
from .ay_ozet import alt_baslik, ay_adi, ozet_sayfasi
from .ay_veri import AyRaporVerisi
from .etiketler import METIN, PAYROLL, SONUC, dil_sec
from .excel import _metin_hucrelerini_sabitle, sabit_zip
from .pano_hucre import gun
from .sayfa import belge_ozellikleri, sayfa_duzeni, tutar_renkleri
from .stil import (GRI, SOL, Marka, RaporStili, baslik_bandi, genislikler, parantezden_kir, rozet, satir_bicimle, satir_tonu, tutar_degeri,
                   yerel_saat)

__all__ = ["ay_excel_olustur"]

# Sütun türleri (stil.satir_bicimle): w sarmalı · k IBAN (Consolas) · o ortalı · t tutar · m metin · d tarih · a adet · s saat.
# Genişlikler Calibri/Consolas ölçüsüyle (günün Sonuçlar'ı gibi): IBAN 27 (26 karakter Consolas 9), kapanış 16 (-9.999.999.999,99
# sığar), sonuç 21 ("DUPLICATE DOCUMENT" rozeti), banka 18 (uzun ad iki satıra sarar). Ay sonu yatay A4'ün ilk kâğıdına Sonuç'a kadar
# sığar (kapanışlar ile sonuç aynı kâğıtta; ay sonu durumu ve neden ikinci kâğıtta, hesap sütunu tekrar eder — Excel'in PDF'inde
# görüldü: kapanışlar 17 iken Sonuç ikinci kâğıda düşüyordu); Açık hesaplar tek kâğıt enine ~%80 ölçekle.
_AY_SONU_ALANLARI = ("hesap", "iban", "banka", "para_birimi", "sap", "tbase", "banka_kapanis", "sonuc", "ay_sonu_sutunu", "neden")
_AY_SONU_TURLERI, _AY_SONU_GENISLIK = "wkwotttoow", (20, 27, 18, 8, 16, 16, 16, 21, 21, 56)
_GUN_ALANLARI = ("tarih", "durum", "hesap_sayisi", "ok", "incelenecek", "kapatan", "kapanis", "not_sutunu")
_GUN_TURLERI, _GUN_GENISLIK = "dmaaamsm", (12, 32, 13, 8, 12, 26, 17, 34)
_ACIK_ALANLARI = ("hesap", "iban", "banka", "para_birimi", "sonuc", "neden", "sure", "son_ok")
_ACIK_TURLERI, _ACIK_GENISLIK = "wkwoowad", (20, 27, 18, 9, 21, 50, 18, 17)


def _basliklar(ws, m: dict[str, str], alanlar: tuple[str, ...], stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """1. satır: sütun başlıkları; uzun başlık parantezin önünden kırılır ("Açık süresi" / "(karşılaştırma günü)" — stil.parantezden_kir)."""
    for sutun, alan in enumerate(alanlar, start=1):
        ws.cell(row=1, column=sutun, value=parantezden_kir(m[alan]))
    baslik_bandi(ws, 1, len(alanlar), stil)


def _satir(ws, satir: int, degerler: list[object], turler: str, stil: RaporStili, ton: str | None = None) -> None:  # type: ignore[no-untyped-def]
    for sutun, deger in enumerate(degerler, start=1):
        ws.cell(row=satir, column=sutun, value=deger)
    satir_bicimle(ws, satir, turler, stil, ton)


def _tek_yazi(ws, metin: str, kod: str) -> None:  # type: ignore[no-untyped-def]
    """Boş tablonun 2. satırı: durumu söyleyen tek yazı, durumun renginde (karşılaştırılmadı amber, açık hesap yok yeşil)."""
    rozet(ws.cell(row=2, column=1, value=metin), kod, zeminli=False, hiza=SOL)


def hesabin_ay_sonu_durumu(satir: dict[str, object], acik_ibanlar: set[str]) -> str:
    """Saf: 'ok' (ay_sonu.denk_mi) · 'acik' (kartın açık listesinde) · 'istisna' (ikisi de değil: listede işaretli ya da sıfır bakiyeli)."""
    if denk_mi(str(satir["sonuc"])):
        return "ok"
    return "acik" if str(satir["hesap"]["iban"]) in acik_ibanlar else "istisna"  # type: ignore[index]


def sonuc_hucresi(satir: dict[str, object], dil: str) -> tuple[str, str]:
    """Saf: sonuç hücresinin (rozet rengi kodu, yazısı). Payroll hesabı (sorgular.payroll_hesabi_mi) PAYROLL: kayıtları tutmuyorsa —
    satırda tbaseSapFarki ya da bosBakiye (T-174 / T-175) — FARK'ın kırmızısı, tutuyorsa gri ('payroll' renk tablosunda yok: bilinmeyenin
    grisi, ekrandaki gri rozet gibi); öteki sonuçlar sonuç adıyla, kendi renginde."""
    if payroll_hesabi_mi(satir.get("sonuc"), satir.get("istisna")):
        return ("fark" if satir.get("tbaseSapFarki") or satir.get("bosBakiye") else "payroll"), PAYROLL[dil]
    kod = str(satir["sonuc"])
    return kod, SONUC[dil].get(kod, kod)


def _ay_sonu_sayfasi(ws, veri: AyRaporVerisi, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    m = AY_RAPORU[dil]
    _basliklar(ws, m, _AY_SONU_ALANLARI, stil)
    ws.freeze_panes = "B2"
    genislikler(ws, *_AY_SONU_GENISLIK)
    if veri.ay_sonu_satirlari is None:
        _tek_yazi(ws, m["karsilastirilmadi_satiri"], "karsilastirilmadi")
        return
    acik_ibanlar = {str(a["iban"]) for a in veri.kart["acik"]}  # type: ignore[attr-defined]
    for satir, s in enumerate(veri.ay_sonu_satirlari, start=2):
        h, kod = s["hesap"], hesabin_ay_sonu_durumu(s, acik_ibanlar)
        renk, etiket = sonuc_hucresi(s, dil)
        _satir(ws, satir, [h["ad"], h["iban"], h["banka"], h["paraBirimi"], tutar_degeri(s["sap"]),  # type: ignore[index]
                           tutar_degeri(s["tbase"]), tutar_degeri(s["banka"]), etiket,
                           m[f"hesap_{kod}"], s["sebep"]], _AY_SONU_TURLERI, stil, satir_tonu(renk))
        rozet(ws.cell(row=satir, column=8), renk)
        rozet(ws.cell(row=satir, column=9), kod)
    if veri.ay_sonu_satirlari:
        tutar_renkleri(ws, f"E2:G{len(veri.ay_sonu_satirlari) + 1}")
        ws.auto_filter.ref = ws.dimensions


def gun_durumu_metni(g: dict[str, object], dil: str) -> str:
    """Takvimdeki rozetin adı: 'Onay bekliyor · Kontrol eden' (sıradaki kademe ekrandaki rol adıyla)."""
    kademe = ROL[dil].get(str(g["siradaki"]), "")
    return GUN_DURUMU[dil].get(str(g["durum"]), str(g["durum"])).format(kademe=kademe)


def takvim_notu(g: dict[str, object], dil: str) -> str | None:
    """Ay sonu, hafta sonu ve tatil (adıyla) — ekrandaki hücrenin takvim etiketleri; olağan iş gününde None."""
    m, parcalar = AY_RAPORU[dil], []
    if g["aySonu"]:
        parcalar.append(m["takvim_ay_sonu"])
    if g["haftaSonu"]:
        parcalar.append(m["hafta_sonu"])
    if g["tatil"] is not None:
        parcalar.append(m["tatil_adli"].format(ad=g["tatil"]) if g["tatil"] else m["tatil"])
    return " · ".join(parcalar) or None


def _gunler_sayfasi(ws, veri: AyRaporVerisi, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    m = AY_RAPORU[dil]
    _basliklar(ws, m, _GUN_ALANLARI, stil)
    gunler = [g for g in veri.govde["gunler"] if g["isGunu"]]  # type: ignore[attr-defined]
    for satir, g in enumerate(gunler, start=2):
        kapanis = veri.kapanislar.get(str(g["tarih"]))
        sayilar = [g["hesap"], g["ok"], g["incelenecek"]] if g["calisma"] else [None, None, None]
        _satir(ws, satir, [gun(g["tarih"]), gun_durumu_metni(g, dil), *sayilar, kapanis.kapatan if kapanis else None,
                           yerel_saat(kapanis.zaman) if kapanis else None, takvim_notu(g, dil)], _GUN_TURLERI, stil)
        rozet(ws.cell(row=satir, column=2), str(g["durum"]), zeminli=False, hiza=SOL)  # değer aynen, yalnız renk (pano Günler gibi)
    ws.freeze_panes = "A2"
    genislikler(ws, *_GUN_GENISLIK)


def _acik_sayfasi(ws, veri: AyRaporVerisi, dil: str, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    m, kart = AY_RAPORU[dil], veri.kart
    _basliklar(ws, m, _ACIK_ALANLARI, stil)
    ws.freeze_panes = "B2"
    genislikler(ws, *_ACIK_GENISLIK)
    aciklar: list[dict[str, object]] = kart["acik"]  # type: ignore[assignment]
    if kart["durum"] == "karsilastirilmadi":
        _tek_yazi(ws, m["acik_bilinmiyor"], "karsilastirilmadi")
        return
    if not aciklar:
        _tek_yazi(ws, m["acik_yok"], "tamam")
        return
    for satir, a in enumerate(aciklar, start=2):
        son_ok = gun(a["sonOkTarihi"]) if a["sonOkTarihi"] else m["son_ok_yok"]
        renk, etiket = sonuc_hucresi(a, dil)  # T-174: açık listesindeki payroll kırmızı PAYROLL (ekrandaki gibi)
        _satir(ws, satir, [a["ad"], a["iban"], a["banka"], a["paraBirimi"], etiket, a["neden"],
                           a["kacGundurAcik"], son_ok], _ACIK_TURLERI, stil, satir_tonu(renk))
        rozet(ws.cell(row=satir, column=5), renk)
    ws.auto_filter.ref = ws.dimensions


def ay_excel_olustur(veri: AyRaporVerisi, dil: str = "tr", logo: bytes | None = None, marka: Marka | None = None) -> bytes:
    """Ay raporunun Excel dosyası (bayt). `logo`: kurum logosu (PNG, Özet'in sağ üstü); `marka`: renkler (verilmezse ekranın
    varsayılanları). İç zaman veri.zaman (veriden; şimdiki saat değil)."""
    dil = dil_sec(dil)
    m, metin, stil = AY_RAPORU[dil], METIN[dil], RaporStili(marka)
    kitap = Workbook()
    ozet = kitap.active
    ozet.title = m["ozet"]
    ozet_sayfasi(ozet, veri, dil, stil, logo)
    ay_sonu, gunler, acik = kitap.create_sheet(m["ay_sonu_sayfasi"]), kitap.create_sheet(m["gunler"]), kitap.create_sheet(m["acik_hesaplar"])
    _ay_sonu_sayfasi(ay_sonu, veri, dil, stil)
    _gunler_sayfasi(gunler, veri, dil, stil)
    _acik_sayfasi(acik, veri, dil, stil)
    ust_bilgi, renk = f"{m['baslik']} · {alt_baslik(veri, dil)}", stil.marka
    for ws, sekme, yatay, tekrar, sutun, sigdir in ((ozet, renk.ana, False, None, None, (1, 0)),
                                                    (ay_sonu, renk.vurgu, True, "1:1", "A:A", (2, 0)),
                                                    (gunler, renk.ana_koyu, True, "1:1", None, (1, 0)),
                                                    (acik, GRI, True, "1:1", None, (1, 0))):
        sayfa_duzeni(ws, sekme=sekme, yatay=yatay, ust_bilgi=ust_bilgi, sayfa_no=metin["sayfa_no"], alt_bilgi=metin["alt_bilgi"], tekrar=tekrar,
                     tekrar_sutun=sutun, sigdir=sigdir)
    _metin_hucrelerini_sabitle(kitap)
    belge_ozellikleri(kitap, f"{m['baslik']} · {ay_adi(veri.yil, veri.ay, dil)}", alt_baslik(veri, dil), veri.zaman)
    akis = io.BytesIO()
    kitap.save(akis)
    return sabit_zip(akis.getvalue(), veri.zaman)
