"""
Açıklama metinleri — sonuç nedenleri ve doğrulama denetimleri, iki dilde (tr / en).

Motor ve doğrulama cümle değil KOD ve DEĞER üretir: ("fark", {"banka_sap": "-500.00", ...}). Cümle burada, istenen dilde
kurulur. Veritabanına yazılan Türkçe neden de buradan çıkar: ekran, rapor ve kayıt aynı cümleyi söyler; İngilizce ekran ve
rapor aynı değerlerden kendi cümlesini kurar.
🔴 27.09.2026: neden metinleri motorda Türkçe yazılıyordu; İngilizce raporda ve ekranda Türkçe cümle görünecekti.

Değerler JSON'a yazılabilir biçimde taşınır: tutar düz metin ("-500.00"), tarih ISO ("2026-09-23"), liste liste.
Dile göre biçim burada yapılır: tutar "1.234,56" / "1,234.56"; tarih "23.09.2026" / "2026-09-23".
Bilinmeyen kod ya da eksik değer açık hatadır (KeyError): cümle yarım ya da yanlış çıkmaz; testler her kodu iki dilde kurar.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from .para import tutar_yaz

DILLER = ("tr", "en")

SABLONLAR: dict[str, dict[str, str]] = {
    "tr": {
        # doğrulama denetimleri (dogrulama.py)
        "hareketler_acilis_yok": "belgede açılış bakiyesi yok",
        "hareketler_tuttu": "açılış {acilis} + hareketler = kapanış {kapanis}",
        "hareketler_tuttu_hareketsiz": "açılış {acilis} + hareketler = kapanış {kapanis} (hareket yok)",
        "hareketler_tutmadi": "açılış + hareketler = {hesaplanan}, ama belgedeki kapanış {kapanis}",
        "sureklilik_ilk_gun": "önceki günün ekstresi yok (ilk gün)",
        "sureklilik_onceki_belirsiz": "önceki günün ({onceki_tarih}) kapanışı belirsiz: o gün için farklı kapanışlı birden çok ekstre var, biri seçilmeli",
        "sureklilik_cok_eski": "önceki ekstre çok eski ({onceki_tarih}); arada belgesiz iş günü var, eksik belge olabilir",
        "sureklilik_para_birimi": "önceki ekstre ({onceki_tarih}) başka para biriminde ({onceki_para_birimi}); bugünkü {para_birimi}",
        "sureklilik_acilis_yok": "belgede açılış bakiyesi yok",
        "sureklilik_tuttu": "{onceki_tarih} kapanışı {onceki_kapanis} = bugünkü açılış",
        "sureklilik_tutmadi": "{onceki_tarih} kapanışı {onceki_kapanis}, bugünkü açılış {acilis}",
        "banka_toplamlari_yok": "belgede bankanın toplamları yok",
        "banka_toplamlari_tutmadi": "bankanın toplamı tutmuyor ({tutmayanlar})",
        "banka_toplami_satiri": "{taraf}: banka {banka}, hareketler {hareketler}",
        "banka_toplamlari_tuttu": "bankanın borç/alacak toplamları hareketlerle aynı",
        # sonuç nedenleri (mutabakat/karsilastirma.py)
        "raporda_yok": "T-Base raporunda bu hesabın satırı yok",
        "yanlis_gun": "gelen ekstre bu güne ait değil ({tarihler} tarihli)",
        "ekstre_yok": "bu gün için ekstre gelmedi",
        "mukerrer_ekstre": "bu gün için {adet} farklı ekstre var (kapanış {kapanislar}): biri seçilmeli",
        "mukerrer_rapor": "T-Base raporunda bu hesabın birden çok satırı var: biri seçilmeli",
        "okunamadi": "ekstre kendi içinde tutmuyor: {denetimler}",
        "bakiye_bos": "raporda {bos} boş (sıfır sayılmaz)",
        "para_birimi_farkli": "para birimi tutmuyor: hesap {hesap}, rapor {rapor}, ekstre {ekstre}",
        "fark": "banka − SAP = {banka_sap}; banka − T-Base = {banka_tbase}; T-Base − SAP = {tbase_sap}",
        "dogrulanamadi": "tutarlar aynı ama ekstre doğrulanamadı: {denetimler}",
        "ok": "üç kapanış aynı; ekstre doğrulandı",
        "ok_ilk_gun": "üç kapanış aynı; ekstre kendi içinde tuttu; önceki ekstre sistemde olmadığından süreklilik denetlenemedi (ilk gün)",
        # kaynak gösterimi
        "hucre": "satır {satir}, sütun {sutun}",
    },
    "en": {
        "hareketler_acilis_yok": "no opening balance in the document",
        "hareketler_tuttu": "opening {acilis} + transactions = closing {kapanis}",
        "hareketler_tuttu_hareketsiz": "opening {acilis} + transactions = closing {kapanis} (no transactions)",
        "hareketler_tutmadi": "opening + transactions = {hesaplanan}, but the document's closing is {kapanis}",
        "sureklilik_ilk_gun": "no statement for the previous day (first day)",
        "sureklilik_onceki_belirsiz": "the previous day's ({onceki_tarih}) closing is ambiguous: that day has more than one statement with different closings, one must be chosen",
        "sureklilik_cok_eski": "the previous statement is too old ({onceki_tarih}); a business day in between has no statement, one may be missing",
        "sureklilik_para_birimi": "the previous statement ({onceki_tarih}) is in another currency ({onceki_para_birimi}); today's is {para_birimi}",
        "sureklilik_acilis_yok": "no opening balance in the document",
        "sureklilik_tuttu": "closing of {onceki_tarih} {onceki_kapanis} = today's opening",
        "sureklilik_tutmadi": "closing of {onceki_tarih} is {onceki_kapanis}, today's opening is {acilis}",
        "banka_toplamlari_yok": "the bank's totals are not in the document",
        "banka_toplamlari_tutmadi": "the bank's total does not match ({tutmayanlar})",
        "banka_toplami_satiri": "{taraf}: bank {banka}, transactions {hareketler}",
        "banka_toplamlari_tuttu": "the bank's debit/credit totals match the transactions",
        "raporda_yok": "no row for this account in the T-Base report",
        "yanlis_gun": "the statement received is not for this day (dated {tarihler})",
        "ekstre_yok": "no statement received for this day",
        "mukerrer_ekstre": "{adet} different statements for this day (closing {kapanislar}): one must be chosen",
        "mukerrer_rapor": "the T-Base report has more than one row for this account: one must be chosen",
        "okunamadi": "the statement is not consistent in itself: {denetimler}",
        "bakiye_bos": "{bos} is empty in the report (not counted as zero)",
        "para_birimi_farkli": "currency mismatch: account {hesap}, report {rapor}, statement {ekstre}",
        "fark": "bank − SAP = {banka_sap}; bank − T-Base = {banka_tbase}; T-Base − SAP = {tbase_sap}",
        "dogrulanamadi": "amounts agree but the statement could not be verified: {denetimler}",
        "ok": "all three closings agree; statement verified",
        "ok_ilk_gun": "all three closings agree; the statement is consistent in itself; continuity could not be checked because there is no earlier statement in the system (first day)",
        "hucre": "row {satir}, column {sutun}",
    },
}

_VE = {"tr": " ve ", "en": " and "}
_TARAF = {"tr": {"borc": "borç", "alacak": "alacak"}, "en": {"borc": "debit", "alacak": "credit"}}
_BOS = {"sap": "SAP End", "tbase": "T-Base End"}
_TUTARLAR = {"acilis", "kapanis", "hesaplanan", "onceki_kapanis", "banka_sap", "banka_tbase", "tbase_sap", "banka", "hareketler"}


def dil_sec(dil: str | None) -> str:
    """Desteklenen dil ya da Türkçe."""
    return dil if dil in DILLER else "tr"


def _tutar(deger: object, dil: str) -> str:
    return tutar_yaz(deger if isinstance(deger, Decimal) else Decimal(str(deger)), dil)  # type: ignore[arg-type]


def _tarih(deger: object, dil: str) -> str:
    gun = deger if isinstance(deger, date) else date.fromisoformat(str(deger))
    return f"{gun:%d.%m.%Y}" if dil == "tr" else gun.isoformat()


def _bicimle(ad: str, deger: object, dil: str) -> str:
    if ad in _TUTARLAR:
        return _tutar(deger, dil)
    if ad == "onceki_tarih":
        return _tarih(deger, dil)
    if ad == "tarihler":
        return ", ".join(_tarih(t, dil) for t in deger)  # type: ignore[attr-defined]
    if ad == "kapanislar":
        return _VE[dil].join(_tutar(t, dil) for t in deger)  # type: ignore[attr-defined]
    if ad == "bos":
        return _VE[dil].join(_BOS[b] for b in deger)  # type: ignore[attr-defined]
    if ad == "taraf":
        return _TARAF[dil][str(deger)]
    if ad == "denetimler":
        return "; ".join(metin(d, dil) for d in deger)  # type: ignore[attr-defined]
    if ad == "tutmayanlar":
        return "; ".join(yaz("banka_toplami_satiri", t, dil) for t in deger)  # type: ignore[attr-defined]
    return str(deger)


def yaz(kod: str, degerler: Mapping[str, object], dil: str = "tr") -> str:
    """Kodun cümlesi, istenen dilde, değerleri dile göre biçimlenmiş."""
    dil = dil_sec(dil)
    return SABLONLAR[dil][kod].format(**{ad: _bicimle(ad, deger, dil) for ad, deger in degerler.items()})


def metin(ayrinti: Mapping[str, object], dil: str = "tr") -> str:
    """{"kod": ..., "degerler": {...}} biçimindeki açıklamanın cümlesi."""
    return yaz(str(ayrinti["kod"]), ayrinti.get("degerler") or {}, dil)  # type: ignore[arg-type]
