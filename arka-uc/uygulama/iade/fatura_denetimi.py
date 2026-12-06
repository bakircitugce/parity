"""
Asıl fatura iade için "basit kurala" uyuyor mu? (T-219) — saf (veritabanı, dosya, saat yok).

Basit kural (Tuğçe'nin iş aktarım belgesi, 01.12.2026 + cevapları, 06.12.2026): asıl faturanın her kalemi iade faturasında tek satır
olur; satırın tutarı kalemin KDV hariç tutarı, KDV oranı kalemin oranıdır; oran %0 ise muafiyet kodu 351. Kural yalnız şu faturaya
uygulanır:
- tipi SATIS ya da ISTISNA (Tuğçe'nin iki örnek faturasının tipleri), tevkifatsız, KDV dışında vergisi ve belge düzeyinde indirimi
  olmayan, bütün tutarları belgenin para biriminde yazılmış;
- her kalemi tek KDV satırı ve oranı taşıyan, sıfırdan büyük tutarlı;
- toplamları üç bağımsız yoldan tutan (AGENTS kural 5): kalemlerin toplamı = vergiler hariç toplam · kalemlerin orana göre toplamı =
  belge düzeyindeki KDV matrahları · vergiler hariç toplam + KDV = vergiler dahil toplam;
- dövizliyse kuru faturada yazan ve tek anlamlı olan (alan ile not çelişmiyor, kurun yönü döviz → TRY).
Kurala uymayan her şey ENGELDİR: kalem "elle bakılmalı" olur, portala yazılacaklar ÜRETİLMEZ (yaklaşık değer yok — AGENTS kural 9).
Engel kod + değer taşır; cümlesi ekranın sözlüğündedir (iade.tr.ts / iade.en.ts).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .. import para
from .fatura_xml import KDV, AsilFatura, Kalem

IZINLI_TIPLER = ("SATIS", "ISTISNA")
ULUSAL_PARA_BIRIMI = "TRY"


@dataclass(frozen=True)
class Engel:
    """Basit kuralın uygulanamama nedeni: kod + cümlede geçecek değerler."""

    kod: str
    degerler: dict[str, str] = field(default_factory=dict)

    def disari(self) -> dict[str, object]:
        return {"kod": self.kod, "degerler": dict(self.degerler)}


def kdv_orani(kalem: Kalem) -> Decimal | None:
    """Kalemin KDV oranı; kalemde tek KDV satırı ve o satırda oran yoksa None (oran başka yerden tahmin edilmez)."""
    kdvler = [v for v in kalem.vergiler if v.tur == KDV]
    return kdvler[0].oran if len(kdvler) == 1 else None


def kur_sec(fatura: AsilFatura) -> tuple[str, str, list[Engel]]:
    """Dövizli faturanın kuru: (kur, kaynağı "alan" | "not", engeller). TRY faturada kur yoktur: ("", "", []).
    Alan (CalculationRate) asıl kaynaktır; yönü döviz → TRY değilse ya da notla çelişiyorsa kur SEÇİLMEZ. Alan yoksa nottaki tek değer."""
    if fatura.para_birimi == ULUSAL_PARA_BIRIMI:
        return "", "", []
    alan = fatura.kur_alani if fatura.kur_alani and Decimal(fatura.kur_alani) > 0 else ""
    notlar = [n for n in fatura.kur_notlari if Decimal(n) > 0]
    belirsiz = [Engel("kur_belirsiz", {"alan": alan or "—", "not": ", ".join(notlar) or "—"})]
    if alan:
        yon_dogru = fatura.kur_alani_hedef in ("", ULUSAL_PARA_BIRIMI) and fatura.kur_alani_kaynak in ("", fatura.para_birimi)
        if not yon_dogru or any(Decimal(n) != Decimal(alan) for n in notlar):
            return "", "", belirsiz
        return alan, "alan", []
    if len(notlar) == 1:
        return notlar[0], "not", []
    return "", "", (belirsiz if notlar else [Engel("kur_yok")])


def oran_toplamlari(ciftler: list[tuple[Decimal, Decimal]]) -> dict[Decimal, Decimal]:
    """Oran → tutarların toplamı (iki yoldan — para.topla); sıfır toplamlı oran karşılaştırmaya girmez."""
    oranlar = {oran for oran, _ in ciftler}
    toplamlar = {oran: para.topla(t for o, t in ciftler if o == oran) for oran in oranlar}
    return {oran: toplam for oran, toplam in toplamlar.items() if toplam != 0}


def _toplam_engelleri(fatura: AsilFatura) -> list[Engel]:
    """Toplamların üç bağımsız denetimi; tutmayan her biri ayrı engel (hangisinin tutmadığı ekranda yazar)."""

    def tutmuyor(hangi: str, beklenen: Decimal, bulunan: Decimal) -> Engel:
        return Engel("toplam_tutmuyor", {"hangi": hangi, "beklenen": para.duz_yaz(beklenen), "bulunan": para.duz_yaz(bulunan)})

    engeller: list[Engel] = []
    kalem_toplami = para.topla(k.tutar for k in fatura.kalemler)
    if kalem_toplami != fatura.matrah:
        engeller.append(tutmuyor("kalemler", fatura.matrah, kalem_toplami))
    belge_kdv = [v for v in fatura.vergiler if v.tur == KDV]
    if any(v.oran is None or v.matrah is None for v in belge_kdv):
        engeller.append(Engel("kdv_kirilimi_eksik"))
    else:
        kalemden = oran_toplamlari([(o, k.tutar) for k in fatura.kalemler if (o := kdv_orani(k)) is not None])
        belgeden = oran_toplamlari([(v.oran, v.matrah) for v in belge_kdv])  # type: ignore[misc]
        if kalemden != belgeden:
            engeller.append(tutmuyor("kdv_kirilimi", para.topla(belgeden.values()), para.topla(kalemden.values())))
    kdv_toplami = para.topla(v.tutar for v in belge_kdv)
    if fatura.matrah + kdv_toplami != fatura.kdv_dahil:
        engeller.append(tutmuyor("kdv_dahil", fatura.kdv_dahil, fatura.matrah + kdv_toplami))
    return engeller


def kdv_toplami(fatura: AsilFatura) -> Decimal:
    """Belge düzeyindeki KDV tutarlarının toplamı."""
    return para.topla(v.tutar for v in fatura.vergiler if v.tur == KDV)


def engeller(fatura: AsilFatura) -> list[Engel]:
    """Faturanın basit kurala uymayan yanları; boş liste = kural uygulanabilir."""
    bulunan: list[Engel] = []
    if fatura.tip not in IZINLI_TIPLER:
        bulunan.append(Engel("fatura_tipi", {"tip": fatura.tip or "—"}))
    if fatura.tevkifat_var:
        bulunan.append(Engel("tevkifat"))
    baska = sorted({v.tur or "?" for v in (*fatura.vergiler, *(v for k in fatura.kalemler for v in k.vergiler)) if v.tur != KDV})
    if baska:
        bulunan.append(Engel("baska_vergi", {"vergiler": ", ".join(baska)}))
    if fatura.belge_indirimi_var:
        bulunan.append(Engel("belge_indirimi"))
    if fatura.yabanci_para_birimleri:
        bulunan.append(Engel("para_birimi_karisik", {"paraBirimleri": ", ".join(fatura.yabanci_para_birimleri)}))
    if fatura.satici.kimlik == fatura.alici.kimlik:
        bulunan.append(Engel("taraflar_ayni"))
    if not fatura.kalemler:
        bulunan.append(Engel("kalem_yok"))
    oransiz = [str(k.sira) for k in fatura.kalemler if kdv_orani(k) is None]
    if oransiz:
        bulunan.append(Engel("kalem_kdv_belirsiz", {"kalemler": ", ".join(oransiz)}))
    tutarsiz = [str(k.sira) for k in fatura.kalemler if k.tutar <= 0]
    if tutarsiz:
        bulunan.append(Engel("kalem_tutari_gecersiz", {"kalemler": ", ".join(tutarsiz)}))
    bulunan.extend(_toplam_engelleri(fatura))
    bulunan.extend(kur_sec(fatura)[2])
    return bulunan
