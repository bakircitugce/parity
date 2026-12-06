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
- Tasarım kodu ve seri kuruma özeldir: ayardan gelir (IADE_TASARIM_KODU, IADE_SERI); boşsa listede yer almaz.
Bu gövde yalnız fatura basit kurala uyuyorsa ve SAP tutarı tutuyorsa kurulur (karsilastirma.py); tahminle doldurulan alan yoktur.
"""

from __future__ import annotations

from decimal import Decimal

from .. import para
from .fatura_denetimi import ULUSAL_PARA_BIRIMI, kdv_orani, kdv_toplami
from .fatura_xml import AsilFatura, Taraf

FATURA_TIPI = "IADE"
SENARYO = "TEMELFATURA"
MAL_HIZMET = "IADE FATURASI"  # kod ve açıklama
MIKTAR = "1"
BIRIM = "Adet"
SIFIR_KDV_MUAFIYETI = "351"  # KDV - İstisna Olmayan Diğer


def oran_yazisi(oran: Decimal) -> str:
    """Oranın yalın yazımı: 20.00 → "20", 0 → "0", 1.5 → "1.5"."""
    return format(oran.normalize(), "f")


def taraf_govdesi(taraf: Taraf) -> dict[str, str]:
    return {"kimlikTuru": taraf.kimlik_turu, "kimlik": taraf.kimlik, "unvan": taraf.unvan, "sokak": taraf.sokak, "binaAdi": taraf.bina_adi,
            "binaNo": taraf.bina_no, "kapiNo": taraf.kapi_no, "ilce": taraf.ilce, "sehir": taraf.sehir, "postaKodu": taraf.posta_kodu,
            "ulke": taraf.ulke, "vergiDairesi": taraf.vergi_dairesi}


def form_kur(fatura: AsilFatura, kur: str, kur_kaynagi: str, tasarim_kodu: str = "", seri: str = "") -> dict[str, object]:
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
        "tasarimKodu": tasarim_kodu, "seri": seri,
        "alici": taraf_govdesi(fatura.satici),
        "faturaTipi": FATURA_TIPI, "senaryo": SENARYO,
        "paraBirimi": fatura.para_birimi, "ulusalParaBirimi": ULUSAL_PARA_BIRIMI,
        "kur": kur if dovizli else "", "kurKaynagi": kur_kaynagi if dovizli else "",
        "dovizTarihi": fatura.tarih.isoformat() if dovizli else "",
        "asilFaturaNo": fatura.no, "asilFaturaTarihi": fatura.tarih.isoformat(),
        "satirlar": satirlar,
        "toplamlar": {"matrah": para.duz_yaz(fatura.matrah), "kdv": para.duz_yaz(kdv_toplami(fatura)), "kdvDahil": para.duz_yaz(fatura.kdv_dahil)},
    }
