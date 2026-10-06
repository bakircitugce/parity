"""
Günün özeti (T-128, Perşembe vuruşu 3) — karşılaştırma bitince müdüre ya da e-postaya yapıştırılacak TEK PARAGRAF, iki dilde.

Bugün bu paragraf elle yazılıyor; örnek günün (T-09) özeti: "25.09.2026 SIRKET-A: 10 hesap · 3 OK (1 tanesinde küçük not) · 1 fark …
Fark: Örnek Bank A.Ş. H10 (TRY), T-Base − SAP = 0,01. Ekstre gelmeyen: Örnek Bank A.Ş. H3. 1 dosya okunamadı. Ayrıca 1 uyarı var."
Burada yeni bir karar verilmez: ekranın gösterdiği kaynaklar sayılır ve cümleye dökülür. Girdiler (çağıran: ozet_api.py):
  satirlar  — sorgular.sonuc_satirlari çıktısı (GET …/sonuc ile aynı): sonuc, not, istisna, hesap, farklar, tutmayan, farkinIzi
  uyarilar  — çalıştırmanın uyarı listesi (sorgular.calisma_ozeti["uyarilar"]: okunamayan_dosya, hesap_okunamadi, …)
  ay sonu   — ay_sonu.ay_sonu_alanlari (gün gövdesindeki aySonu / aySonuAcikHesap ile aynı kaynak; açık sayısı orada sayılır)
  islem     — ay_sonu_islem.ay_sonu_islem_alanlari (gün gövdesindeki aySonuAcikIslem / aySonuIslemKontrol; işlem mutabakatı kapalıyken boş)
Kurallar:
- Sayılar: toplam, OK (kaçında not var: satırın "not" alanı dolu — T-119), sonra fark, ekstre yok, payroll, öteki sonuçlar motorun
  öncelik sırasıyla (SAYI_SIRASI). Ekstre yok satırı listede ay sonu istisnası işaretli hesabınsa (istisna, T-114) "payroll" (T-143)
  olarak AYRI sayılır — ekrandaki gri rozet; eksik sayılmaz. T-Base ≠ SAP olan payroll (T-171, satırda "tbaseSapFarki") ayrı sayılır
  ("payroll'da T-Base ≠ SAP" — ekranın kırmızı PAYROLL süzgeci; incelenecektir); T-Base ya da SAP'ı boş payroll (T-175, satırda
  "bosBakiye") da ayrı ("payroll'da T-Base / SAP boş"). Bilinmeyen sonuç kodu da sayılır ("başka sonuç"),
  sessizce düşmez.
- Fark: her FARK satırı için banka, hesap, para birimi, ekranda gösterilen fark çifti ve tutarı (gosterilen_fark: arayuz
  gun/sonuclar.ts gosterilenFark ile aynı kural — ayrılan T-Base ise "T-Base − SAP", değilse "banka − SAP"). Farkın izi (T-126) TEK
  hareketse (tek aday) kısa cümle: "muhtemelen 25.08 'HGS …' hareketi, SAP'a işlenmemiş olabilir". İki hareketin toplamı, birden çok aday,
  "yok" ve üç tarafın da farklı olduğu fark (iz orada yalnız ipucu) özete yazılmaz — "muhtemelen" denemez; tamamı ekranda.
  Tekrar eden fark (T-133, ayar TEKRAR_EDEN_FARK açıkken satırda "tekrarEdenFark" — ozet_api ekler): N ≥ 2 ise kalemin sonuna kısa ek
  ("— 12 karşılaştırma günüdür, büyüyor"; öncesi bilinmiyorsa "en az", sınır aşıldıysa "60+"); N = 1'de ve alan yokken ek yok.
- T-Base ≠ SAP (T-171): bankayla karşılaştırılamayan satırda (ekstre yok, payroll, yanlış gün, okunamadı…) sunucu "tbaseSapFarki"
  gönderdiyse farkların ardından ayrı cümle: "T-Base ≠ SAP (bankayla karşılaştırılamayan): Örnek Bank A.Ş. H7 (TRY), T-Base − SAP = 12,00."
  — böyle satır yoksa cümle yok (paragraf bugünkü gibi). 🔴 T-171 öncesi: paragraf "Fark yok." derken payroll'da T-Base ≠ SAP vardı.
  T-175: payroll'da T-Base ya da SAP boşsa ardından "Payroll'da boş kayıt: Örnek Bank A.Ş. H7 (TRY) SAP boş." (yoksa cümle yok).
- Uzun liste kesilir: en çok LISTE_SINIRI ad, kalanı "+N daha" (farklar, T-Base ≠ SAP ve ekstre gelmeyenler).
- Uyarılar: okunamayan dosya, çok hesaplı belgede okunamayan hesap (T-122), ötekilerin toplamı ("ayrıca N uyarı").
- Ay sonu yalnız ay sonu gününde: açık hesap sayısı; bilinmiyorsa (karşılaştırması olmayan gün) "kapanamaz" (fail-closed, ay_sonu.py).
  İşlem mutabakatı açıkken ardından işlem denkliği (T-107): açık vadeli kalem ve kontrol edilmeyen liste → "kapanamaz"; denkse "denk";
  bilinmiyorsa "kapanamaz". 🔴 03.10 birleşim bulgusu: 31.08'de vadeli FARK ve beyansız döviz varken özet yalnız "Ay sonu: açık hesap
  yok." diyordu — gün kapanmıyordu ama paragraf bunu söylemiyordu (müdüre "kapanabilir" izlenimi).
Dönüş: {"metin": paragraf, "parcalar": [{"tur", "metin"}, …]} — metin parçaların aralarına boşluk konarak birleşimidir; "sayilar"
parçası sayıları da taşır ("degerler"). Saf modüldür: veritabanına dokunmaz; aynı girdiyle hep aynı metni verir.
Bildirim altyapısı (T-120 / T-125: e-posta, bildirim) bu fonksiyonu çağıracak: paragraf tek yerde kurulur, ekran ve e-posta aynı
metni söyler. Karışmasın: liste_api.gun_ozeti son günler listesinin satırıdır, rapor/gun_ozet.py Excel'in Özet sayfasıdır.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from ..aciklama import dil_sec
from ..aciklama_ozet import islenmemis, kisa_tarih, kisalt, tarih, tutar, yaz
from ..aciklama_tekrar_fark import ozet_eki
from .sorgular import payroll_hesabi_mi, payroll_mu

LISTE_SINIRI = 5  # özette en çok bu kadar hesap adı; kalanı "+N daha"
SAYI_SIRASI = ("fark", "payroll_tbase_sap", "payroll_bos", "ekstre_yok", "beklenmez", "raporda_yok", "yanlis_gun", "mukerrer_belge", "okunamadi",
               "bakiye_bos", "para_birimi_farkli", "dogrulanamadi")  # OK'tan sonra; DOĞRULANAMADI yalnız eski kayıtlarda (T-119)
_IZ_TARAFLARI = ("banka", "sap", "tbase")  # "hepsi"de iz yalnız ipucu: özete yazılmaz

Satir = Mapping[str, Any]


def sayilar(satirlar: Sequence[Satir]) -> dict[str, int]:
    """Sonuç türüne göre sayılar: "toplam", "ok", "notlu" (notu dolu OK), SAYI_SIRASI'ndaki türler ve "bilinmeyen". Ekstre yok + istisna
    → "beklenmez" (ekstre yok sayılmaz); T-Base ≠ SAP ise "payroll_tbase_sap" (T-171), T-Base ya da SAP boşsa "payroll_bos" (T-175)."""
    say: Counter[str] = Counter()
    for s in satirlar:
        kod = str(s.get("sonuc"))
        bos = bool(s.get("bosBakiye"))  # T-175: payroll'da T-Base ya da SAP boş (sunucu satıra yazar)
        if payroll_mu(kod, s.get("istisna"), tbase_sap_ayri=bool(s.get("tbaseSapFarki")), bakiye_bos=bos):  # T-147: kural tek yerde
            kod = "beklenmez"
        elif payroll_hesabi_mi(kod, s.get("istisna")):  # T-171 / T-175: kayıtları tutmayan payroll — ekranın kırmızı PAYROLL süzgeci
            kod = "payroll_bos" if bos else "payroll_tbase_sap"
        say[kod if kod == "ok" or kod in SAYI_SIRASI else "bilinmeyen"] += 1
    notlu = sum(1 for s in satirlar if s.get("sonuc") == "ok" and s.get("not"))
    return {"toplam": len(satirlar), "ok": say["ok"], "notlu": notlu, **{k: say[k] for k in (*SAYI_SIRASI, "bilinmeyen")}}


def gosterilen_fark(satir: Satir) -> tuple[str, str | None]:
    """FARK satırında ekranın gösterdiği fark çifti ve değeri (arayuz gun/sonuclar.ts gosterilenFark): ayrılan T-Base ise tbaseSap,
    değilse bankaSap."""
    cift = "tbaseSap" if satir.get("tutmayan") == "tbase" else "bankaSap"
    return cift, (satir.get("farklar") or {}).get(cift)


def hesap_adi(satir: Satir) -> str:
    """Özetteki hesap adı: "<banka> <hesap>" ("Örnek Bank A.Ş. H10"); boş parça yazılmaz."""
    hesap = satir.get("hesap") or {}
    return " ".join(p for p in (str(hesap.get("banka") or ""), str(hesap.get("ad") or hesap.get("iban") or "")) if p)


def _kesik(adlar: list[str], ayrac: str, dil: str) -> str:
    """En çok LISTE_SINIRI ad; kalanı "+N daha"."""
    gorunen = ayrac.join(adlar[:LISTE_SINIRI])
    kalan = len(adlar) - LISTE_SINIRI
    return f"{gorunen} ({yaz('daha', {'sayi': kalan}, dil)})" if kalan > 0 else gorunen


def iz_cumlesi(satir: Satir, dil: str) -> str | None:
    """Farkın izi (T-126) tek hareketse kısa cümle; değilse None. Hareketin adı: tarih + açıklama (kısaltılmış); ikisi de yoksa tutarı."""
    iz, taraf = satir.get("farkinIzi"), satir.get("tutmayan")
    if not isinstance(iz, Mapping) or iz.get("durum") != "tek" or taraf not in _IZ_TARAFLARI:
        return None
    gruplar = iz.get("hareketler") or []
    if len(gruplar) != 1 or len(gruplar[0]) != 1:
        return None  # birden çok aday: hangisi olduğu söylenemez
    hareket = gruplar[0][0]
    aciklama = kisalt(str(hareket.get("aciklama") or ""))
    parcalar = [kisa_tarih(hareket["tarih"], dil)] if hareket.get("tarih") else []
    parcalar += [f"'{aciklama}'"] if aciklama else []
    adi = " ".join(parcalar) or tutar(hareket["tutar"], dil)
    return yaz("iz", {"hareket": adi, "islenmemis": islenmemis(str(taraf), dil)}, dil)


def tekrar_eki(satir: Satir, dil: str) -> str | None:
    """Tekrar eden fark (T-133): satırda "tekrarEdenFark" varsa (ayar TEKRAR_EDEN_FARK açıkken ozet_api ekler) ve N ≥ 2 ise kısa ek
    ("12 karşılaştırma günüdür, büyüyor"); değilse None — alan yokken özet bugünküyle birebir aynı."""
    alan = satir.get("tekrarEdenFark")
    return ozet_eki(alan, dil) if isinstance(alan, Mapping) else None


def fark_kalemi(satir: Satir, dil: str) -> str:
    """Bir FARK satırı: "Örnek Bank A.Ş. H10 (TRY), T-Base − SAP = 0,01" + izi varsa " — muhtemelen …" + tekrar ediyorsa (T-133, N ≥ 2)
    sonda " — 12 karşılaştırma günüdür, büyüyor"."""
    pb = str((satir.get("hesap") or {}).get("paraBirimi") or "")
    cift, deger = gosterilen_fark(satir)
    degerler = {"hesap": hesap_adi(satir), "para_birimi": pb}
    kalem = (yaz("kalem", degerler | {"cift": yaz(f"cift.{cift}", {}, dil), "tutar": tutar(deger, dil)}, dil) if deger is not None
             else yaz("kalem_tutarsiz", degerler, dil))
    ekler = [e for e in (iz_cumlesi(satir, dil), tekrar_eki(satir, dil)) if e]
    return " — ".join([kalem, *ekler])


def _parca(tur: str, metin: str, **ek: object) -> dict[str, object]:
    return {"tur": tur, "metin": metin, **ek}


def _bas(gun: date, sirket: str, say: Mapping[str, int], dil: str) -> dict[str, object]:
    ok = yaz("sayi.ok_notlu", {"sayi": say["ok"], "notlu": say["notlu"]}, dil) if say["notlu"] else yaz("sayi.ok", {"sayi": say["ok"]}, dil)
    dizi = [yaz("sayi.toplam", {"sayi": say["toplam"]}, dil), ok]
    dizi += [yaz(f"sayi.{kod}", {"sayi": say[kod]}, dil) for kod in (*SAYI_SIRASI, "bilinmeyen") if say[kod]]
    metin = yaz("bas", {"tarih": tarih(gun, dil), "sirket": sirket, "sayilar": " · ".join(dizi)}, dil)
    return _parca("sayilar", metin, degerler=dict(say))


def _farklar(satirlar: Sequence[Satir], dil: str) -> dict[str, object]:
    kalemler = [fark_kalemi(s, dil) for s in satirlar if s.get("sonuc") == "fark"]
    if not kalemler:
        return _parca("farklar", yaz("fark_yok", {}, dil))
    return _parca("farklar", yaz("fark_tek" if len(kalemler) == 1 else "fark_cok", {"kalemler": _kesik(kalemler, "; ", dil)}, dil))


def _tbase_sap(satirlar: Sequence[Satir], dil: str) -> list[dict[str, object]]:
    """T-171: bankayla karşılaştırılamayan satırda T-Base ≠ SAP (satırda "tbaseSapFarki"); yoksa parça yok — paragraf bugünkü gibi."""
    kalemler = [yaz("kalem", {"hesap": hesap_adi(s), "para_birimi": str((s.get("hesap") or {}).get("paraBirimi") or ""),
                              "cift": yaz("cift.tbaseSap", {}, dil), "tutar": tutar(s["tbaseSapFarki"], dil)}, dil)
                for s in satirlar if s.get("tbaseSapFarki") is not None and s.get("sonuc") not in ("ok", "fark")]
    return [_parca("tbase_sap", yaz("tbase_sap", {"kalemler": _kesik(kalemler, "; ", dil)}, dil))] if kalemler else []


def _bos_bakiye(satirlar: Sequence[Satir], dil: str) -> list[dict[str, object]]:
    """T-175: payroll'da T-Base ya da SAP boş (satırda "bosBakiye"); yoksa parça yok — paragraf bugünkü gibi."""
    kalemler = [yaz("kalem_bos", {"hesap": hesap_adi(s), "para_birimi": str((s.get("hesap") or {}).get("paraBirimi") or ""),
                                  "bos": yaz("bos.ikisi" if len(s["bosBakiye"]) > 1 else f"bos.{s['bosBakiye'][0]}", {}, dil)}, dil)
                for s in satirlar if s.get("bosBakiye")]
    return [_parca("bos_bakiye", yaz("bos_bakiye", {"kalemler": _kesik(kalemler, "; ", dil)}, dil))] if kalemler else []


def _eksikler(satirlar: Sequence[Satir], dil: str) -> dict[str, object]:
    adlar = [hesap_adi(s) for s in satirlar if s.get("sonuc") == "ekstre_yok" and not s.get("istisna")]
    if not adlar:
        return _parca("ekstre_yok", yaz("eksik_yok", {}, dil))
    return _parca("ekstre_yok", yaz("eksik", {"hesaplar": _kesik(adlar, ", ", dil)}, dil))


def _uyarilar(uyarilar: Sequence[Mapping[str, object]], dil: str) -> list[dict[str, object]]:
    tur = Counter(str(u.get("tur")) for u in uyarilar)
    okunamayan, hesap, diger = tur.pop("okunamayan_dosya", 0), tur.pop("hesap_okunamadi", 0), sum(tur.values())
    return [_parca(kod, yaz(kod, {"sayi": sayi}, dil)) for kod, sayi in
            (("okunamayan_dosya", okunamayan), ("hesap_okunamadi", hesap), ("diger_uyari", diger)) if sayi]


def _ay_sonu(ay_sonu: bool, acik_hesap: int | None, dil: str) -> list[dict[str, object]]:
    if not ay_sonu:
        return []
    if acik_hesap is None:
        return [_parca("ay_sonu", yaz("ay_sonu_bilinmiyor", {}, dil))]
    return [_parca("ay_sonu", yaz("ay_sonu_acik", {"sayi": acik_hesap}, dil) if acik_hesap else yaz("ay_sonu_tamam", {}, dil))]


def _ay_sonu_islem(islem: Mapping[str, object] | None, dil: str) -> list[dict[str, object]]:
    """Ay sonu gününün işlem mutabakatı cümlesi (T-107). `islem` boşsa (işlem mutabakatı kapalı) cümle yok: bugünkü özet aynen. Sayı
    bilinmiyorsa (kapanışta bakılan bir günün karşılaştırması yok) "kapanamaz" — kuralın kendisi gibi fail-closed
    (ay_sonu_islem.ay_sonu_islem_kapanisini_denetle). Açık kalem ve kontrol edilmeyen liste birlikte söylenir (409 yalnız ilkini söyler)."""
    if not islem:
        return []
    acik, kontrol = islem.get("aySonuAcikIslem"), islem.get("aySonuIslemKontrol")
    if acik is None or kontrol is None:
        return [_parca("ay_sonu_islem", yaz("ay_sonu_islem_bilinmiyor", {}, dil))]
    engeller = [yaz("ay_sonu_islem_acik", {"sayi": acik}, dil)] if acik else []
    if kontrol:
        listeler = ", ".join(yaz(f"liste.{liste}", {}, dil) for liste in kontrol)  # type: ignore[attr-defined]
        engeller.append(yaz("ay_sonu_islem_kontrol", {"listeler": listeler}, dil))
    if not engeller:
        return [_parca("ay_sonu_islem", yaz("ay_sonu_islem_tamam", {}, dil))]
    return [_parca("ay_sonu_islem", yaz("ay_sonu_islem_engel", {"engeller": "; ".join(engeller)}, dil))]


def ozet_metni(gun: date, sirket: str, satirlar: Sequence[Satir], uyarilar: Sequence[Mapping[str, object]] = (), *,
               ay_sonu: bool = False, acik_hesap: int | None = None, islem: Mapping[str, object] | None = None,
               dil: str = "tr") -> dict[str, object]:
    """Günün tek paragraflık özeti `dil`de: {"metin": str, "parcalar": [{"tur", "metin"}, …]} (dosya başındaki kurallar).
    `gun`, `sirket`: özetin başı ("25.09.2026 SIRKET-A: …"); `ay_sonu` / `acik_hesap`: gün gövdesinin aySonu / aySonuAcikHesap'ı;
    `islem`: gün gövdesinin T-107 alanları (aySonuAcikIslem / aySonuIslemKontrol; işlem mutabakatı kapalıyken boş)."""
    dil = dil_sec(dil)
    tbase_sap, bos_bakiye = _tbase_sap(satirlar, dil), _bos_bakiye(satirlar, dil)
    # T-171 incelemesi: FARK satırı yokken T-Base ≠ SAP (T-175: ya da boş kayıt) cümlesi varsa "Fark yok." yazılmaz (müdür ilk onu okuyup
    # fark yok sanmasın)
    farklar = [] if (tbase_sap or bos_bakiye) and not any(s.get("sonuc") == "fark" for s in satirlar) else [_farklar(satirlar, dil)]
    parcalar = [_bas(gun, sirket, sayilar(satirlar), dil), *farklar, *tbase_sap, *bos_bakiye, _eksikler(satirlar, dil),
                *_uyarilar(uyarilar, dil),
                *_ay_sonu(ay_sonu, acik_hesap, dil), *(_ay_sonu_islem(islem, dil) if ay_sonu else [])]
    return {"metin": " ".join(str(p["metin"]) for p in parcalar), "parcalar": parcalar}
