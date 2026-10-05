"""
E-postanın günü (T-168; ürün sahibi 05.10.2026: "Tuğçe'nin yöntemiyle yap") — sabah tek tuşta bir e-posta, İÇİNDEKİ ekstrenin tarihine göre
güne alınır; geliş saati yalnız içinden tarih okunamayan e-postada kullanılır (çağıran: akis.py).

🔴 Neden (1 Eylül denemesi, 05.10.2026): geliş saatine göre seçince 1 Eylül sabahı gelen e-postalarla 31 Ağustos'un ekstreleri de güne
giriyordu; Garanti'nin üç hesabının belgesi bir gün önce geliyor, geç gelen ya da bankadan sonradan istenen ekstre pencerenin dışında
kalıyordu. Tuğçe: "4'ünün mutabakatı için 3, 4 ve 5'ine bakıyorum."

- BU_GUN: ekstrelerinden biri günün okumasıyla AYNI kuralla (mutabakat/hazirlik.gune_cek: dönem ekstresi dönem içindeki güne, anlık belge
  yüklendiği önceki güne) bu güne düşüyor → alınır. Günün okuması da böyle karar verir; ikisi ayrışsaydı e-posta alınıp "yanlış gün" çıkardı.
- BASKA_GUN: ekstreleri var ama hiçbiri bu güne düşmüyor → alınmaz; kendi günü başlatılınca alınır (çağıran sayar, ekran söyler).
- BILINMIYOR: okunabilir ekstresi yok (okunamadı, tanınmayan ek, eksiz cevap) → çağıran geliş saatine bakar (eski pencere): okunamayan belge
  sessizce kaybolmaz, insana düşer (AGENTS 9).
- Belgeler okuma önbelleğiyle okunur (T-58): aynı belge sonra günün okumasında görüntüden yeniden okunmaz. Gövde de sorulur: Garanti
  ekstreyi gövdede gönderir (yükleme yolu da öyle yapar: eposta_alma.py).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date

import psycopg

from ..dosya_turu import bicim_bul
from ..mutabakat.hazirlik import gune_cek
from ..okuma_onbellegi import onbellek as okuma_onbellegi
from ..okuyucular import eposta

BU_GUN, BASKA_GUN, BILINMIYOR = "bu_gun", "baska_gun", "bilinmiyor"
gunluk = logging.getLogger("parity.sabah")


def karar(bag: psycopg.Connection, icerik: bytes, gun: date, tatiller: Iterable[date] = ()) -> str:
    """E-postanın (ham .msg / .eml baytları) bu güne ait olup olmadığı (bkz. dosya başı). Hata yükseltmez."""
    try:
        posta = eposta.oku(icerik, bicim_bul(icerik))
    except Exception as hata:  # noqa: BLE001 — çözülemeyen e-posta: günü geliş saatinden; yükleme yolu açık uyarı verir
        gunluk.warning("sabah: e-posta çözülemedi; günü geliş saatinden (%s)", type(hata).__name__)
        return BILINMIYOR
    parcalar = [(ek.ad, ek.icerik) for ek in posta.ekler]
    if posta.govde.strip():
        parcalar.append(("govde.txt", posta.govde.encode("utf-8")))
    kume = set(tatiller)
    onbellek = okuma_onbellegi.hazirla(bag, [i for _, i in parcalar])
    tarihli = False
    for ad, parca in parcalar:
        try:
            saf = onbellek.oku(parca, ad)
        except Exception as hata:  # noqa: BLE001 — bir ekin okunamaması kararı düşürmez (ötekiler yine sorulur)
            gunluk.warning("sabah: e-postanın bir eki okunamadı (%s)", type(hata).__name__)
            continue
        if saf.tur != "ekstre" or saf.ekstre is None:
            continue
        for e in saf.ekstre.ekstreler:
            tarihli = True
            if gune_cek(e, gun, kume).tarih == gun:
                return BU_GUN
    return BASKA_GUN if tarihli else BILINMIYOR
