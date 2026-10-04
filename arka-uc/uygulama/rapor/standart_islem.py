"""
Standart Excel'in (T-116) işlem sayfalarının hücreleri — "Investment (Vadeli)" satırları ve Investment / FX'teki kontrol formülleri,
Tuğçe'nin dosyasındaki gibi (T-129: 05.08 ve Eylül'ün bütün dosyalarıyla kıyas).

- Investment: T-Base vadeli listesi (işlem mutabakatı açıkken) Tuğçe'nin sütunlarında; T-Base'in yazımıyla (TL, dörtlü boşluklu IBAN,
  tarih gg/aa/yyyy metin). Active (F) SAYI hücresi — Tuğçe'nin yapıştırdığı dökümde 0 sayıdır; "0" yazısı boşa düşmez. KONTROL (T)
  T-Base'in Net Gain'i. Attachment (AB) yazılmaz: Tuğçe'nin dosyalarında hep boş.
- Kontrol formülleri Tuğçe'nin şablonunda veri olmasa da durur: Investment W =+M+P−Q, X =+PROPER(U=W), Y =+ROUND(W−M,2),
  Z =+PROPER(T=Y) 6–14. satırlarda; FX AB =+Q+U 6–11. satırlarda. Veri daha uzunsa formül son veri satırına kadar iner (Tuğçe 30.09'da
  FX'in 8 satırında AB6:AB13). Biçim örnek satırdan (Tuğçe'nin W7:Z14 / AB7:AB11 biçimi 6. satırınkiyle aynı).
- Investment'ın koşullu biçimi Tuğçe'nin aralıklarında kalır (X6:X22, Z6:Z14); veri daha uzunsa uzar.
"""

from __future__ import annotations

from copy import copy
from datetime import datetime

from openpyxl.worksheet.worksheet import Worksheet

from .standart_ortak import DOVIZ, ILK_SATIR, VADELI, iban_bosluklu, kosullu_bicimi_uzat, ornek_bicimi_kopyala, sayi, tbase_para_birimi
from .veri import RaporVerisi

VADELI_SUTUNLAR = range(6, 29)  # F..AB
# sayfa → (şablonun son formül satırı, {sütun: formül}); {r} satır numarası
KONTROL_FORMULLERI = {
    VADELI: (14, {23: "=+M{r}+P{r}-Q{r}", 24: "=+PROPER(U{r}=W{r})", 25: "=+ROUND(W{r}-M{r},2)", 26: "=+PROPER(T{r}=Y{r})"}),
    DOVIZ: (11, {28: "=+Q{r}+U{r}"}),
}
VADELI_KOSULLU = (("X6:X22", "X", 22), ("Z6:Z14", "Z", 14))  # Tuğçe'nin Investment koşullu biçimi: (şablondaki aralık, sütun, son satır)


def yazi(deger: object) -> object:
    """T-Base'in yazısı olduğu gibi; yoksa boş hücre."""
    return None if deger in (None, "") else deger


def aktif(deger: object) -> object:
    """Active: tam sayı yazısı sayıya çevrilir ("0" → 0; Tuğçe'nin dosyasında sayı hücresi); başka bir yazı olduğu gibi kalır."""
    metin = "" if deger is None else str(deger).strip()
    return int(metin) if metin.isascii() and metin.isdigit() else yazi(deger)


def tarih_yazisi(deger: object) -> object:
    """T-Base dışa aktarımındaki yazım: gg/aa/yyyy metin."""
    if deger in (None, ""):
        return None
    metin = str(deger)
    try:
        return datetime.fromisoformat(metin).strftime("%d/%m/%Y")
    except ValueError:
        return metin


def vadeli_listesi(veri: RaporVerisi) -> tuple[list[dict[str, object]], str]:
    """İşlem mutabakatının vadeli satırları ve listenin dosya adı (yoksa "—"); kapalıyken boş liste."""
    vadeli = ((veri.islemler or {}).get("vadeli") or {}) if veri.islemler else {}
    return list(vadeli.get("satirlar") or []), str((vadeli.get("dosya") or {}).get("ad") or "—")  # type: ignore[union-attr]


def kontrol_formulleri(ws: Worksheet, son_veri: int) -> int:
    """Sayfanın (Investment ya da FX) kontrol formüllerini 6. satırdan şablonun son formül satırına — veri daha uzunsa son veri
    satırına — yazar; biçim örnek satırdan. Son formül satırını döner."""
    son_sablon, formuller = KONTROL_FORMULLERI[ws.title]
    son = max(son_sablon, son_veri)
    for satir in range(ILK_SATIR, son + 1):
        for sutun, formul in formuller.items():
            hucre = ws.cell(row=satir, column=sutun, value=formul.format(r=satir))
            if satir != ILK_SATIR:
                hucre._style = copy(ws.cell(row=ILK_SATIR, column=sutun)._style)  # noqa: SLF001
    return son


def vadeli_sayfasi(ws: Worksheet, veri: RaporVerisi) -> int:
    """Investment satırlarını ve kontrol formüllerini yazar; tablonun son satırını döner (kontrol satırları dahil: en az 14)."""
    satirlar, _ = vadeli_listesi(veri)
    satir = ILK_SATIR - 1
    for s in satirlar:
        satir += 1
        hesap = s.get("hesap") or {}
        ornek_bicimi_kopyala(ws, satir, VADELI_SUTUNLAR)
        degerler = {
            6: aktif(s.get("aktif")), 7: s.get("banka"), 8: iban_bosluklu(str(hesap.get("iban") or s.get("iban") or "")) or None,
            9: tbase_para_birimi(str(s.get("paraBirimi") or "")), 10: yazi(s.get("tur")), 11: tarih_yazisi(s.get("islemTarihi")),
            12: tarih_yazisi(s.get("valorTarihi")), 13: sayi(s.get("anapara")), 14: tarih_yazisi(s.get("vadeTarihi")),
            15: sayi(s.get("faizOrani")), 16: sayi(s.get("faiz")), 17: sayi(s.get("stopaj")), 18: sayi(s.get("digerVergi")),
            19: sayi(s.get("fon")), 20: sayi(s.get("netKazanc")), 21: sayi(s.get("donusTutari")),
        }  # AB (Attachment) yazılmaz: Tuğçe'nin dosyalarında hep boş
        for sutun, deger in degerler.items():
            ws.cell(row=satir, column=sutun, value=deger)
    son = kontrol_formulleri(ws, max(satir, ILK_SATIR))
    for eski, harf, son_sablon in VADELI_KOSULLU:
        kosullu_bicimi_uzat(ws, eski, f"{harf}{ILK_SATIR}:{harf}{max(son_sablon, son)}")
    return son
