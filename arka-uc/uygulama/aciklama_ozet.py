"""
Günün özetinin cümleleri (T-128) — iki dilde (tr / en).

aciklama.py'nin deseni: özet (mutabakat/gun_ozeti.py) cümle değil KOD ve DEĞER üretir ("sayi.fark", {"sayi": 1}); cümle burada, istenen
dilde kurulur. Tutar ve tarih yazımı aciklama.py'nin yardımcılarından (kopyası yazılmadı): tutar "1.234,56" / "1,234.56" (ekranın
tutarBicimle'siyle aynı yazım: eksi başta "-", iki ondalık), tarih "25.09.2026" / "2026-09-25". Farkın izinin "işlenmemiş olabilir"
sözleri de oradan (aciklama._ISLENMEMIS — ekranın farkın izi sözlüğüyle aynı sözler; eşliği test_fark_izi.py ölçer).
İngilizcede sayılan ad tekil/çoğuldur ("1 account" · "2 accounts"): kalıptaki {s} / {es} sayı 1 değilse "s" / "es" olur; Türkçede sayıdan
sonra ad tekildir, kalıp bunları kullanmaz. Bilinmeyen kod ya da eksik değer açık hatadır (KeyError): yarım cümle kurulmaz.
Ayrı dosyada durur (tek iş: özetin cümleleri; günlük motorun cümleleri aciklama.py'de).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from .aciklama import _ISLENMEMIS, _tarih, _tutar, dil_sec

ACIKLAMA_SINIRI = 30  # bankanın hareket açıklaması özette bu kadar karakterden sonra kesilir (…); tamamı ekranda (farkın izi)

SABLONLAR: dict[str, dict[str, str]] = {
    "tr": {
        "bas": "{tarih} {sirket}: {sayilar}.",
        # baştaki sayılar (" · " ile dizilir); notlu OK: üç tutar eşit ama ekranda rozetin altında küçük not var (T-119)
        "sayi.toplam": "{sayi} hesap",
        "sayi.ok": "{sayi} OK",
        "sayi.ok_notlu": "{sayi} OK ({notlu} tanesinde küçük not)",
        "sayi.fark": "{sayi} fark",
        "sayi.ekstre_yok": "{sayi} ekstre yok",
        "sayi.beklenmez": "{sayi} payroll",  # T-143: ekrandaki etiket ve Tuğçe'nin kendi Excel'i
        "sayi.payroll_tbase_sap": "{sayi} payroll'da T-Base ≠ SAP",  # T-171: incelenecek (ekranın süzgeci)
        "sayi.payroll_bos": "{sayi} payroll'da T-Base / SAP boş",  # T-175: incelenecek
        "sayi.raporda_yok": "{sayi} raporda yok",
        "sayi.yanlis_gun": "{sayi} yanlış gün",
        "sayi.mukerrer_belge": "{sayi} mükerrer belge",
        "sayi.okunamadi": "{sayi} okunamadı",
        "sayi.bakiye_bos": "{sayi} bakiye boş",
        "sayi.para_birimi_farkli": "{sayi} para birimi farklı",
        "sayi.dogrulanamadi": "{sayi} doğrulanamadı",
        "sayi.bilinmeyen": "{sayi} başka sonuç",
        # farklar: hesap başına "banka hesap" adı, para birimi, ekranda gösterilen fark çifti ve tutarı; izi tek hareketse kısa cümle
        "fark_tek": "Fark: {kalemler}.",
        "fark_cok": "Farklar: {kalemler}.",
        "fark_yok": "Fark yok.",
        "kalem": "{hesap} ({para_birimi}), {cift} = {tutar}",
        "kalem_tutarsiz": "{hesap} ({para_birimi})",
        "iz": "muhtemelen {hareket} hareketi, {islenmemis}",
        "cift.bankaSap": "banka − SAP",
        "cift.tbaseSap": "T-Base − SAP",
        "daha": "+{sayi} daha",
        "eksik_yok": "Ekstre gelmeyen hesap yok.",
        "eksik": "Ekstre gelmeyen: {hesaplar}.",
        # T-171: bankayla karşılaştırılamayan satırda T-Base ≠ SAP (ekstre yok, payroll, yanlış gün, okunamadı…) — FARK satırı değildir
        "tbase_sap": "T-Base ≠ SAP (bankayla karşılaştırılamayan): {kalemler}.",
        # T-175: payroll'da T-Base ya da SAP boş — kayıt eksik, incelenecek
        "bos_bakiye": "Payroll'da boş kayıt: {kalemler}.",
        "kalem_bos": "{hesap} ({para_birimi}) {bos} boş",
        "bos.sap": "SAP",
        "bos.tbase": "T-Base",
        "bos.ikisi": "T-Base ve SAP",
        # çalıştırmanın uyarıları
        "okunamayan_dosya": "{sayi} dosya okunamadı.",
        "hesap_okunamadi": "{sayi} hesap çok hesaplı belgede okunamadı.",
        "diger_uyari": "Ayrıca {sayi} uyarı var.",
        # ay sonu günü (T-87): açık hesap = denk olmayan ve istisna olmayan (ay_sonu.acik_hesap_mi)
        "ay_sonu_acik": "Ay sonu: {sayi} açık hesap var, gün kapanamaz.",
        "ay_sonu_tamam": "Ay sonu: açık hesap yok.",
        "ay_sonu_bilinmiyor": "Ay sonu: açık hesap sayısı bilinmiyor, gün kapanamaz.",
        # ay sonu günü işlem mutabakatı (T-107; yalnız ISLEM_MUTABAKATI açıkken): açık vadeli kalem, kontrol edilmeyen liste
        "ay_sonu_islem_acik": "{sayi} açık kalem (vadeli)",
        "ay_sonu_islem_kontrol": "{listeler} kontrol edilmedi",
        "ay_sonu_islem_engel": "İşlem mutabakatı: {engeller}; gün kapanamaz.",
        "ay_sonu_islem_tamam": "İşlem mutabakatı denk.",
        "ay_sonu_islem_bilinmiyor": "İşlem mutabakatının durumu bilinmiyor, gün kapanamaz.",
        "liste.vadeli": "vadeli mevduat",
        "liste.kredi": "kredi",
        "liste.doviz": "döviz",
    },
    "en": {
        "bas": "{tarih} {sirket}: {sayilar}.",
        "sayi.toplam": "{sayi} account{s}",
        "sayi.ok": "{sayi} OK",
        "sayi.ok_notlu": "{sayi} OK ({notlu} with a small note)",
        "sayi.fark": "{sayi} difference{s}",
        "sayi.ekstre_yok": "{sayi} missing statement{s}",
        "sayi.beklenmez": "{sayi} payroll",
        "sayi.payroll_tbase_sap": "{sayi} payroll with T-Base ≠ SAP",
        "sayi.payroll_bos": "{sayi} payroll with T-Base / SAP empty",
        "sayi.raporda_yok": "{sayi} not in report",
        "sayi.yanlis_gun": "{sayi} wrong date",
        "sayi.mukerrer_belge": "{sayi} duplicate document{s}",
        "sayi.okunamadi": "{sayi} unreadable",
        "sayi.bakiye_bos": "{sayi} empty balance{s}",
        "sayi.para_birimi_farkli": "{sayi} currency mismatch{es}",
        "sayi.dogrulanamadi": "{sayi} not verified",
        "sayi.bilinmeyen": "{sayi} other result{s}",
        "fark_tek": "Difference: {kalemler}.",
        "fark_cok": "Differences: {kalemler}.",
        "fark_yok": "No differences.",
        "kalem": "{hesap} ({para_birimi}), {cift} = {tutar}",
        "kalem_tutarsiz": "{hesap} ({para_birimi})",
        "iz": "probably the {hareket} transaction, {islenmemis}",
        "cift.bankaSap": "bank − SAP",
        "cift.tbaseSap": "T-Base − SAP",
        "daha": "+{sayi} more",
        "eksik_yok": "No missing statements.",
        "eksik": "Missing statements: {hesaplar}.",
        "tbase_sap": "T-Base ≠ SAP (not compared with the bank): {kalemler}.",
        "bos_bakiye": "Payroll with an empty record: {kalemler}.",
        "kalem_bos": "{hesap} ({para_birimi}) {bos} empty",
        "bos.sap": "SAP",
        "bos.tbase": "T-Base",
        "bos.ikisi": "T-Base and SAP",
        "okunamayan_dosya": "{sayi} file{s} could not be read.",
        "hesap_okunamadi": "{sayi} account{s} could not be read in a multi-account document.",
        "diger_uyari": "{sayi} other warning{s}.",
        "ay_sonu_acik": "Month end: {sayi} open account{s}, the day cannot be closed.",
        "ay_sonu_tamam": "Month end: no open accounts.",
        "ay_sonu_bilinmiyor": "Month end: the number of open accounts is unknown, the day cannot be closed.",
        "ay_sonu_islem_acik": "{sayi} open item{s} (time deposits)",
        "ay_sonu_islem_kontrol": "{listeler} not checked",
        "ay_sonu_islem_engel": "Transaction reconciliation: {engeller}; the day cannot be closed.",
        "ay_sonu_islem_tamam": "Transaction reconciliation: balanced.",
        "ay_sonu_islem_bilinmiyor": "Transaction reconciliation status is unknown, the day cannot be closed.",
        "liste.vadeli": "time deposits",
        "liste.kredi": "loans",
        "liste.doviz": "FX",
    },
}


def yaz(kod: str, degerler: Mapping[str, object], dil: str = "tr") -> str:
    """Kodun cümlesi `dil`de. Değerler olduğu gibi yerleşir (biçimleme çağıranın: tutar, tarih — aşağıdaki yardımcılar); "sayi" varsa
    İngilizcenin çoğul eki ondan ({s}, {es})."""
    dil = dil_sec(dil)
    sayi = degerler.get("sayi")
    cogul = {"s": "" if sayi == 1 else "s", "es": "" if sayi == 1 else "es"}
    return SABLONLAR[dil][kod].format(**cogul, **degerler)


def tutar(deger: object, dil: str) -> str:
    """Düz metin tutar ("-1234.56") → dilin yazımı ("-1.234,56" / "-1,234.56"); aciklama.py'nin (ve ekranın) kuralı."""
    return _tutar(deger, dil_sec(dil))


def tarih(deger: date | str, dil: str) -> str:
    """Özetin başındaki gün: "25.09.2026" / "2026-09-25"."""
    return _tarih(deger, dil_sec(dil))


def kisa_tarih(deger: date | str, dil: str) -> str:
    """Farkın izindeki hareketin günü: Türkçede yılsız "25.08" (yıl başta yazılı), İngilizcede ISO "2026-08-25" (gg.aa İngilizcede ay.gün sanılır)."""
    gun = deger if isinstance(deger, date) else date.fromisoformat(str(deger))
    return f"{gun:%d.%m}" if dil_sec(dil) == "tr" else gun.isoformat()


def kisalt(metin: str, sinir: int = ACIKLAMA_SINIRI) -> str:
    """Boşlukları teke indirir; `sinir`den uzunsa kesip "…" koyar."""
    duz = " ".join(metin.split())
    return duz if len(duz) <= sinir else duz[: sinir - 1].rstrip() + "…"


def islenmemis(tutmayan: str, dil: str) -> str:
    """Tutmayan tarafa göre "… işlenmemiş olabilir" (aciklama._ISLENMEMIS; ekranın farkın izi sözlüğüyle aynı söz)."""
    return _ISLENMEMIS[dil_sec(dil)][tutmayan]
