"""
Takvim hücresinin rengi (T-127, Perşembe vuruşu 2) — ay sayfasında her mutabakat günü tek bakışta: YEŞİL karşılaştırıldı ve açık hesap
yok · KIRMIZI karşılaştırıldı, açık hesap var · GRİ karşılaştırılmadı ya da veri yok. Karar sunucuda, TEK yerde (renk_karari); ekran
yalnız çizer, saymaz. Ay gövdesine yalnız TOPLU_YUKLEME açıkken girer (ay_api.py); kapalıyken gövde bugünkü gibi.

- "Açık hesap" ay sonu kuralının tanımıdır (ay_sonu.acik_hesap_mi: denk olmayan VE istisna olmayan; T-114 istisnaları: listede işaretli
  hesap — payroll, ekranda "PAYROLL" — ve sıfır bakiyeli hesap). Takvim başka bir tanım yazmaz: ay sonu gününün hücresi ile
  ay sonu kartı aynı şeyi söylesin (kart "açık hesap yok" derken hücre kırmızı olmasın). Notlu OK (T-119) OK'tir: yeşil.
- Sayım günün GEÇERLİ çalıştırmasının satırlarından (ay_sonu.acik_hesap_sayisi). Kapanmış gün geçerli çalıştırmasıyla kapanır: rengi
  o çalıştırmadan (kapanış ekranda ayrıca "Kapandı" rozetiyle görünür).
- Geçerli çalıştırma yoksa renk gri ve nedeni: dosya_yok (günde hiç dosya yok) · tbase_yok (günün dosyalarından hiçbiri T-Base raporu
  olarak tanınmadı — tür yüklemede içerikten bulunur, dosya_turu.py: okuyucuların kendi tanıma kuralı) · karsilastirilmadi (rapor var
  ama geçerli karşılaştırma yok: henüz çalıştırılmadı, dosyalar sonradan değişti, geri gönderildi ya da çalıştırma hata verdi).
  🔴 Tuğçe 03.10: gerçek 18.06 klasöründe T-Base raporu yoktu ("gerçekten unutmuşuz"); Parity raporu olmayan günü açıkça göstermeli.
  Toplu koşu o günü 409 rapor_yok ile satırında söyler; takvim de günü "T-Base raporu yok" diye gösterir — koşu bittikten sonra da.
  Kesin karar çalıştırmanındır (kapsam.py rapor_yok, tarihe bakar): klasörde BAŞKA güne ait bir T-Base raporu dursa takvim
  "karşılaştırılmadı" der (rapor türü var), çalıştırma yine rapor_yok verir; ikisi de gri, ikisi de sessiz değil.
- Mutabakat günü olmayan gün (hafta sonu / tatil, ay sonu değil): üç alan da None (BOS_ALANLAR; ay_api öteki alanları da nötr verir).
- T-174 / T-175 (06.10, ürün sahibi "önerdiğin gibi"): kayıtları tutmayan payroll (T-Base ≠ SAP ya da biri boş) ay sonu tanımında da
  AÇIKTIR (acik_hesap_mi): o günün hücresi kırmızı, sayıya girer — gün ekranının incelenecek sayısıyla çelişmez (önceden hücre yeşil
  "Açık hesap yok" derken altındaki sayı "1 incelenecek" diyebiliyordu).
"""

from __future__ import annotations

from collections.abc import Mapping

import psycopg

from .ay_sonu import acik_hesap_sayisi
from .gun import Gun

RENKLER = ("yesil", "kirmizi", "gri")
NEDENLER = ("denk", "acik_hesap", "dosya_yok", "tbase_yok", "karsilastirilmadi")
BOS_ALANLAR: dict[str, object] = {"renk": None, "renkNedeni": None, "acikHesap": None}

def renk_karari(acik_hesap: int | None, dosya_sayisi: int, tbase_var: bool) -> tuple[str, str]:
    """Saf karar: (renk, neden). `acik_hesap`: geçerli çalıştırmanın açık hesap sayısı, None = geçerli çalıştırma yok. Sıra: çalıştırma
    varsa yalnız açık hesap belirler (dosya ve rapor sorulmaz); yoksa dosya yok → rapor yok → karşılaştırılmadı."""
    if acik_hesap is not None:
        return ("kirmizi", "acik_hesap") if acik_hesap > 0 else ("yesil", "denk")
    if dosya_sayisi <= 0:
        return "gri", "dosya_yok"
    return ("gri", "karsilastirilmadi") if tbase_var else ("gri", "tbase_yok")


def takvim_alanlari(bag: psycopg.Connection, gun: Gun, ozet: Mapping[str, object]) -> dict[str, object]:
    """Ay öğesine eklenen üç alan: renk, renkNedeni, acikHesap (geçerli çalıştırma yoksa None). `ozet`: liste_api.gun_ozeti satırı
    (calisma, dosyaSayisi, tbaseVar) — ay öğesi zaten onunla kuruluyor; çalıştırma, dosya sayısı ve T-Base raporu ikinci kez
    sorgulanmaz (günün durumu da aynı tbaseVar'dan: ay_api.gun_durumu_kodu — takvimin rengi ile yazısı ayrışmasın)."""
    calisma = ozet["calisma"]
    acik = acik_hesap_sayisi(bag, int(calisma["id"])) if calisma else None  # type: ignore[index]
    dosya = int(ozet["dosyaSayisi"])  # type: ignore[call-overload]
    tbase = acik is None and bool(ozet["tbaseVar"])
    renk, neden = renk_karari(acik, dosya, tbase)
    return {"renk": renk, "renkNedeni": neden, "acikHesap": acik}
