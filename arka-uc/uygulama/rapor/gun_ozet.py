"""
Günün raporunun Özet sayfası (T-57) — dosya açılınca ilk görünen sayfa.

Düzen: başlık bloğu (başlık; gri alt başlık "Şirket · Tarih"; sağ üstte kurum logosu; altında ana renk çizgi) → Gün bilgileri
(durum rozeti, çalıştırma no ve çalıştıran, çalıştırma zamanı, ayarlar) → Sonuç sayıları (pano raporuyla ortak parça, ozet_ortak.py)
→ Onaylar (Kademe · Kişi · Zaman · Açıklama) → Hazine ve muhasebe teyidi (Teyit · Kaydeden · Zaman · Nereden) → Uyarılar (Tür ·
Ayrıntı) → not. T-120: eski "OK'ler" bölümü (Ekip · Kaydeden · Zaman · Bildiren) teyit oldu; tek tıkla verilen teyit tek satırdır
("Hazine ve muhasebe"), eski uçtan ekip ekip gelen farklı kayıtlar ekip başına satır (_teyit_satirlari). Teyit yokken ve sıra ilk
onaydayken Durum "teyit bekleniyor" der (ekrandaki gün rozetiyle aynı kural; teyitsiz gün kapanmaz — onaylar.py).
🔴 T-57 denetimi (29.09): bölümler farklı genişlikteydi (sağ kenar düzensiz), OK'lerde kişi C'de ve saat D'deydi (Onaylar'da B ve C),
uyarı ayrıntısı dar B'de iki satıra sarılırken sağ yarı boş duruyordu. Şimdi bütün bölüm çizgileri A–D, teyit Onaylar'la aynı sırada
(kişi B, saat C), uyarı ayrıntısı B–D birleşik. Kâğıt: dikey A4'e ~%86 ölçekle sığar (önce %72'ydi, gövde 7,2 pt).

Makinece okunan düzen korunur (test_rapor, kabul/belge_denetimi.py): etiket A sütununda, değeri aynı satırın B sütununda; her
etiket bir kez geçer ("Toplam", sonuç adları, "Durum", kademe adları). Boş bölüm (onay / teyit / uyarı yok) yalnız başlık + gri "—".
Saatler Türkiye saati ve gerçek tarih-saat hücresi (stil.yerel_saat); kişiler işlem anında kayda yazılan ad soyadla, yoksa kullanıcı adıyla
(T-89, veri.kisi: kanıt sonradan değişmesin);
tarih bazı ve uyarı türü raporun dilinde; uyarının ayrıntısı da (T-96, aciklama_uyari.uyari_ayrintisi: kalıplı uyarı değerlerinden).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from datetime import datetime

from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter

from ..aciklama_uyari import uyari_ayrintisi
from ..mutabakat.gun_durumu import EKIPLER
from ..mutabakat.teyit import teyit_var_mi
from .etiketler import EKIP, KADEME, METIN, TARIH_BAZI, TEYIT_KAYNAGI, UYARI
from .ozet_ortak import bosluk, sonuc_sayilari
from .sayfa import logo_ekle, piksel
from .stil import (SAAT_BICIMI, SOL, TARIH_BICIMI, TUTAR_BICIMI, RaporStili, baslik_bandi, bolum_basligi, genislikler, rozet,
                   satir_bicimle, satir_sayisi, tutar_degeri, yerel_saat)
from .veri import RaporVerisi, kisi

GENISLIK = (28, 34, 18, 40)  # A etiket / kademe / teyit / tür · B değer / kişi · C zaman · D açıklama / nereden (B–D uyarı ayrıntısı)
_SUTUN = len(GENISLIK)
# Birleşik hücrede Excel satır yüksekliğini kendisi ayarlamaz; yükseklik yazının uzunluğundan tahmin edilir (stil.satir_sayisi);
# satır başına 14,5 pt (Excel 10 punto satırı 13,8–15 pt çiziyor), girinti payı 12 px.
_SATIR_PT, _GIRINTI_PX = 14.5, 12


def sirket_metni(veri: RaporVerisi) -> str:
    return f"{veri.sirket_adi} ({veri.sirket_kodu})" if veri.sirket_adi else veri.sirket_kodu


def alt_baslik(veri: RaporVerisi) -> str:
    """"Şirket adı (KOD) · GG.AA.YYYY" — başlığın altındaki gri satır; yazdırma üst bilgisi ve dosya özelliği de bunu kullanır."""
    return " · ".join(p for p in (sirket_metni(veri), f"{veri.tarih:%d.%m.%Y}") if p)


def _bilgi(ws, satir: int, etiket: str, deger: object, stil: RaporStili, bicim: str | None, durum: str | None) -> int:  # type: ignore[no-untyped-def]
    a, b = ws.cell(row=satir, column=1, value=etiket), ws.cell(row=satir, column=2, value=deger)
    a.font, b.font, a.alignment, b.alignment = stil.etiket, stil.govde, SOL, SOL
    for sutun in range(1, _SUTUN + 1):  # satır çizgisi bölüm genişliğinde (A–D)
        ws.cell(row=satir, column=sutun).border = stil.satir_cizgisi
    if bicim:
        b.number_format = bicim
    if durum:
        rozet(b, durum, zeminli=True, hiza=SOL)
    return satir + 1


def _tablo(ws, satir: int, baslik: str, sutunlar: list[str], satirlar: list[list[object]], turler: str,  # type: ignore[no-untyped-def]
           stil: RaporStili, bos: str, birlesik: bool = False) -> int:
    """Bölüm: başlık (altında vurgu çizgisi, A–D) → başlık bandı → satırlar. Satır yoksa yalnız gri "—". `birlesik`: iki sütunlu
    tablonun ikinci sütunu B–D birleşik (uyarı ayrıntısı), satır yüksekliği yazının uzunluğundan."""
    satir = bosluk(ws, satir, 12)
    bolum_basligi(ws, satir, baslik, _SUTUN, stil)
    satir += 1
    if not satirlar:
        h = ws.cell(row=satir, column=1, value=bos)
        h.font, h.alignment = stil.etiket, SOL
        return satir + 1
    satir = bosluk(ws, satir, 4)
    for sutun, metin in enumerate(sutunlar, start=1):
        ws.cell(row=satir, column=sutun, value=metin)
    baslik_bandi(ws, satir, _SUTUN if birlesik else len(sutunlar), stil, yukseklik=22)
    genis = (piksel(ws, 1) - _GIRINTI_PX, sum(piksel(ws, s) for s in range(2, _SUTUN + 1)) - _GIRINTI_PX)
    if birlesik:
        ws.merge_cells(f"B{satir}:{get_column_letter(_SUTUN)}{satir}")
    for degerler in satirlar:
        satir += 1
        for sutun, deger in enumerate(degerler, start=1):
            ws.cell(row=satir, column=sutun, value=deger)
        satir_bicimle(ws, satir, turler, stil)
        if birlesik:
            ws.merge_cells(f"B{satir}:{get_column_letter(_SUTUN)}{satir}")  # B'nin alt çizgisi C–D'ye de geçer
            yazi_satiri = max(satir_sayisi(degerler[0], genis[0]), satir_sayisi(degerler[1], genis[1]))
            if yazi_satiri > 1:
                ws.row_dimensions[satir].height = _SATIR_PT * yazi_satiri
    return satir + 1


def _teyit_satirlari(oklar: Mapping[str, Mapping[str, object]], dil: str) -> list[list[object]]:
    """Teyit bölümünün satırları (T-120): Teyit · Kaydeden · Zaman · Nereden. Tek tıkla verilen teyit iki ekibe AYNI kaydı yazar
    (mutabakat/teyit.py) → tek satır "Hazine ve muhasebe"; eski uçtan ekip ekip gelen kayıtlar farklıysa ekip başına satır.
    Nereden: kaynak kodu (teams | eposta) raporun dilinde; eski uçtaki serbest yazı olduğu gibi (kişinin girdiği veri, çevrilmez)."""
    def satir(ad: str, ok: Mapping[str, object]) -> list[object]:
        bildiren = str(ok["bildiren"])
        return [ad, kisi(ok.get("kaydedenAdSoyad"), ok["kaydeden"]), yerel_saat(ok["kaydedildi"]), TEYIT_KAYNAGI[dil].get(bildiren, bildiren)]

    kayitlar = [(ekip, oklar[ekip]) for ekip in EKIPLER if ekip in oklar]
    ayni = {(str(ok["bildiren"]), str(ok["kaydeden"]), str(ok["kaydedildi"])) for _, ok in kayitlar}
    if len(kayitlar) == len(EKIPLER) and len(ayni) == 1:
        return [satir(METIN[dil]["iki_ekip"], kayitlar[0][1])]
    return [satir(EKIP[dil][ekip], ok) for ekip, ok in kayitlar]


def _durum(veri: RaporVerisi, dil: str) -> tuple[str, str]:
    """Gün bilgilerindeki Durum ve rozet kodu: kapandı · teyit bekleniyor (teyit yok ve sıra zincirin ilk onayında — ekrandaki gün
    rozetiyle aynı kural, gun/durum.ts) · onay bekliyor (sıradaki kademeyle)."""
    m, onay = METIN[dil], veri.onay
    if veri.kapali:
        return m["kapandi"], "kapandi"
    kademeler = onay.get("kademeler") or [onay["siradaki"]]  # type: ignore[union-attr]
    if not teyit_var_mi(veri.oklar) and onay["siradaki"] == kademeler[0]:  # type: ignore[index]
        return m["teyit_bekleniyor"], "teyit_bekleniyor"
    return m["bekliyor"].format(kademe=KADEME[dil].get(str(onay["siradaki"]), "")), "onay_bekliyor"


def ozet_sayfasi(ws, veri: RaporVerisi, dil: str, stil: RaporStili, logo: bytes | None) -> None:  # type: ignore[no-untyped-def]
    m, calisma = METIN[dil], veri.calisma
    ayar: dict[str, object] = calisma["ayarlar"]  # type: ignore[assignment]
    genislikler(ws, *GENISLIK)
    ws["A1"], ws["A2"] = m["baslik"], alt_baslik(veri)
    ws["A1"].font, ws["A1"].alignment = stil.baslik, Alignment(vertical="center")
    ws["A2"].font, ws["A2"].alignment = stil.alt_baslik, Alignment(vertical="top")
    ws.row_dimensions[1].height, ws.row_dimensions[2].height = 34, 22
    for sutun in range(1, _SUTUN + 1):
        ws.cell(row=2, column=sutun).border = stil.antet_cizgisi
    logo_ekle(ws, logo, sag_sutun=_SUTUN)
    satir = bosluk(ws, 3, 12)

    bolum_basligi(ws, satir, m["bilgiler"], _SUTUN, stil)
    durum = _durum(veri, dil)
    tolerans, tarih_bazi = ayar.get("tolerans"), str(ayar.get("tarih_bazi", ""))
    kalemler: list[tuple[str, object, str | None, str | None]] = [
        (m["tarih"], datetime(veri.tarih.year, veri.tarih.month, veri.tarih.day), TARIH_BICIMI, None)]
    if veri.sirket_kodu:  # T-36: rapor tek şirketin günüdür
        kalemler.append((m["sirket"], sirket_metni(veri), None, None))
    kalemler += [
        (m["durum"], durum[0], None, durum[1]),
        (m["calisma"], " · ".join(p for p in (f"#{calisma['id']}", kisi(calisma.get("baslatanAdSoyad"), calisma["baslatan"])) if p), None, None),
        (m["calisma_zamani"], yerel_saat(calisma["baslatildi"]), SAAT_BICIMI, None),
        (m["rapor"], calisma["raporDosyasi"], None, None),
        (m["tolerans"], tutar_degeri(tolerans) if tolerans not in (None, "") else "", TUTAR_BICIMI, None),
        (m["tarih_bazi"], TARIH_BAZI[dil].get(tarih_bazi, tarih_bazi), None, None),
        (m["kesim"], ayar.get("kesim_saati", ""), None, None),
    ]
    satir += 1
    for etiket, deger, bicim, durum_kodu in kalemler:
        satir = _bilgi(ws, satir, etiket, deger, stil, bicim, durum_kodu)

    satir = sonuc_sayilari(ws, satir, (m["sayilar"], m["sonuc"], m["adet"], m["toplam"]), Counter(str(s["sonuc"]) for s in veri.sonuclar),
                           len(veri.sonuclar), dil, stil, genislik=_SUTUN)
    onaylar = [[KADEME[dil][str(v["kademe"])], kisi(v.get("onaylayanAdSoyad"), v["kullaniciAdi"]), yerel_saat(v["onaylandi"]), v["aciklama"]]
               for v in veri.onay["verilen"]]  # type: ignore[union-attr]
    satir = _tablo(ws, satir, m["onaylar"], [m["kademe"], m["kisi"], m["zaman"], m["aciklama"]], onaylar, "mmsw", stil, m["yok"])
    satir = _tablo(ws, satir, m["teyit_bolumu"], [m["teyit"], m["kaydeden"], m["zaman"], m["nereden"]], _teyit_satirlari(veri.oklar, dil),
                   "mmsw", stil, m["yok"])
    uyarilar = [[UYARI[dil].get(str(u["tur"]), str(u["tur"])), uyari_ayrintisi(u, dil)] for u in calisma["uyarilar"]]  # type: ignore[union-attr]
    satir = _tablo(ws, satir, m["uyarilar"], [m["tur"], m["ayrinti"]], uyarilar, "ww", stil, m["yok"], birlesik=True)
    satir = bosluk(ws, satir, 14)
    not_hucresi = ws.cell(row=satir, column=1, value=m["not"])
    not_hucresi.font = stil.not_yazisi
