"""
SAP açık kalem dökümü okuyucusu — iade faturası modülü (T-219). FBL3N ekranının Excel'e aktarımı (Tuğçe'nin örneği, 01.12.2026):
tek sayfa, 1. satır başlık, her satır bir muhasebe kalemi. Aynı fatura vergi koduna göre birden çok satırdır (örnekte iki satır).

- Başlık satırı kolon ADLARINDAN bulunur (sıra değişse de, fazla kolon olsa da okunur); liste katmanı T-Base listeleriyle ortaktır
  (okuyucular/tbase_liste.py: başlık arama, tek kolon kuralı, gövde). Zorunlu: Reference, Amount in DC, Curr. ve kalemin açık mı
  kapalı mı olduğunu söyleyen kolonlardan en az biri (Clrng doc. ya da Stat). Eksik kolon tahminle tamamlanmaz: açık hata.
- Tutar tablo katmanından (float'ın girdiği tek kapı), kuruşu kuruşuna; boş tutar sıfır SAYILMAZ.
- Açık / kapalı: denkleştirme belgesi (Clrng doc.) doluysa kalem kapanmıştır. Durum simgesi (Stat) varsa çapraz denetlenir: SAP
  simgeyi dilden bağımsız kodla yazar ("@5B…" kapalı, "@5C…" açık; yanındaki "Cleared" / "Open" yazısı oturum diline göre değişir).
  İkisi çelişirse ya da simge tanınmıyorsa (ör. ön kayıt) ve denkleştirme belgesi yoksa durum BELİRSİZDİR — kalem insana düşer.
  🔴 Tuğçe'nin örnek dökümündeki dört satırın dördü de kapanmış kalemdi; kendi aracı duruma hiç bakmıyordu. Kapanmış kaleme ikinci
  kez iade faturası kesmek vergisel sonuç doğurur.
- Referansı boş satır (ara toplam, serbest kayıt) hiçbir faturaya bağlanamaz: karşılaştırmaya girmez, satır numarasıyla bildirilir.
- Okunamayan satır dökümü düşürmez: satır numarası ve referansıyla ayrı listelenir; o referansın kalemi "elle bakılmalı" olur.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..okuyucular import tbase_liste as liste
from ..okuyucular.tablo import OkumaHatasi, bos_mu, metin, satirlari_oku, tarih_hucresi, tutar_bicimi_sec

KOLONLAR = {  # alan → SAP'in başlık yazısı (İngilizce oturum; Tuğçe'nin örneğindeki yazım)
    "referans": "Reference", "tutar": "Amount in DC", "para_birimi": "Curr.", "simge": "Stat", "denklestirme": "Clrng doc.",
    "tedarikci": "Supplier", "belge_no": "DocumentNo", "vergi_kodu": "Tx", "belge_tarihi": "Doc. Date", "sirket_kodu": "CoCd",
    "hesap": "Account",
}
ZORUNLU = ("referans", "tutar", "para_birimi")
BICIMLER = ("xlsx", "xls")
_KAPALI_SIMGE, _ACIK_SIMGE = "@5B", "@5C"


@dataclass(frozen=True)
class SapSatiri:
    satir_no: int  # dökümdeki satır (1'den)
    referans: str  # asıl faturanın numarası (büyük harf)
    tutar: Decimal  # belge para biriminde, işaretiyle
    para_birimi: str
    kapali: bool | None  # None: açık mı kapalı mı belirsiz
    tedarikci: str
    belge_no: str
    vergi_kodu: str
    belge_tarihi: date | None
    sirket_kodu: str
    hesap: str


@dataclass(frozen=True)
class SatirHatasi:
    satir_no: int
    referans: str
    kod: str


@dataclass(frozen=True)
class SapDokumu:
    satirlar: tuple[SapSatiri, ...]
    hatalar: tuple[SatirHatasi, ...]
    referanssiz: tuple[int, ...]  # referansı boş satırların numaraları


def kapali_mi(simge: str | None, denklestirme: str | None) -> bool | None:
    """Kalem kapanmış mı: True / False; belirsizse None. `None` girdi = o kolon dökümde yok."""
    kod = (simge or "").strip().upper()
    simgeden = True if kod.startswith(_KAPALI_SIMGE) else False if kod.startswith(_ACIK_SIMGE) else None
    if denklestirme is None:
        return simgeden
    belgeden = bool(denklestirme.strip())
    if not kod:
        return belgeden
    if simgeden is None:
        return True if belgeden else None
    return belgeden if belgeden == simgeden else None


def _satir(satir: list[object], satir_no: int, kolonlar: dict[str, int], referans: str, tutar_bicimi: str) -> SapSatiri:
    def yazi(alan: str) -> str | None:
        return metin(liste.hucre(satir, kolonlar[alan])) if alan in kolonlar else None

    tarih_hucre = liste.hucre(satir, kolonlar["belge_tarihi"]) if "belge_tarihi" in kolonlar else None
    try:
        belge_tarihi = None if bos_mu(tarih_hucre) else tarih_hucresi(tarih_hucre)
    except OkumaHatasi:
        belge_tarihi = None  # yalnız bilgi ve çapraz denetim içindir; okunamayan tarih kalemi düşürmez (denetim yapılmaz)
    return SapSatiri(
        satir_no=satir_no, referans=referans,
        tutar=liste.tutar(liste.hucre(satir, kolonlar["tutar"]), tutar_bicimi),
        para_birimi=liste.para_birimi(liste.hucre(satir, kolonlar["para_birimi"])),
        kapali=kapali_mi(yazi("simge"), yazi("denklestirme")),
        tedarikci=yazi("tedarikci") or "", belge_no=yazi("belge_no") or "", vergi_kodu=(yazi("vergi_kodu") or "").upper(),
        belge_tarihi=belge_tarihi, sirket_kodu=yazi("sirket_kodu") or "", hesap=yazi("hesap") or "",
    )


def oku(icerik: bytes, bicim: str) -> SapDokumu:
    """Dökümü okur. Dosya açılamazsa ya da başlık tanınmazsa OkumaHatasi (kod: dosya · baslik · tutar); satır hataları dökümün içinde."""
    if bicim not in BICIMLER:
        raise OkumaHatasi("dosya", "SAP dökümü Excel dosyası olmalı (.xlsx ya da .xls)")
    satirlar = satirlari_oku(icerik, bicim)
    bulunan = liste.basligi_bul(satirlar, KOLONLAR, ZORUNLU)
    if bulunan is None:
        raise OkumaHatasi("baslik", "SAP dökümü tanınmadı: başlık satırında " + ", ".join(KOLONLAR[a] for a in ZORUNLU) + " kolonları olmalı")
    baslik_sirasi, yerler = bulunan
    kolonlar = liste.tek_kolonlar(yerler, KOLONLAR, ZORUNLU)
    if "simge" not in kolonlar and "denklestirme" not in kolonlar:
        raise OkumaHatasi("baslik", f"dökümde kalemin açık mı kapalı mı olduğunu söyleyen kolon yok ({KOLONLAR['denklestirme']} ya da "
                                    f"{KOLONLAR['simge']} olmalı); kapanmış kaleme iade faturası kesilmez")
    govde = liste.govde(satirlar, baslik_sirasi)
    tutar_bicimi = tutar_bicimi_sec(liste.hucre(s, kolonlar["tutar"]) for _, s in govde)
    okunan: list[SapSatiri] = []
    hatalar: list[SatirHatasi] = []
    referanssiz: list[int] = []
    for satir_no, satir in govde:
        referans = metin(liste.hucre(satir, kolonlar["referans"])).upper()
        if not referans:
            referanssiz.append(satir_no)
            continue
        try:
            okunan.append(_satir(satir, satir_no, kolonlar, referans, tutar_bicimi))
        except OkumaHatasi as hata:
            hatalar.append(SatirHatasi(satir_no, referans, hata.kod))
    return SapDokumu(tuple(okunan), tuple(hatalar), tuple(referanssiz))
