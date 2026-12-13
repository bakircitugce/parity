"""
Portal sekmesinde fatura formunu arama (T-220) — formun açık olduğu çerçeveler, form boş mu, ana sayfanın kısa görünümü ve birden çok
portal sekmesinden çalışılacak olanın seçimi. Yalnız okur (hiçbir şeye basmaz, yazmaz).

robot.py'den ayrıldı (T-223; 300 satır kuralı — robot doldurma işini yürütür, bu dosya "form nerede" sorusunu cevaplar); davranış aynı.
`PortalHatasi` da buradadır (robot.py ve kayit_isi.py ortak kullanır; `robot.PortalHatasi` adıyla da içe aktarılabilir).
"""

from __future__ import annotations

from typing import Any

from . import tarif
from .cdp import CdpHatasi
from .sayfa import Cerceve, Sayfa


class PortalHatasi(Exception):
    """Doldurma (ya da kaydetme) başlayamadı: kod (ayar_eksik · tarayici_yok · acilamadi · tarayici_kapali · sekme_yok · sayfa_cevapsiz ·
    form_yok · form_dolu · form_birden_cok · form_cok · mesgul · kayda_hazir_degil)."""

    def __init__(self, kod: str, mesaj: str = "") -> None:
        super().__init__(mesaj or kod)
        self.kod = kod
        self.mesaj = mesaj or kod


def formlar(sayfa: Sayfa) -> list[Cerceve]:
    """Fatura formunun açık olduğu bütün çerçeveler (öndeki ve arkada kalan sekmeler)."""
    adaylar = []
    for c in sayfa.cerceveler():
        try:
            if sayfa.calistir(c.ortam, "yokla", {"kimlik": tarif.FORM_KIMLIGI}, 8.0).get("form"):
                adaylar.append(c)
        except CdpHatasi as hata:
            if hata.kod == "tarayici_uyarisi":
                raise
    return adaylar


def bos_mu(sayfa: Sayfa, cerceve: Cerceve) -> bool:
    """Form boş mu: dolu forma (kaydedilmiş ya da yarım kalmış) ikinci kez yazılmaz."""
    durum = sayfa.calistir(cerceve.ortam, "durum", {"bosOlmali": list(tarif.BOS_OLMALI), "izgara": tarif.IZGARA, "form": tarif.FORM_KIMLIGI}, 8.0)
    return bool(durum.get("tamam")) and not durum.get("dolu") and not int(durum.get("satir") or 0)


def ana_harita(sayfa: Sayfa, ana: Cerceve | None) -> dict[str, Any]:
    if ana is None:
        return {}
    try:
        return dict(sayfa.calistir(ana.ortam, "ana_harita", {"duzen": tarif.ANA_DUGME}, 8.0).get("harita") or {})
    except CdpHatasi:
        return {}


def sayfayi_sec(adaylar: list[dict[str, Any]]) -> Sayfa:
    """Portalın sitesindeki sekmelerden çalışılacak olanı. Tek sekme varsa o; birden çoksa (portal girişten sonra uygulamayı yeni
    pencerede açabilir; giriş sayfası arkada kalır) en uygun olan: boş form açık > form açık > "Fatura Oluştur" görünüyor > hiçbiri."""
    if not adaylar:
        raise PortalHatasi("sekme_yok")
    if len(adaylar) == 1:
        return Sayfa(str(adaylar[0]["webSocketDebuggerUrl"]))
    secilen, en_iyi, son_hata = None, -1, None
    for aday in adaylar:
        try:
            sayfa = Sayfa(str(aday["webSocketDebuggerUrl"]), 5.0)
        except CdpHatasi as hata:
            son_hata = hata
            continue
        try:
            acik = formlar(sayfa)
            ana = next((c for c in sayfa.cerceveler() if not c.ust), None)
            puan = 3 if any(bos_mu(sayfa, c) for c in acik) else 2 if acik else 1 if ana_harita(sayfa, ana).get("dugme") else 0
        except CdpHatasi:
            puan = -1
        if puan > en_iyi:
            if secilen is not None:
                secilen.kapat()
            secilen, en_iyi = sayfa, puan
        else:
            sayfa.kapat()
    if secilen is None:
        raise son_hata or PortalHatasi("sayfa_cevapsiz")
    return secilen

