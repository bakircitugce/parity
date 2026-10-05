"""
Sabah tek tuş bayrağının ekrana taşınması (T-135) — ayar SABAH_TEK_TUS (ayarlar.py), varsayılan kapalı.

- Bayrak ekrana OTURUM gövdesiyle gider (GET /api/oturum/ben ve POST /api/oturum/giris — oturum.py): "sabahTekTus": {"kaynak":
  "outlook" | "klasor"}. Neden oturum: düğme Bugün sayfasında da var ve o sayfanın gün gövdesi yok; ayrı bir "açık mı" isteği, kapalıyken
  de her açılışta bir istek demekti (ekran ve ağ bugünküyle aynı kalmazdı). Kapalıyken alan HİÇ yok: oturum gövdesi bugünküyle birebir
  aynı (AGENTS kural 8).
- T-162: ayar KLASOR_SECICI de açıksa (masaüstü paketi) "sabahTekTus": {"kaynak", "klasorSecici": true} — ekran klasör sorusunda ve
  "Değiştir"de "Klasör seç…" düğmesini gösterir (sabah/klasor_secici.py). Kapalıyken işaret HİÇ yok: gövde bugünküyle aynı.
- Bu dosya hafiftir (posta kaynaklarını içe aktarmaz): oturum.py her istekte yüklenir. Posta kaynağı sabah/api.py'de kurulur.
"""

from __future__ import annotations

from ..ayarlar import Ayarlar

ALAN = "sabahTekTus"  # oturum gövdesindeki alanın adı (ekran: arayuz/src/oturum/oturum.ts Kullanici)


def acik_mi(ayarlar: Ayarlar) -> bool:
    return bool(getattr(ayarlar, "sabah_tek_tus", False))


def oturuma_ekle(govde: dict[str, object], ayarlar: Ayarlar) -> dict[str, object]:
    """Oturum gövdesi: açıkken "sabahTekTus": {"kaynak"} (+ klasör seçici açıksa "klasorSecici": true); kapalıyken alan HİÇ yok."""
    if acik_mi(ayarlar):
        govde[ALAN] = {"kaynak": ayarlar.posta_kaynagi, **({"klasorSecici": True} if getattr(ayarlar, "klasor_secici", False) else {})}
    return govde
