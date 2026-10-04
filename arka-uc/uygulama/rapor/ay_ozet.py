"""
Ay raporunun Özet sayfası (T-90) — dosya açılınca ilk görünen sayfa; günün raporunun Özet'iyle (gun_ozet.py) aynı görünüm (T-57).

Düzen: başlık bloğu (başlık; gri alt başlık "Şirket (KOD) · Ay Yıl"; sağ üstte kurum logosu; altında ana renk çizgi) → Ay bilgileri
(şirket, ay) → Ayın günleri (mutabakat günü, kapandı, sürüyor, başlamadı: ekrandaki takvimin özet satırı) → Ay sonu (ay sonu günü, durum
rozeti, açıklama, hesap sayısı, OK hesap, ay sonu istisnası, açık hesap, kapatan, kapanış zamanı; işlem mutabakatı açıkken onun satırı)
→ not.
- Sayılar ekrandaki ay sonu kartının ve takvim özetinin aynısı (ay_veri.py: ay_api.ay_govdesi); burada sayım yok. "Denk" tanımı
  sunucuda tek yerde (ay_sonu.denk_mi), açık sayısı kartın açık listesinin uzunluğu.
- Ay sonu günü karşılaştırılmadıysa durum "Karşılaştırılmadı", açıklama bunu söyler, hesap sayıları "—" yazılır (0 değil): "0 açık
  hesap" kapanmaya hazır diye okunurdu. Gün kapanmış ama açık hesap varsa (kural gelmeden kapanmış ya da istisna işareti sonradan kalkmış)
  açıklama "kapanmış, ama … açık" der (ekrandaki kartla aynı ayrım).
- Kapatan ve kapanış zamanı kayıttan (ay_veri.py, T-89 kuralı); gün kapanmamışsa "—". Saat Türkiye saati, gerçek tarih-saat hücresi.
- İşlem mutabakatı (T-107) satırı yalnız kartta "islem" bölümü dolu iken (ayar ISLEM_MUTABAKATI açık ve ay sonu karşılaştırıldı):
  cümle ekrandaki kartın cümlesi (AySonuKarti.tsx + gun/aySonu.ts islemEngeliAyrintisi). Ayar kapalıyken satır HİÇ yok.
Makinece okunan düzen (test_ay_raporu): etiket A sütununda, değeri aynı satırın B'sinde; her etiket bir kez; bölüm başlığının B'si boş.
Açıklama ve işlem satırının değeri B–D birleşik, satır yüksekliği yazının uzunluğundan (gun_ozet'in uyarı ayrıntısı gibi).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime

from openpyxl.styles import Alignment

from ..sirketler import Sirket
from .ay_etiketleri import AY_ADLARI, AY_RAPORU, AY_SONU_DURUMU, ISLEM_LISTESI, ISLEM_SATIRI
from .ay_veri import AyRaporVerisi
from .ozet_ortak import bosluk
from .sayfa import logo_ekle, piksel
from .stil import ADET_BICIMI, SAAT_BICIMI, SOL, SOL_SARMALI, TARIH_BICIMI, RaporStili, bolum_basligi, genislikler, rozet, satir_sayisi, yerel_saat

GENISLIK = (30, 34, 18, 36)  # A etiket · B değer (B–D birleşik açıklama) · C · D
_SUTUN = len(GENISLIK)
_SATIR_PT, _GIRINTI_PX = 14.5, 12  # birleşik hücrenin satır başına yüksekliği ve girinti payı (gun_ozet ile aynı ölçü)


def ay_adi(yil: int, ay: int, dil: str) -> str:
    """'Eylül 2026' / 'September 2026'."""
    return f"{AY_ADLARI[dil][ay - 1]} {yil}"


def sirket_metni(sirket: Sirket) -> str:
    return f"{sirket.ad} ({sirket.kod})" if sirket.ad else sirket.kod


def alt_baslik(veri: AyRaporVerisi, dil: str) -> str:
    """'Şirket adı (KOD) · Eylül 2026' — başlığın altındaki gri satır; yazdırma üst bilgisi ve dosya özelliği de bunu kullanır."""
    return f"{sirket_metni(veri.sirket)} · {ay_adi(veri.yil, veri.ay, dil)}"


def islem_cumlesi(islem: Mapping[str, object], kapali: bool, dil: str) -> str:
    """Kartın işlem satırı (ekrandaki AySonuKarti ile aynı): denk; değilse açık vadeli kalem ve kontrol edilmemiş listeler; kapanmış günde
    "kapanmaz" denmez, "kapanmış, ama denk değil" denir."""
    s = ISLEM_SATIRI[dil]
    acik, kontrol = int(islem["acik"]), list(islem["kontrolEdilmedi"])  # type: ignore[call-overload]
    if acik == 0 and not kontrol:
        return s["denk"]
    parcalar = [s["islemAcik"].format(sayi=acik)] if acik > 0 else []
    if kontrol:
        parcalar.append(s["islemKontrolEdilmedi"].format(liste=", ".join(ISLEM_LISTESI[dil].get(str(l), str(l)) for l in kontrol)))
    return s["kapaliAcik" if kapali else "acik"].format(ayrinti=" · ".join(parcalar))


def _bilgi(ws, satir: int, etiket: str, deger: object, stil: RaporStili, bicim: str | None = None,  # type: ignore[no-untyped-def]
           durum: str | None = None, birlesik: bool = False) -> int:
    """Etiket A'da, değeri B'de; satır çizgisi bölüm genişliğinde. `durum`: değer ekrandaki renkte rozet; `birlesik`: değer B–D
    birleşik ve sarmalı (uzun cümle)."""
    a, b = ws.cell(row=satir, column=1, value=etiket), ws.cell(row=satir, column=2, value=deger)
    a.font, b.font, a.alignment, b.alignment = stil.etiket, stil.govde, SOL, SOL_SARMALI if birlesik else SOL
    for sutun in range(1, _SUTUN + 1):
        ws.cell(row=satir, column=sutun).border = stil.satir_cizgisi
    if bicim:
        b.number_format = bicim
    if durum:
        rozet(b, durum, zeminli=True, hiza=SOL)
    if birlesik:
        ws.merge_cells(start_row=satir, start_column=2, end_row=satir, end_column=_SUTUN)
        yazi_satiri = satir_sayisi(deger, sum(piksel(ws, s) for s in range(2, _SUTUN + 1)) - _GIRINTI_PX)
        if yazi_satiri > 1:
            ws.row_dimensions[satir].height = _SATIR_PT * yazi_satiri
    return satir + 1


def _bolum(ws, satir: int, baslik: str, stil: RaporStili) -> int:  # type: ignore[no-untyped-def]
    satir = bosluk(ws, satir, 12)
    bolum_basligi(ws, satir, baslik, _SUTUN, stil)
    return satir + 1


def _ay_sonu(ws, satir: int, veri: AyRaporVerisi, dil: str, stil: RaporStili) -> int:  # type: ignore[no-untyped-def]
    m, kart = AY_RAPORU[dil], veri.kart
    durum, kapali, acik = str(kart["durum"]), bool(kart["kapali"]), len(kart["acik"])  # type: ignore[arg-type]
    karsilastirildi = durum != "karsilastirilmadi"
    t = date.fromisoformat(str(kart["tarih"]))
    aciklama = m["aciklama_kapali_acik"].format(sayi=acik) if durum == "acik" and kapali else m[f"aciklama_{durum}"]
    kapanis = veri.kapanislar.get(str(kart["tarih"])) if kapali else None
    kalemler: list[tuple[str, object, str | None, str | None, bool]] = [
        (m["ay_sonu_gunu"], datetime(t.year, t.month, t.day), TARIH_BICIMI, None, False),
        (m["durum"], AY_SONU_DURUMU[dil][durum].format(sayi=acik), None, durum, False),
        (m["aciklama"], aciklama, None, None, True),
    ]
    for etiket, sayi in ((m["hesap_sayisi"], kart["hesap"]), (m["denk"], kart["denk"]), (m["istisna"], kart["istisna"]), (m["acik"], acik)):
        kalemler.append((etiket, sayi if karsilastirildi else m["yok"], ADET_BICIMI if karsilastirildi else None, None, False))
    kalemler += [(m["kapatan"], kapanis.kapatan if kapanis else m["yok"], None, None, False),
                 (m["kapanis"], yerel_saat(kapanis.zaman) if kapanis else m["yok"], SAAT_BICIMI if kapanis else None, None, False)]
    islem = kart.get("islem")
    if isinstance(islem, Mapping):  # T-107: yalnız işlem mutabakatı açıkken ve ay sonu karşılaştırıldıysa
        kalemler.append((m["islem"], islem_cumlesi(islem, kapali, dil), None, None, True))
    for etiket, deger, bicim, rozet_kodu, birlesik in kalemler:
        satir = _bilgi(ws, satir, etiket, deger, stil, bicim, rozet_kodu, birlesik)
    return satir


def ozet_sayfasi(ws, veri: AyRaporVerisi, dil: str, stil: RaporStili, logo: bytes | None) -> None:  # type: ignore[no-untyped-def]
    m, ozet = AY_RAPORU[dil], veri.govde["ozet"]
    genislikler(ws, *GENISLIK)
    ws["A1"], ws["A2"] = m["baslik"], alt_baslik(veri, dil)
    ws["A1"].font, ws["A1"].alignment = stil.baslik, Alignment(vertical="center")
    ws["A2"].font, ws["A2"].alignment = stil.alt_baslik, Alignment(vertical="top")
    ws.row_dimensions[1].height, ws.row_dimensions[2].height = 34, 22
    for sutun in range(1, _SUTUN + 1):
        ws.cell(row=2, column=sutun).border = stil.antet_cizgisi
    logo_ekle(ws, logo, sag_sutun=_SUTUN)

    satir = _bolum(ws, 3, m["bilgiler"], stil)
    satir = _bilgi(ws, satir, m["sirket"], sirket_metni(veri.sirket), stil)
    satir = _bilgi(ws, satir, m["ay"], ay_adi(veri.yil, veri.ay, dil), stil)
    satir = _bolum(ws, satir, m["gunler_bolumu"], stil)
    for etiket, anahtar in ((m["mutabakat_gunu"], "isGunu"), (m["kapanan"], "kapanan"), (m["suren"], "suren"), (m["baslamadi"], "baslamadi")):
        satir = _bilgi(ws, satir, etiket, ozet[anahtar], stil, ADET_BICIMI)  # type: ignore[index]
    satir = _ay_sonu(ws, _bolum(ws, satir, m["ay_sonu_bolumu"], stil), veri, dil, stil)
    satir = bosluk(ws, satir, 14)
    ws.cell(row=satir, column=1, value=m["not"]).font = stil.not_yazisi
