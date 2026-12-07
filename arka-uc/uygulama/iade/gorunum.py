"""
İade çalışmasının ekrana giden gövdesi (T-219) — geçerli belgelerden okunan ve karşılaştırılan sonucun JSON biçimi.

Ekran hesap YAPMAZ: durum, fark, sayılar ve portala yazılacaklar burada hazır gider. Tutarlar düz metin ("1700.00" — para.duz_yaz),
tarihler ISO, kur yazıldığı gibi. Neden ve uyarılar kod + değer taşır; cümlesi ekranın sözlüğündedir.
Dosyanın bayt boyutu gövdeye GİRMEZ: ekran kullanmıyor; Excel'in boyutu üretildiği ana göre oynadığı için sözleşme örneğini de oynatıyordu.
Gövde: belgeler (yüklenenler) · sapDokumu (özeti; yoksa null) · kalemler (SAP kalemi başına sonuç) · sahipsizFaturalar (numarası
dökümde geçmeyen XML'ler) · okunamayanBelgeler · sayilar (durum başına kalem sayısı; ekrandaki özet kartları).
"""

from __future__ import annotations

from .. import para
from .fatura_denetimi import kdv_toplami
from .fatura_xml import AsilFatura
from .form import KurumSabitleri, taraf_govdesi
from .karsilastirma import DURUMLAR, KalemSonucu, OkunanFatura, karsilastir
from .okuma import belgeleri_oku
from .saklama import Belge
from .sap_dokumu import SapDokumu, SapSatiri


def _belge(belge: Belge, fatura_no: str = "") -> dict[str, object]:
    return {"id": belge.id, "tur": belge.tur, "ad": belge.ad, "yukleyen": belge.yukleyen, "yuklendi": belge.yuklendi.isoformat(),
            "faturaNo": fatura_no}


def _fatura(okunan: OkunanFatura) -> dict[str, object]:
    fatura: AsilFatura = okunan.fatura  # type: ignore[assignment]
    return {"belgeId": okunan.belge_id, "ad": okunan.ad, "no": fatura.no, "tarih": fatura.tarih.isoformat(), "tip": fatura.tip,
            "senaryo": fatura.senaryo, "paraBirimi": fatura.para_birimi, "matrah": para.duz_yaz(fatura.matrah),
            "kdv": para.duz_yaz(kdv_toplami(fatura)), "kdvDahil": para.duz_yaz(fatura.kdv_dahil),
            "satici": taraf_govdesi(fatura.satici), "alici": taraf_govdesi(fatura.alici)}


def _sap_satiri(satir: SapSatiri) -> dict[str, object]:
    return {"satirNo": satir.satir_no, "tutar": para.duz_yaz(satir.tutar), "paraBirimi": satir.para_birimi, "vergiKodu": satir.vergi_kodu,
            "belgeNo": satir.belge_no, "tedarikci": satir.tedarikci,
            "belgeTarihi": satir.belge_tarihi.isoformat() if satir.belge_tarihi else None, "kapali": satir.kapali}


def _kalem(kalem: KalemSonucu) -> dict[str, object]:
    return {
        "referans": kalem.referans, "durum": kalem.durum,
        "nedenler": [n.disari() for n in kalem.nedenler], "uyarilar": [u.disari() for u in kalem.uyarilar],
        "sap": {"toplam": para.duz_yaz(kalem.sap_toplami) if kalem.sap_toplami is not None else None,
                "paraBirimi": kalem.sap_para_birimi, "satirlar": [_sap_satiri(s) for s in kalem.satirlar]},
        "fatura": _fatura(kalem.fatura) if kalem.fatura is not None else None,
        "fark": para.duz_yaz(kalem.fark) if kalem.fark is not None else None,
        "form": kalem.form,
    }


def _dokum_ozeti(belge: Belge, dokum: SapDokumu | None, hata: str) -> dict[str, object]:
    satirlar = dokum.satirlar if dokum else ()
    return {"belgeId": belge.id, "ad": belge.ad, "okunamadi": hata or None,
            "satirSayisi": len(satirlar), "okunamayanSatirlar": [h.satir_no for h in dokum.hatalar] if dokum else [],
            "referanssizSatirlar": list(dokum.referanssiz) if dokum else [],
            "sirketKodlari": sorted({s.sirket_kodu for s in satirlar if s.sirket_kodu}),
            "hesaplar": sorted({s.hesap for s in satirlar if s.hesap})}


def govde(belgeler: list[tuple[Belge, bytes]], kurum: KurumSabitleri = KurumSabitleri()) -> dict[str, object]:
    """Şirketin geçerli belgelerinden iade çalışmasının bütün gövdesi."""
    dokum_belgesi, dokum, dokum_hatasi, faturalar = belgeleri_oku(belgeler)
    sonuc = karsilastir(dokum, faturalar, kurum)
    numaralar = {f.belge_id: f.fatura.no for f in faturalar if f.fatura is not None}
    sayilar = {durum: sum(1 for k in sonuc.kalemler if k.durum == durum) for durum in DURUMLAR}
    return {
        "belgeler": [_belge(b, numaralar.get(b.id, "")) for b, _ in belgeler],
        "sapDokumu": _dokum_ozeti(dokum_belgesi, dokum, dokum_hatasi) if dokum_belgesi is not None else None,
        "kalemler": [_kalem(k) for k in sonuc.kalemler],
        "sahipsizFaturalar": [_fatura(f) for f in sonuc.sahipsiz],
        "okunamayanBelgeler": [{"belgeId": f.belge_id, "ad": f.ad, "kod": f.hata_kodu} for f in sonuc.okunamayan],
        "sayilar": {"toplam": len(sonuc.kalemler), **sayilar},
    }
