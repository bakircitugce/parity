"""
Tanılama dosyası (T-220; T-222'de genişledi) — portalı Parity'yi yazan göremiyor: giriş insanda. Bir adım takıldığında ya da formda
bilinmeyen bir alan çıktığında neyin düzeltileceğini anlamanın tek yolu sayfanın YAPISINI görmektir. Dosya iki parça taşır:
  sonDoldurma  son doldurmanın adımları (durumu, nedeni, portalda nereye yazdığı) ve o andaki formun haritası
  simdi        dosyanın İSTENDİĞİ andaki sayfa: çerçeveler, ana sayfanın kısa görünümü, açık formların haritası (açık uyarı kutusuyla)

Dosyaya GİRMEYEN: alanlara yazılmış değerler (VKN, adres, tutar, kur) — harita.js yalnız yapıyı çıkarır: alanın kimliği, türü,
etiketi; listelerin sunduğu seçenekler; tabloların sütunları. Portalın açtığı uyarı kutusunun yazısı girer (en çok 300 harf).
Listelerin seçenekleri ve portalın mesajları kişi / firma tanıtan parça taşıyabilir (alıcının e-fatura posta kutusu adresi, gönderici
birimin adresi, mesajdaki vergi numarası): dosya verilirken HER yazıda e-posta / posta kutusu adresi ve 10+ haneli sayı gizlenir
(`gizle`). Portalın kendi adları (tasarım kodu, seri, şehir, sütun başlığı …) aynen kalır — tarifi düzeltmek için gereken onlardır.
Parity dosyayı hiçbir yere göndermez; kişi indirir, kendisi iletir.

🔴 T-222 (07.12.2026): ilk sürümde dosya yalnız doldurma "tamam" DEĞİLSE saklanıyor ve indirme düğmesi yalnız o panel açıkken
görünüyordu. İlk gerçek denemede formda tarifte hiç olmayan bir alan çıktı (adımların hepsi "tamam" olsa da görülemezdi) ve dosyayı
Tuğçe'den istemek zor oldu. Artık her doldurmadan sonra saklanır ve tarayıcı açıkken istendiği anda sayfanın o anki yapısı da eklenir.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from . import tarif
from .cdp import CdpHatasi
from .sayfa import Cerceve, Sayfa

BICIM = 2  # dosyanın biçim numarası (1: yalnız son doldurma, düz gövde)
_ADRES = re.compile(r"[^\s,;()\"']*@[^\s,;()\"']*")  # e-posta ya da urn:mail:…@… (e-fatura posta kutusu / gönderici birim adresi)
_NUMARA = re.compile(r"\d{10,}")  # vergi / kimlik no, telefon


def _zaman() -> str:
    return datetime.now().isoformat(timespec="seconds")


def cerceve_listesi(cerceveler: list[Cerceve] | None) -> list[dict[str, Any]]:
    """Çerçevelerin adı ve yolu (sorgu parçası ve alan adı girmez)."""
    return [{"ad": c.ad, "ust": bool(c.ust), "yol": urlsplit(c.adres).path[:120]} for c in cerceveler or []]


def doldurma(neden: str, adimlar: list[Any] | None, form: dict[str, Any] | None, cerceveler: list[Cerceve] | None = None,
             ana: dict[str, Any] | None = None, ayrinti: dict[str, Any] | None = None) -> dict[str, Any]:
    """Bir doldurmanın (ya da başlayamayan denemenin) kaydı: adımların değersiz hâli + formun ve ana sayfanın haritası."""
    return {"zaman": _zaman(), "neden": neden, "ayrinti": ayrinti or {}, "adimlar": [a.tani() for a in adimlar or []], "form": form,
            "ana": ana, "cerceveler": cerceve_listesi(cerceveler)}


def kayit(son: dict[str, Any] | None, bilgi: dict[str, Any]) -> dict[str, Any]:
    """Son doldurmanın kaydına "Kaydet" denemesinin sonucunu ekler (T-223): sonuç, neden, portalın mesajının türü ve KALIBI (rakamlı
    sözcükler # — kaydedici.mesaj_kalibi); düğme sayısı, kutu ve sekme kapandı mı."""
    return {**(son or doldurma("kayit", None, None)), "kayit": {"zaman": _zaman(), **bilgi}}


def simdi(sayfa: Sayfa) -> dict[str, Any]:
    """Portal sekmesinin O ANKİ yapısı: her çerçevede fatura formu varsa haritası, ana sayfanın kısa görünümü. Yalnız okur."""
    cerceveler = sayfa.cerceveler()
    formlar: list[dict[str, Any]] = []
    ana_harita: dict[str, Any] | None = None
    for c in cerceveler:
        try:
            if not c.ust:
                ana_harita = dict(sayfa.calistir(c.ortam, "ana_harita", {"duzen": tarif.ANA_DUGME}, 8.0).get("harita") or {})
            if sayfa.calistir(c.ortam, "yokla", {"kimlik": tarif.FORM_KIMLIGI}, 8.0).get("form"):
                harita = sayfa.calistir(c.ortam, "harita", {"form": tarif.FORM_KIMLIGI}, 20.0).get("harita")
                formlar.append({"cerceve": c.ad, "harita": harita})
        except CdpHatasi as hata:
            if hata.kod == "tarayici_uyarisi":
                raise
            formlar.append({"cerceve": c.ad, "okunamadi": hata.kod})
    return {"zaman": _zaman(), "cerceveler": cerceve_listesi(cerceveler), "ana": ana_harita, "formlar": formlar}


def gizle(nesne: Any) -> Any:
    """Gövdedeki her yazıda kişi / firma tanıtan parçaları gizler (adres, 10+ haneli sayı); yapıyı ve öteki yazıları aynen bırakır."""
    if isinstance(nesne, str):
        return _NUMARA.sub("(numara gizlendi)", _ADRES.sub("(adres gizlendi)", nesne))
    if isinstance(nesne, dict):
        return {anahtar: gizle(deger) for anahtar, deger in nesne.items()}
    if isinstance(nesne, list):
        return [gizle(deger) for deger in nesne]
    return nesne


def dosya(son_doldurma: dict[str, Any] | None, simdiki: dict[str, Any] | None) -> dict[str, Any] | None:
    """İndirilen dosyanın gövdesi (gizlenmiş); ikisi de yoksa None (henüz doldurma yapılmadı ve tarayıcı kapalı)."""
    if son_doldurma is None and simdiki is None:
        return None
    return gizle({"bicim": BICIM, "zaman": _zaman(), "sonDoldurma": son_doldurma, "simdi": simdiki})
