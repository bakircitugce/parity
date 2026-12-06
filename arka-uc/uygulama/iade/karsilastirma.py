"""
İade çalışmasının sonucu (T-219) — SAP kalemleri ↔ asıl faturalar; saf (veritabanı, dosya, saat yok).

Kalem = dökümde aynı referansı (asıl fatura numarası) taşıyan satırlar. Her kalem bir durum alır (öncelik sırasıyla):
  kapali               SAP'te kapanmış (bütün satırları denkleştirilmiş): iade faturası KESİLMEZ.
  fatura_yok           bu referansın e-fatura XML'i yüklenmemiş.
  elle_bakilmali       basit kural uygulanamıyor (nedenler listesi): fatura kurala uymuyor, aynı numaralı birden çok XML, SAP
                       satırı okunamadı, kalemin açık mı kapalı mı olduğu belirsiz, para birimi / tedarikçi karışık, tutar ≤ 0.
  para_birimi_tutmuyor SAP'in para birimi faturanınkinden farklı.
  tutar_tutmuyor       SAP tutarı ≠ fatura matrahı (KDV hariç; Tuğçe 06.12.2026) — kuruşu kuruşuna, tolerans yok.
  hazir                hepsi tutuyor: portala yazılacaklar hazır.
"Portala yazılacaklar" (form) yalnız fatura kurala uyuyor VE para birimi ile tutar tutuyorsa kurulur. Kapanmış kalemde de kurulur
(elle kesilmiş faturayla karşılaştırabilmek için) ama durum "kapali" kalır: ekran "kesilmez" der, kalem "hazır" sayılmaz.
Uyarı (bilgi; kalemi engellemez): kur faturanın notundan okundu · SAP'in vergi kodu kırılımı faturanın KDV kırılımıyla eşleşmiyor ·
SAP'teki belge tarihi faturanın tarihinden farklı · asıl faturada %0'lı kalemin muafiyet kodu 351 değil (iade faturasında yine 351).
🔴 Tuğçe'nin kendi aracı tutarı 5 kuruş toleransla eşliyordu ve kalemin kapanmış olup olmadığına bakmıyordu (06.12.2026 incelemesi).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .. import para
from .fatura_denetimi import Engel, engeller, kdv_orani, kur_sec, oran_toplamlari
from .fatura_xml import KDV, AsilFatura
from .form import SIFIR_KDV_MUAFIYETI, form_kur
from .sap_dokumu import SapDokumu, SapSatiri, SatirHatasi

DURUMLAR = ("hazir", "fatura_yok", "tutar_tutmuyor", "para_birimi_tutmuyor", "elle_bakilmali", "kapali")


@dataclass(frozen=True)
class OkunanFatura:
    """Yüklenmiş bir fatura belgesi: okunduysa `fatura`, okunamadıysa `hata_kodu`."""

    belge_id: int
    ad: str
    fatura: AsilFatura | None = None
    hata_kodu: str = ""


@dataclass(frozen=True)
class KalemSonucu:
    referans: str
    durum: str
    nedenler: tuple[Engel, ...]
    uyarilar: tuple[Engel, ...]
    satirlar: tuple[SapSatiri, ...]
    sap_toplami: Decimal | None  # satırlar tek para birimindeyse
    sap_para_birimi: str  # tek para birimi; karışıksa ""
    fatura: OkunanFatura | None  # tek eşleşen fatura
    fark: Decimal | None  # SAP toplamı − fatura matrahı (ikisi de belli ve aynı para birimindeyse)
    form: dict[str, object] | None


@dataclass(frozen=True)
class Sonuc:
    kalemler: tuple[KalemSonucu, ...]
    sahipsiz: tuple[OkunanFatura, ...]  # numarası dökümde geçmeyen faturalar
    okunamayan: tuple[OkunanFatura, ...]


def _sap_nedenleri(satirlar: list[SapSatiri], hatalar: list[SatirHatasi], para_birimleri: list[str], toplam: Decimal | None) -> list[Engel]:
    nedenler: list[Engel] = []
    if hatalar:
        nedenler.append(Engel("sap_satiri_okunamadi", {"satirlar": ", ".join(str(h.satir_no) for h in hatalar)}))
    if len(para_birimleri) > 1:
        nedenler.append(Engel("sap_para_birimi_karisik", {"paraBirimleri": ", ".join(para_birimleri)}))
    if len({s.tedarikci for s in satirlar if s.tedarikci}) > 1:
        nedenler.append(Engel("sap_tedarikci_karisik"))
    if satirlar and {s.kapali for s in satirlar} not in ({True}, {False}):
        nedenler.append(Engel("sap_durumu_belirsiz"))
    if toplam is not None and toplam <= 0:
        nedenler.append(Engel("sap_tutari_gecersiz", {"tutar": para.duz_yaz(toplam)}))
    return nedenler


def _uyarilar(satirlar: list[SapSatiri], fatura: AsilFatura, kur_kaynagi: str, toplam_tutuyor: bool) -> list[Engel]:
    """Kalemi engellemeyen bilgiler. Vergi kodu kırılımına yalnız toplam tutuyorsa bakılır (toplam tutmuyorsa kırılım da tutmaz: tekrar)."""
    uyarilar: list[Engel] = []
    if kur_kaynagi == "not":
        uyarilar.append(Engel("kur_nottan"))
    if toplam_tutuyor and satirlar and all(s.vergi_kodu for s in satirlar):
        koddan = (para.topla(s.tutar for s in satirlar if s.vergi_kodu == kod) for kod in {s.vergi_kodu for s in satirlar})
        sapdan = sorted(t for t in koddan if t != 0)
        faturadan = sorted(oran_toplamlari([(o, k.tutar) for k in fatura.kalemler if (o := kdv_orani(k)) is not None]).values())
        if sapdan != faturadan:
            uyarilar.append(Engel("kdv_kirilimi_farkli"))
    tarihler = sorted({s.belge_tarihi for s in satirlar if s.belge_tarihi and s.belge_tarihi != fatura.tarih})
    if tarihler:
        uyarilar.append(Engel("tarih_farkli", {"sap": ", ".join(t.isoformat() for t in tarihler), "fatura": fatura.tarih.isoformat()}))
    kodlar = sorted({v.muafiyet_kodu for k in fatura.kalemler if kdv_orani(k) == 0 for v in k.vergiler
                     if v.tur == KDV and v.muafiyet_kodu not in ("", SIFIR_KDV_MUAFIYETI)})
    if kodlar:
        uyarilar.append(Engel("asil_muafiyet_kodu", {"kodlar": ", ".join(kodlar)}))
    return uyarilar


def _kalem(referans: str, satirlar: list[SapSatiri], hatalar: list[SatirHatasi], eslesen: list[OkunanFatura], tasarim_kodu: str,
           seri: str) -> KalemSonucu:
    para_birimleri = sorted({s.para_birimi for s in satirlar})
    toplam = para.topla(s.tutar for s in satirlar) if satirlar and len(para_birimleri) == 1 else None
    nedenler = _sap_nedenleri(satirlar, hatalar, para_birimleri, toplam)
    kapali = bool(satirlar) and not hatalar and all(s.kapali is True for s in satirlar)
    okunan = eslesen[0] if len(eslesen) == 1 else None
    fatura = okunan.fatura if okunan else None
    kur, kur_kaynagi, uyarilar, fark, form = "", "", [], None, None
    if len(eslesen) > 1:
        nedenler.append(Engel("birden_cok_fatura", {"dosyalar": ", ".join(sorted(f.ad for f in eslesen))}))
    pb_tutuyor = fatura is not None and para_birimleri == [fatura.para_birimi]
    if fatura is not None and toplam is not None and pb_tutuyor:
        fark = toplam - fatura.matrah
    if fatura is not None:
        nedenler.extend(engeller(fatura))
        kur, kur_kaynagi, _ = kur_sec(fatura)
        uyarilar = _uyarilar(satirlar, fatura, kur_kaynagi, toplam_tutuyor=fark == 0)
    if kapali:
        durum = "kapali"
    elif not eslesen:
        durum = "fatura_yok"
    elif nedenler:
        durum = "elle_bakilmali"
    elif not pb_tutuyor:
        durum = "para_birimi_tutmuyor"
    elif fark != 0:
        durum = "tutar_tutmuyor"
    else:
        durum = "hazir"
    if fatura is not None and not nedenler and pb_tutuyor and fark == 0:
        form = form_kur(fatura, kur, kur_kaynagi, tasarim_kodu, seri)
    return KalemSonucu(referans=referans, durum=durum, nedenler=tuple(nedenler), uyarilar=tuple(uyarilar), satirlar=tuple(satirlar),
                       sap_toplami=toplam, sap_para_birimi=para_birimleri[0] if len(para_birimleri) == 1 else "", fatura=okunan,
                       fark=fark, form=form)


def karsilastir(dokum: SapDokumu | None, faturalar: list[OkunanFatura], tasarim_kodu: str = "", seri: str = "") -> Sonuc:
    """Dökümün her kalemini faturasıyla eşler ve sonucunu kurar; döküm yoksa kalem yoktur (faturalar "sahipsiz" listelenir)."""
    numaraya: dict[str, list[OkunanFatura]] = {}
    for okunan in faturalar:
        if okunan.fatura is not None:
            numaraya.setdefault(okunan.fatura.no, []).append(okunan)
    satirlar: dict[str, list[SapSatiri]] = {}
    hatalar: dict[str, list[SatirHatasi]] = {}
    ilk_satir: dict[str, int] = {}
    if dokum is not None:
        for satir in dokum.satirlar:
            satirlar.setdefault(satir.referans, []).append(satir)
        for hata in dokum.hatalar:
            hatalar.setdefault(hata.referans, []).append(hata)
        for kayit in (*dokum.satirlar, *dokum.hatalar):
            ilk_satir[kayit.referans] = min(ilk_satir.get(kayit.referans, kayit.satir_no), kayit.satir_no)
    kalemler = tuple(_kalem(ref, satirlar.get(ref, []), hatalar.get(ref, []), numaraya.get(ref, []), tasarim_kodu, seri)
                     for ref in sorted(ilk_satir, key=lambda r: ilk_satir[r]))
    return Sonuc(kalemler=kalemler,
                 sahipsiz=tuple(o for no, liste in numaraya.items() if no not in ilk_satir for o in liste),
                 okunamayan=tuple(o for o in faturalar if o.fatura is None))
