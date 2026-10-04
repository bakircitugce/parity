"""
Tekrar eden farkın cümleleri (T-133) — iki dilde (tr / en): sonuç satırındaki "tekrarEdenFark.metin" (ekranın ayrıntı panelindeki tam
cümle; ekran tablodaki kısa satırı kendi sözlüğünden kurar) ve sabah özetinin fark kalemine eklenen kısa ek (gun_ozeti.fark_kalemi;
yalnız N ≥ 2).

aciklama.py'nin deseni: hesap (mutabakat/tekrar_eden_fark.py) cümle değil KOD ve DEĞER üretir; cümle burada, istenen dilde kurulur.
Tutar ve tarih yazımı aciklama.py'nin yardımcılarından (kopyası yazılmadı): "-6,00" / "-6.00", "02.11.2026" / "2026-11-02".
Birim "karşılaştırma günü": sayım zincir günüdür (takvim.ardisik_is_gunleri) ve zincire hafta sonuna düşen, karşılaştırılmış ay sonu günü
de girer (T-105) — "iş günü" demek yanlış olurdu. Pano'nun açık kalem yaşı ve ay sonu kartının açık süresi de bu birimle yazılır.
Yönün kısa adları (YON_KISA: özetin eki) ekranın sözlüğüyle (arayuz src/i18n/tekrarFark.tr/en.ts → tekrarFark.yon) aynıdır; eşliği
testler/test_tekrar_eden_fark.py ölçer. Bilinmeyen kod ya da eksik değer açık hatadır (KeyError): yarım cümle kurulmaz.
"""

from __future__ import annotations

from collections.abc import Mapping

from .aciklama import _tarih, _tutar, dil_sec
from .mutabakat.tekrar_eden_fark import TekrarEdenFark

SABLONLAR: dict[str, dict[str, str]] = {
    "tr": {
        # N ≥ 2: kaç gündür, yön, ilk ve son günün farkı ("seyir")
        "surekli": "Bu fark {gun} karşılaştırma günüdür var ve {yon} ({seyir}).",
        "en_az": "Bu fark en az {gun} karşılaştırma günüdür var ve {yon} ({seyir}). Öncesi bilinmiyor: {neden}.",
        "sinir": "Bu fark {gun} karşılaştırma gününden uzun süredir var ve {yon} ({seyir}).",
        "seyir": "{ilk_tarih}: {ilk_fark} → {bugun_tarih}: {bugun_fark}",
        # N = 1: önceki gün OK ise yeni; değilse ne zaman başladığı bilinmiyor
        "yeni": "Yeni fark: önceki karşılaştırma gününde ({onceki_tarih}) hesap OK idi.",
        "tek_bilinmiyor": "Bu farkın ne zaman başladığı bilinmiyor: {neden}.",
        # sayımın neden durduğu (öncesi bilinmiyorsa)
        "neden.karsilastirilmamis": "{onceki_tarih} karşılaştırılmamış",
        "neden.hesap": "{onceki_tarih} günü bu hesap karşılaştırılamadı",
        "yon.buyuyor": "büyüyor",
        "yon.ayni": "aynı kalıyor",
        "yon.kuculuyor": "küçülüyor",
        "yon.degisiyor": "değişiyor",
        # sabah özetinin fark kalemine kısa ek ("… — 12 karşılaştırma günüdür, büyüyor"); yalnız N ≥ 2
        "ozet": "{gun} karşılaştırma günüdür, {yon}",
        "ozet_en_az": "en az {gun} karşılaştırma günüdür, {yon}",
        "ozet_sinir": "{gun}+ karşılaştırma günüdür, {yon}",
    },
    "en": {
        "surekli": "This difference has existed for {gun} comparison days and {yon} ({seyir}).",
        "en_az": "This difference has existed for at least {gun} comparison days and {yon} ({seyir}). Earlier days are unknown: {neden}.",
        "sinir": "This difference has existed for more than {gun} comparison days and {yon} ({seyir}).",
        "seyir": "{ilk_tarih}: {ilk_fark} → {bugun_tarih}: {bugun_fark}",
        "yeni": "New difference: the account was OK on the previous comparison day ({onceki_tarih}).",
        "tek_bilinmiyor": "It is not known when this difference started: {neden}.",
        "neden.karsilastirilmamis": "{onceki_tarih} was not compared",
        "neden.hesap": "this account could not be compared on {onceki_tarih}",
        "yon.buyuyor": "is growing",
        "yon.ayni": "has stayed the same",
        "yon.kuculuyor": "is shrinking",
        "yon.degisiyor": "keeps changing",
        "ozet": "for {gun} comparison days, {yon}",
        "ozet_en_az": "for at least {gun} comparison days, {yon}",
        "ozet_sinir": "for {gun}+ comparison days, {yon}",
    },
}

# Yönün kısa adı: özetin ekinde ve ekranın tablosundaki kısa satırda (arayuz tekrarFark.yon) aynı söz
YON_KISA: dict[str, dict[str, str]] = {
    "tr": {"buyuyor": "büyüyor", "ayni": "aynı", "kuculuyor": "küçülüyor", "degisiyor": "değişiyor"},
    "en": {"buyuyor": "growing", "ayni": "unchanged", "kuculuyor": "shrinking", "degisiyor": "changing"},
}


def _yaz(kod: str, dil: str, **degerler: object) -> str:
    return SABLONLAR[dil][kod].format(**degerler)


def metin(sonuc: TekrarEdenFark, dil: str = "tr") -> str:
    """Sonuç satırının tam cümlesi `dil`de (ekranın ayrıntı paneli)."""
    dil = dil_sec(dil)
    neden = (_yaz(f"neden.{sonuc.durma}", dil, onceki_tarih=_tarih(sonuc.onceki_tarih, dil)) if sonuc.oncesi_bilinmiyor else "")
    if sonuc.gun == 1:
        if sonuc.oncesi_bilinmiyor:
            return _yaz("tek_bilinmiyor", dil, neden=neden)
        return _yaz("yeni", dil, onceki_tarih=_tarih(sonuc.onceki_tarih, dil))
    seyir = _yaz("seyir", dil, ilk_tarih=_tarih(sonuc.ilk_tarih, dil), ilk_fark=_tutar(sonuc.ilk_fark, dil),
                 bugun_tarih=_tarih(sonuc.bugun_tarih, dil), bugun_fark=_tutar(sonuc.bugun_fark, dil))
    kod = "sinir" if sonuc.sinir_asildi else "en_az" if sonuc.oncesi_bilinmiyor else "surekli"
    return _yaz(kod, dil, gun=sonuc.gun, yon=_yaz(f"yon.{sonuc.yon}", dil), seyir=seyir, neden=neden)


def ozet_eki(alan: Mapping[str, object], dil: str = "tr") -> str | None:
    """Sabah özetinin fark kalemine kısa ek, sonuç satırının "tekrarEdenFark" alanından (gövdedeki biçim): yalnız N ≥ 2; değilse None."""
    dil = dil_sec(dil)
    gun = int(alan["gun"])  # type: ignore[call-overload]
    if gun < 2:
        return None
    kod = "ozet_sinir" if alan.get("sinirAsildi") else "ozet_en_az" if alan.get("oncesiBilinmiyor") else "ozet"
    return _yaz(kod, dil, gun=gun, yon=YON_KISA[dil][str(alan["yon"])])
