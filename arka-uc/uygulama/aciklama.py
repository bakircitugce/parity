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
        # zincir kesik (04.10.2026): önceki ekstre bir önceki iş gününün değil; "çok eski" artık üretilmez, eski kayıtlar için durur
        "sureklilik_zincir_kesik": "zincir kesik: {ilk_eksik_gun} ekstresi yok; önceki ekstre {onceki_tarih} tarihli (arada {eksik_gun_sayisi} iş günü ekstresiz)",
        "sureklilik_cok_eski": "önceki ekstre çok eski ({onceki_tarih}); arada belgesiz iş günü var, eksik belge olabilir",
        "sureklilik_para_birimi": "önceki ekstre ({onceki_tarih}) başka para biriminde ({onceki_para_birimi}); bugünkü {para_birimi}",
        "sureklilik_acilis_yok": "belgede açılış bakiyesi yok",
        "sureklilik_tuttu": "{onceki_tarih} kapanışı {onceki_kapanis} = bugünkü açılış",
        "sureklilik_tutmadi": "{onceki_tarih} kapanışı {onceki_kapanis}, bugünkü açılış {acilis}",
        # T-172 (05.10.2026): arada iş günü yok, takvim günü var ve açılış tutmuyor — denetim yapılamadı; tutarlar ve fark cümlede (sessiz değil)
        "sureklilik_hafta_sonu": ("hafta sonu / tatil arası: {onceki_tarih} kapanışı {onceki_kapanis}, {acilis_tarihi} açılışı {acilis} (aradaki "
                                  "fark {aradaki_fark}); arada iş günü yok, fark o günlerde işlenen hareketlerden olabilir"),
        # A3 (ürün sahibi 04.10): "Yapılamadı — belgede bankanın toplamları yok" yeni başlayana sorun gibi okunuyordu; denetim zorunlu
        # değildir (dogrulama.py: yalnız TUTMADIYSA sayılır) — cümle bunu söyler
        "banka_toplamlari_yok": "bu ekstrede bankanın toplam satırı yok; bu denetim yalnız toplam satırı olan ekstrelerde yapılır (sorun değil, sonucu etkilemez)",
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
        # T-119: zincir doğrulanamadıysa sonuç yine OK; neden tam cümle, "not_*" ekranda OK rozetinin altındaki kısa not
        "ok_dogrulanamadi": "üç kapanış aynı; ekstre zinciri doğrulanamadı: {denetimler}",
        "not_dogrulanamadi": "ekstre zinciri doğrulanamadı: {denetimler}",
        "not_ilk_gun": "ilk gün: önceki ekstre sistemde yok, süreklilik denetlenemedi",
        # zincir kesik (04.10.2026): {denetimler} tek denetimdir, cümlesi "sureklilik_zincir_kesik" ("zincir kesik: …")
        "ok_zincir_kesik": "üç kapanış aynı; ekstre kendi içinde tuttu; {denetimler}",
        "not_zincir_kesik": "{denetimler}",
        # T-172 hafta sonu / tatil arası: {denetimler} tek denetimdir, cümlesi "sureklilik_hafta_sonu"
        "ok_hafta_sonu": "üç kapanış aynı; ekstre kendi içinde tuttu; {denetimler}",
        "not_hafta_sonu": "{denetimler}",
        # P1 (01.11.2026): bankanın bakiyesi günün sonundan önceki bir ana ait (Yapı Kredi gün içi cetveli kendi gününde; Tuğçe 01.11: gelen
        # ekstre yeter) — OK ama notlu, sessiz değil; FARK ve öteki sonuçlarda cümlenin sonuna eklenir (bakiye_ani_gun_ici)
        "ok_anlik": "üç kapanış aynı; ekstre günün sonundan önce düzenlenmiş (bakiye saat {saat} itibarıyla), sonraki hareketler ekstrede yok",
        "not_anlik": "bakiye saat {saat} itibarıyla: ekstre günün sonundan önce düzenlenmiş, sonraki hareketler ekstrede yok",
        "bakiye_ani_gun_ici": "bankanın bakiyesi saat {saat} itibarıyla (ekstre günün sonundan önce düzenlenmiş); sonraki hareketler ekstrede yok",
        # T-118 hareketsiz gün kuralı: bankanın bakiyesi ekstreden değil (her sonuç cümlesinin sonuna eklenir)
        "bakiye_kaynagi_onceki_gun": "banka bakiyesi ekstreden değil: belge hareketsiz ve bakiyesiz, {tarih} gününün kapanışı alındı (hareketsiz gün kuralı)",
        "bakiye_kaynagi_sifir": "banka bakiyesi ekstreden değil: belge hareketsiz ve bakiyesiz, önceki ekstre olmadığından 0 alındı (hareketsiz gün kuralı)",
        "hareketsiz_bakiye_cozulmedi": "belge hareketsiz ve bakiyesiz; bakiye önceki günden alınamadı (hesap bağlanamadı, önceki gün belirsiz ya da para birimi farklı)",
        # T-171 (05.10.2026): bankayla karşılaştırılamayan satırda kayıtlar arasında fark (her sonuç cümlesinin sonuna eklenir)
        "tbase_sap_farkli": "T-Base ile SAP farklı: T-Base − SAP = {tbase_sap}",
        # T-126 farkın izi (mutabakat/fark_izi.py): FARK satırında bankanın hareketlerinden farkı açıklayan hareket; "izler" hareket grupları
        # (tek: adaylar; cift: ikililer), "islenmemis" tutmayan tarafa göre cümle (_ISLENMEMIS). Bulunamayınca açıkça "yok" (uydurma yok)
        "fark_izi_tek": "fark büyük ihtimalle şu hareketten: {izler} — {islenmemis}",
        "fark_izi_cift": "fark büyük ihtimalle şu iki hareketin toplamından: {izler} — {islenmemis}",
        "fark_izi_yok": "farkı açıklayan tek hareket yok ({sayi} hareket tarandı; iki hareketin toplamı da tutmadı)",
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
        "sureklilik_zincir_kesik": "chain broken: no statement for {ilk_eksik_gun}; the previous statement is dated {onceki_tarih} (business days without a statement in between: {eksik_gun_sayisi})",
        "sureklilik_cok_eski": "the previous statement is too old ({onceki_tarih}); a business day in between has no statement, one may be missing",
        "sureklilik_para_birimi": "the previous statement ({onceki_tarih}) is in another currency ({onceki_para_birimi}); today's is {para_birimi}",
        "sureklilik_acilis_yok": "no opening balance in the document",
        "sureklilik_tuttu": "closing of {onceki_tarih} {onceki_kapanis} = today's opening",
        "sureklilik_tutmadi": "closing of {onceki_tarih} is {onceki_kapanis}, today's opening is {acilis}",
        "sureklilik_hafta_sonu": ("weekend / holiday gap: closing of {onceki_tarih} is {onceki_kapanis}, opening of {acilis_tarihi} is {acilis} "
                                  "(difference {aradaki_fark}); no business day in between, the difference may come from movements posted on those days"),
        "banka_toplamlari_yok": "this statement has no bank total line; this check runs only on statements that have one (not a problem, the result is not affected)",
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
        "ok_dogrulanamadi": "all three closings agree; the statement chain could not be verified: {denetimler}",
        "not_dogrulanamadi": "statement chain not verified: {denetimler}",
        "not_ilk_gun": "first day: no earlier statement in the system, continuity not checked",
        "ok_zincir_kesik": "all three closings agree; the statement is consistent in itself; {denetimler}",
        "not_zincir_kesik": "{denetimler}",
        "ok_hafta_sonu": "all three closings agree; the statement is consistent in itself; {denetimler}",
        "not_hafta_sonu": "{denetimler}",
        "ok_anlik": "all three closings agree; the statement was issued before the end of the day (balance as of {saat}), later movements are not in it",
        "not_anlik": "balance as of {saat}: the statement was issued before the end of the day, later movements are not in it",
        "bakiye_ani_gun_ici": "bank balance as of {saat} (statement issued before the end of the day); later movements are not in it",
        "bakiye_kaynagi_onceki_gun": "bank balance not from the statement: the document has no movement and no balance, the closing of {tarih} was taken (no-movement day rule)",
        "bakiye_kaynagi_sifir": "bank balance not from the statement: the document has no movement and no balance, no earlier statement exists, 0 was taken (no-movement day rule)",
        "hareketsiz_bakiye_cozulmedi": "the document has no movement and no balance; the balance could not be taken from the previous day (account not matched, previous day ambiguous or different currency)",
        "tbase_sap_farkli": "T-Base and SAP differ: T-Base − SAP = {tbase_sap}",
        "fark_izi_tek": "the difference most likely comes from this transaction: {izler} — {islenmemis}",
        "fark_izi_cift": "the difference most likely comes from these two transactions together: {izler} — {islenmemis}",
        "fark_izi_yok": "no single transaction explains the difference ({sayi} transactions checked; no pair adds up either)",
        "hucre": "row {satir}, column {sutun}",
    },
}

# T-126: tutmayan tarafa göre "işlenmemiş olabilir" cümlesi — ekranın sözlüğüyle (gun.tr/en.ts gun.sonuc.farkinIzi.islenmemis) aynı;
# eşitliği testler/test_fark_izi.py ölçer. "hepsi"de ayrılan taraf yoktur: hareket yalnız ipucu.
_ISLENMEMIS = {
    "tr": {"banka": "SAP ve T-Base'e işlenmemiş olabilir", "tbase": "T-Base'e işlenmemiş olabilir", "sap": "SAP'a işlenmemiş olabilir",
           "hepsi": "üç taraf da farklı; hareket yalnız ipucu"},
    "en": {"banka": "may not be posted in SAP and T-Base", "tbase": "may not be posted in T-Base", "sap": "may not be posted in SAP",
           "hepsi": "all three sides differ; the transaction is only a hint"},
}
_ADAY = {"tr": "aday", "en": "candidates"}
_IZ_SINIRI = 3  # cümlede en çok üç grup yazılır; adedi parantezde ("… (5 aday)"); tam liste yapısal alanda (sorgular.farkin_izi)
_IZ_ACIKLAMA_SINIRI = 60  # bankanın açıklaması cümlede bu kadar karakterden sonra kesilir (…); tam metin yapısal alanda

_VE = {"tr": " ve ", "en": " and "}
_TARAF = {"tr": {"borc": "borç", "alacak": "alacak"}, "en": {"borc": "debit", "alacak": "credit"}}
_BOS = {"sap": "SAP End", "tbase": "T-Base End"}
_TUTARLAR = {"acilis", "kapanis", "hesaplanan", "onceki_kapanis", "banka_sap", "banka_tbase", "tbase_sap", "banka", "hareketler",
             "aradaki_fark"}  # T-172: hafta sonu arasındaki fark da tutar gibi biçimlenir (yoksa ekranda ham "250.00" yazar)


def dil_sec(dil: str | None) -> str:
    """Desteklenen dil ya da Türkçe."""
    return dil if dil in DILLER else "tr"


def _tutar(deger: object, dil: str) -> str:
    return tutar_yaz(deger if isinstance(deger, Decimal) else Decimal(str(deger)), dil)  # type: ignore[arg-type]


def _tarih(deger: object, dil: str) -> str:
    gun = deger if isinstance(deger, date) else date.fromisoformat(str(deger))
    return f"{gun:%d.%m.%Y}" if dil == "tr" else gun.isoformat()


def _iz_hareketi(hareket: Mapping[str, object], dil: str) -> str:
    """Bir hareketin cümledeki yazımı: "24.09.2026 · -500,00 · EFT masrafı" (tarihsizse tarih yok; açıklama boşsa yok, uzunsa kesilir)."""
    parcalar = [_tarih(hareket["tarih"], dil)] if hareket.get("tarih") else []
    parcalar.append(_tutar(hareket["tutar"], dil))
    aciklama = " ".join(str(hareket.get("aciklama") or "").split())
    if aciklama:
        parcalar.append(aciklama if len(aciklama) <= _IZ_ACIKLAMA_SINIRI else aciklama[: _IZ_ACIKLAMA_SINIRI - 1].rstrip() + "…")
    return " · ".join(parcalar)


def _izler(gruplar: object, dil: str) -> str:
    """Hareket grupları: tek adaylar "; " ile, ikilinin iki hareketi " + " ile; en çok _IZ_SINIRI grup, birden çoksa adet parantezde."""
    liste = list(gruplar)  # type: ignore[call-overload]
    yazi = "; ".join(" + ".join(_iz_hareketi(h, dil) for h in grup) for grup in liste[:_IZ_SINIRI])
    return yazi if len(liste) <= 1 else f"{yazi} ({len(liste)} {_ADAY[dil]})"


def _bicimle(ad: str, deger: object, dil: str) -> str:
    if ad in _TUTARLAR:
        return _tutar(deger, dil)
    if ad == "izler":  # T-126
        return _izler(deger, dil)
    if ad == "islenmemis":
        return _ISLENMEMIS[dil][str(deger)]
    if ad in ("onceki_tarih", "tarih", "ilk_eksik_gun", "acilis_tarihi"):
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
        # Aynı cümleyi veren iki denetim bir kez yazılır (sıra korunur): 🔴 03.10 kabul denemesi — açılışsız belgede hareket ve süreklilik
        # denetimleri ikisi de "belgede açılış bakiyesi yok" diyordu; OK rozetinin altındaki not cümleyi iki kez yazıyordu.
        return "; ".join(dict.fromkeys(metin(d, dil) for d in deger))  # type: ignore[attr-defined]
    if ad == "tutmayanlar":
        return "; ".join(yaz("banka_toplami_satiri", t, dil) for t in deger)  # type: ignore[attr-defined]
    return str(deger)


def yaz(kod: str, degerler: Mapping[str, object], dil: str = "tr") -> str:
    """Kodun cümlesi, istenen dilde, değerleri dile göre biçimlenmiş."""
    dil = dil_sec(dil)
    return SABLONLAR[dil][kod].format(**{ad: _bicimle(ad, deger, dil) for ad, deger in degerler.items()})


def metin(ayrinti: Mapping[str, object], dil: str = "tr") -> str:
    """{"kod": ..., "degerler": {...}[, "ek": {"kod", "degerler"}]} biçimindeki açıklamanın cümlesi; `ek` (T-118: bankanın bakiyesi kuraldan)
    ayraçla sona eklenir — iki dilde de kaybolmaz."""
    cumle = yaz(str(ayrinti["kod"]), ayrinti.get("degerler") or {}, dil)  # type: ignore[arg-type]
    ek = ayrinti.get("ek")
    return f"{cumle} · {metin(ek, dil)}" if isinstance(ek, Mapping) else cumle
