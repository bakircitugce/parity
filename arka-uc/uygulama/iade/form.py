"""
Portala yazılacaklar (T-219) — asıl faturadan iade faturası formunun değerleri; saf (veritabanı, dosya, saat yok).

Kaynak: Tuğçe'nin iş aktarım belgesi (01.12.2026) ve cevapları (06.12.2026). "Altın kural: iade faturasına girilen her bilgi asıl
faturadan birebir alınır." Buradaki her değer ya asıl faturanın XML'inden okunmuştur ya da belgenin "her zaman" dediği sabittir:
- Alıcı = asıl faturayı KESEN taraf (bizim VKN'miz değil — belgedeki en sık karışan bilgi; XML'de satıcı ayrı alandır, karışmaz).
- Fatura tipi her zaman İade, senaryo her zaman Temel Fatura; ulusal para birimi TRY.
- Belge para birimi asıl faturanınki; dövizliyse kur asıl faturadaki kur, döviz tarihi ASIL faturanın tarihi (bugün değil).
  Fatura tarihi bugündür: bu değer burada ÜRETİLMEZ (saat yok); ekran "bugün" der.
- Asıl faturanın her kalemi bir satır: kod ve açıklama "IADE FATURASI", miktar 1, birim Adet, birim fiyat kalemin KDV hariç tutarı,
  KDV oranı kalemin oranı. Oran %0 ise muafiyet kodu 351, değilse BOŞ (Tuğçe 06.12: "KDV 0'sa her zaman 351").
- Tasarım kodu, onay hiyerarşisi ve seri kuruma özeldir ve her faturada aynıdır: ayardan gelir (IADE_TASARIM_KODU,
  IADE_ONAY_HIYERARSISI, IADE_SERI — `KurumSabitleri`); boş olan listede yer almaz. Onay hiyerarşisi 07.12.2026'da eklendi (T-222;
  Tuğçe ilk gerçek denemeden sonra: portalda zorunlu alan, "her faturada otomatik ve sabit gelsin").
Bu gövde yalnız fatura basit kurala uyuyorsa ve SAP tutarı tutuyorsa kurulur (karsilastirma.py); tahminle doldurulan alan yoktur.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from .. import para
from .fatura_denetimi import ULUSAL_PARA_BIRIMI, kdv_orani, kdv_toplami
from .fatura_xml import AsilFatura, Taraf

if TYPE_CHECKING:
    from ..ayarlar import Ayarlar

FATURA_TIPI = "IADE"
SENARYO = "TEMELFATURA"
MAL_HIZMET = "IADE FATURASI"  # kod ve açıklama
MIKTAR = "1"
BIRIM = "Adet"
SIFIR_KDV_MUAFIYETI = "351"  # KDV - İstisna Olmayan Diğer


@dataclass(frozen=True)
class KurumSabitleri:
    """Kuruma özel, her iade faturasında aynı yazılan değerler. Koda yazılmaz: kurulumun ayarından gelir. Boş olan hazırlanan listede
    yer almaz; portalı doldururken o adım "ayarlı değil" diye atlanır (insan seçer)."""

    tasarim_kodu: str = ""
    onay_hiyerarsisi: str = ""
    seri: str = ""

    @classmethod
    def ayardan(cls, ayar: Ayarlar) -> KurumSabitleri:
        return cls(ayar.iade_tasarim_kodu, ayar.iade_onay_hiyerarsisi, ayar.iade_seri)


def oran_yazisi(oran: Decimal) -> str:
    """Oranın yalın yazımı: 20.00 → "20", 0 → "0", 1.5 → "1.5"."""
    return format(oran.normalize(), "f")


def taraf_govdesi(taraf: Taraf) -> dict[str, str]:
    return {"kimlikTuru": taraf.kimlik_turu, "kimlik": taraf.kimlik, "unvan": taraf.unvan, "sokak": taraf.sokak, "binaAdi": taraf.bina_adi,
            "binaNo": taraf.bina_no, "kapiNo": taraf.kapi_no, "ilce": taraf.ilce, "sehir": taraf.sehir, "postaKodu": taraf.posta_kodu,
            "ulke": taraf.ulke, "vergiDairesi": taraf.vergi_dairesi}


def form_kur(fatura: AsilFatura, kur: str, kur_kaynagi: str, kurum: KurumSabitleri = KurumSabitleri()) -> dict[str, object]:
    """İade faturası formunun değerleri. Çağıran, faturanın basit kurala uyduğunu ve kurun seçildiğini önceden denetlemiş olmalı:
    oranı belirsiz kalemde ya da kursuz dövizli faturada ValueError (eksik değerle form kurulmaz)."""
    dovizli = fatura.para_birimi != ULUSAL_PARA_BIRIMI
    if dovizli and not kur:
        raise ValueError("dövizli faturada kur seçilmeden form kurulmaz")
    satirlar: list[dict[str, object]] = []
    for kalem in fatura.kalemler:
        oran = kdv_orani(kalem)
        if oran is None:
            raise ValueError(f"{kalem.sira}. kalemin KDV oranı belirsiz; form kurulmaz")
        satirlar.append({"sira": kalem.sira, "asilKalem": kalem.ad, "kod": MAL_HIZMET, "aciklama": MAL_HIZMET, "miktar": MIKTAR,
                         "birim": BIRIM, "birimFiyat": para.duz_yaz(kalem.tutar), "kdvOrani": oran_yazisi(oran),
                         "muafiyetKodu": SIFIR_KDV_MUAFIYETI if oran == 0 else ""})
    return {
        "tasarimKodu": kurum.tasarim_kodu, "onayHiyerarsisi": kurum.onay_hiyerarsisi, "seri": kurum.seri,
        "alici": taraf_govdesi(fatura.satici),
        "faturaTipi": FATURA_TIPI, "senaryo": SENARYO,
        "paraBirimi": fatura.para_birimi, "ulusalParaBirimi": ULUSAL_PARA_BIRIMI,
        "kur": kur if dovizli else "", "kurKaynagi": kur_kaynagi if dovizli else "",
        "dovizTarihi": fatura.tarih.isoformat() if dovizli else "",
        "asilFaturaNo": fatura.no, "asilFaturaTarihi": fatura.tarih.isoformat(),
        "satirlar": satirlar,
        "toplamlar": {"matrah": para.duz_yaz(fatura.matrah), "kdv": para.duz_yaz(kdv_toplami(fatura)), "kdvDahil": para.duz_yaz(fatura.kdv_dahil)},
    }
