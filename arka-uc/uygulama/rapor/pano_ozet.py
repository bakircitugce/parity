"""
Pano dönem raporunun Özet sayfası (T-69; görünüm T-57) — dosya açılınca ilk görünen sayfa.

Düzen: başlık bloğu (solda kurum logosu kendi alanının ortasında, ince dikey ayraç — logosuz raporda ayraç yok; C1 başlık 18
punto ana renk; altında gri Şirket / Dönem / Hazırlanma tarihi etiketleri, değerleri D'de aynı kenarda; altta ana renk çizgi) →
Dönem özeti (dokuz gösterge; "Mutabakat oranı" büyük ve kalın, ana renkte; altında ince yeşil ilerleme çubuğu — ekrandaki kart gibi)
→ Sonuç sayıları (ekrandaki durum renkleri; günün raporuyla ortak parça, ozet_ortak.py) → Para birimlerine göre (oran sütununda yeşil
veri çubuğu, açık farkı olan para biriminde fark kırmızı; para birimi yoksa yalnız başlık + gri "—") → not. Bütün bölüm çizgileri
A–H (T-57 denetimi: çizgiler farklı uzunluktaydı).
🔴 T-57 denetimi (29.09): oran her değerde büyük YEŞİL yazılıyordu; %47,1 de yeşildi — yeşil "iyi" diye okunur, düşük oranı
olduğundan iyi gösterirdi. Ekranda değer koyu (slate-900), yalnız ilerleme çubuğu yeşil; Excel'de de öyle.

Makinece okunan düzen korunur (test_pano_rapor): C1 başlık aynen; D2 şirketler "Ad (KOD), …"; D3 "GG.AA.YYYY – GG.AA.YYYY"; D4 tarih
hücresi, biçimi "DD.MM.YYYY"; gösterge etiketi A'da, değeri aynı satırın B'sinde, her etiket bir kez (ilerleme çubuğu satırının A'sı
boş); para birimi kodu yalnız para birimi tablosunun A'sında (B–D, H adet · E yüzde · F–G tutar). Sayılar donem_analizi'nden geldiği
gibi; burada hesap yok. Hazırlanma tarihi Türkiye günüdür (🔴 T-69 kaydı: UTC günü yazılıyordu; 00:00–03:00 arası indirilen rapor
bir önceki günü gösterirdi).
"""

from __future__ import annotations

from datetime import date, datetime

from openpyxl.styles import Alignment, Border, Side

from ..sirketler import Sirket
from .etiketler import PANO
from .ozet_ortak import bosluk, sonuc_sayilari
from .pano_hucre import CUBUK_YESIL, gun, kisa, veri_cubugu, yuzde
from .sayfa import logo_ekle
from .stil import (ADET_BICIMI, CIZGI_RENGI, GRI, IZ_ZEMINI, METIN_RENGI, TARIH_BICIMI, YUZDE_BICIMI, RaporStili, baslik_bandi,
                   bolum_basligi, dolgu, durum_rengi, genislikler, parantezden_kir, satir_bicimle, tutar_degeri, yazi)

# A gösterge etiketi / para birimi · B değer / hesap sayısı · C antet etiketi / hesap-gün · D antet değeri / OK · E oran (çubuk + yazı)
# · F–G tutar (-9.999.999.999,99 sığar; sığmayan sayı "####" olur) · H fark sayısı. Genişlikler Calibri ölçüsüyle (T-57).
GENISLIK = (26, 12, 17, 10, 16, 18, 18, 11)
_SUTUN = len(GENISLIK)
_ANTET = (34, 17, 17, 17)  # 1. satır başlık, 2–4 şirket / dönem / hazırlanma (pt)
_PARA_TURLERI = "maaaytta"  # stil.satir_bicimle: A kod · B–D adet · E yüzde · F–G tutar · H adet
_SOLDA = Alignment(horizontal="left", vertical="center", indent=1)
_SAGDA = Alignment(horizontal="right", vertical="center", indent=1)
_CUBUK_SATIRI_PT = 7  # ilerleme çubuğunun satırı (ekrandaki ince çubuk)


def sirket_metni(sirketler: list[Sirket]) -> str:
    """"Ad (KOD), Ad (KOD)" — D2; yazdırma üst bilgisi ve dosya özelliği de bunu kullanır."""
    return ", ".join(f"{s.ad} ({s.kod})" for s in sirketler)


def donem_metni(d: dict[str, object]) -> str:
    return f"{kisa(d['bas'])} – {kisa(d['son'])}"


def _antet(ws, d: dict[str, object], sirketler: list[Sirket], dil: str, logo: bytes | None, bugun: date,  # type: ignore[no-untyped-def]
           stil: RaporStili) -> None:
    m = PANO[dil]
    for satir, yukseklik in enumerate(_ANTET, start=1):
        ws.row_dimensions[satir].height = yukseklik
    ws["C1"] = m["baslik"]
    ws["C1"].font, ws["C1"].alignment = stil.baslik, _SOLDA
    for satir, etiket, deger in ((2, m["sirket"], sirket_metni(sirketler)), (3, m["donem"], donem_metni(d)),
                                 (4, m["hazirlandi"], datetime(bugun.year, bugun.month, bugun.day))):
        c, v = ws.cell(row=satir, column=3, value=etiket), ws.cell(row=satir, column=4, value=deger)
        c.font, v.font, c.alignment = stil.etiket, stil.govde, _SOLDA
        v.alignment = Alignment(horizontal="left", vertical="center")  # D2–D4 aynı kenarda (tarih de sola)
    ws["D4"].number_format = TARIH_BICIMI
    ayrac, alt = Side(style="thin", color=CIZGI_RENGI) if logo else None, Side(style="medium", color=stil.marka.ana)
    for satir in range(1, len(_ANTET) + 1):  # logo alanı ile başlık bloğu arasında ince dikey ayraç (logo yoksa ayraç da yok)
        ws.cell(row=satir, column=3).border = Border(left=ayrac, bottom=alt if satir == len(_ANTET) else None)
    for sutun in (1, 2, *range(4, _SUTUN + 1)):
        ws.cell(row=len(_ANTET), column=sutun).border = stil.antet_cizgisi
    logo_ekle(ws, logo, ortala=(2, sum(_ANTET)))


def _ilerleme_cubugu(ws, satir: int, oran: object, stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Oranın altında ince ilerleme çubuğu (B): gri iz üzerinde yeşil çubuk, değer görünmez (değer bir üst satırda yazılı)."""
    ws.row_dimensions[satir].height = _CUBUK_SATIRI_PT
    ws.cell(row=satir, column=1).border = stil.satir_cizgisi
    b = ws.cell(row=satir, column=2, value=oran)
    b.number_format, b.fill, b.border = YUZDE_BICIMI, dolgu(IZ_ZEMINI), stil.satir_cizgisi
    veri_cubugu(ws, 2, satir, satir, CUBUK_YESIL, en_cok=100, yazisiz=True)


def _gostergeler(ws, satir: int, d: dict[str, object], dil: str, stil: RaporStili) -> int:  # type: ignore[no-untyped-def]
    m, o = PANO[dil], d["ozet"]
    son_gun = gun(o["sonGun"])  # type: ignore[index]
    kalemler = (
        (m["gun_sayisi"], o["gunSayisi"], ADET_BICIMI), (m["kapanan_gun"], o["kapananGun"], ADET_BICIMI),  # type: ignore[index]
        (m["hesap_gun"], o["hesapGun"], ADET_BICIMI), (m["ok_hesap_gun"], o["ok"], ADET_BICIMI),  # type: ignore[index]
        (m["oran"], yuzde(o["okOrani"]), YUZDE_BICIMI),  # type: ignore[index]
        (m["son_gun"], son_gun or m["yok"], TARIH_BICIMI if son_gun else None),
        (m["son_gun_incelenecek"], o["sonGunIncelenecek"], ADET_BICIMI), (m["acik_kalem"], o["acikKalem"], ADET_BICIMI),  # type: ignore[index]
        (m["en_uzun_acik"], o["enUzunAcik"], ADET_BICIMI),  # type: ignore[index]
    )
    satir = bosluk(ws, satir, 12)
    bolum_basligi(ws, satir, m["donem_ozeti"], _SUTUN, stil)
    deger_yazisi = yazi(11, METIN_RENGI, kalin=True)
    for etiket, deger, bicim in kalemler:
        satir += 1
        a, b = ws.cell(row=satir, column=1, value=etiket), ws.cell(row=satir, column=2, value=deger)
        a.font, b.font, a.alignment, b.alignment = stil.etiket, deger_yazisi, _SOLDA, _SAGDA
        a.border = b.border = stil.satir_cizgisi
        if bicim:
            b.number_format = bicim
        if etiket == m["oran"]:  # en önemli sayı öne çıkar (ekrandaki ilk kart): büyük, kalın, ana renk; dönem boşsa gri
            b.font = yazi(16, stil.marka.ana if o["hesapGun"] else GRI, kalin=True)  # type: ignore[index]
            ws.row_dimensions[satir].height = 26
            if o["hesapGun"]:  # type: ignore[index]
                a.border = b.border = Border()
                satir += 1
                _ilerleme_cubugu(ws, satir, deger, stil)
    return satir + 1


def _para_birimleri(ws, satir: int, d: dict[str, object], dil: str, stil: RaporStili) -> int:  # type: ignore[no-untyped-def]
    m = PANO[dil]
    sutunlar = [m["para_birimi"], m["hesap_sayisi"], m["hesap_gun"], m["ok"], m["oran"], parantezden_kir(str(m["mutabik_bakiye"])),
                parantezden_kir(str(m["acik_fark"])), m["fark_sayisi"]]
    satir = bosluk(ws, satir, 12)
    bolum_basligi(ws, satir, m["para_birimleri"], _SUTUN, stil)
    if not d["paraBirimleri"]:  # boş dönem: başıboş sütun başlıkları yerine gri "—" (günün raporundaki boş bölüm gibi)
        ws.cell(row=satir + 1, column=1, value=m["yok"]).font = stil.etiket
        ws.cell(row=satir + 1, column=1).alignment = _SOLDA
        return satir + 2
    satir = bosluk(ws, satir + 1, 4)
    for sutun, metin in enumerate(sutunlar, start=1):
        ws.cell(row=satir, column=sutun, value=metin)
    baslik_bandi(ws, satir, len(sutunlar), stil)
    ilk, fark_rengi = satir + 1, durum_rengi("fark")[0]
    for pb in d["paraBirimleri"]:  # type: ignore[attr-defined]
        satir += 1
        for sutun, deger in enumerate([pb["kod"], pb["hesap"], pb["hesapGun"], pb["ok"], yuzde(pb["okOrani"]), tutar_degeri(pb["mutabikBakiye"]),
                                       tutar_degeri(pb["acikFark"]), pb["farkSayisi"]], start=1):
            ws.cell(row=satir, column=sutun, value=deger)
        satir_bicimle(ws, satir, _PARA_TURLERI, stil)
        ws.cell(row=satir, column=1).font = stil.kalin
        if pb["farkSayisi"]:  # ekrandaki gibi: açık fark kırmızı
            for sutun in (7, 8):
                ws.cell(row=satir, column=sutun).font = yazi(10, fark_rengi, kalin=True)
    veri_cubugu(ws, 5, ilk, satir, CUBUK_YESIL)
    return satir + 1


def ozet_sayfasi(ws, d: dict[str, object], sirketler: list[Sirket], dil: str, logo: bytes | None, bugun: date,  # type: ignore[no-untyped-def]
                 stil: RaporStili) -> None:
    """`bugun`: hazırlanma günü (Türkiye günü; çağıran çevirir)."""
    m = PANO[dil]
    genislikler(ws, *GENISLIK)
    _antet(ws, d, sirketler, dil, logo, bugun, stil)
    satir = _gostergeler(ws, len(_ANTET) + 1, d, dil, stil)
    satir = sonuc_sayilari(ws, satir, (m["sonuc_sayilari"], m["sonuc"], m["adet"], m["toplam"]), d["sonuclar"],  # type: ignore[arg-type]
                           d["ozet"]["hesapGun"], dil, stil, genislik=_SUTUN)  # type: ignore[index]
    satir = _para_birimleri(ws, satir, d, dil, stil)
    satir = bosluk(ws, satir, 14)
    ws.cell(row=satir, column=1, value=m["not"]).font = stil.not_yazisi
