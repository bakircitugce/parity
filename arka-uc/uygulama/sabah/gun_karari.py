"""
E-postanın günü (T-168; ürün sahibi 05.10.2026: "Tuğçe'nin yöntemiyle yap") — sabah tek tuşta bir e-posta, İÇİNDEKİ ekstrenin tarihine göre
güne alınır; geliş saati yalnız içinden tarih okunamayan e-postada kullanılır (çağıran: akis.py).

🔴 Neden (1 Eylül denemesi, 05.10.2026): geliş saatine göre seçince 1 Eylül sabahı gelen e-postalarla 31 Ağustos'un ekstreleri de güne
giriyordu; Garanti'nin üç hesabının belgesi bir gün önce geliyor, geç gelen ya da bankadan sonradan istenen ekstre pencerenin dışında
kalıyordu. Tuğçe: "4'ünün mutabakatı için 3, 4 ve 5'ine bakıyorum."

- Her ekstrenin TEK sahibi vardır (sahip_gunu): kendi tarihi. İki istisna: sabah gönderimi (Yapı Kredi "22/09 08:00 itibari ile",
  bakiye_ani "gun_basi") ÖNCEKİ mutabakat gününün kapanışıdır — bankanın günü sabah biter; mutabakat günü olmayan tarihli belge (Pazar
  16:46 cetveli, Ziraat'in 30.04–02.05 belgesi) önceki mutabakat gününündür. Dönem ekstresi (aylık) kendi tarihinin, yani dönemin SON
  gününündür; dönemin içindeki günlere gerekirse elle yüklenir.
  🔴 T-168 incelemesi (05.10.2026): karar önce günün okumasının kuralına (hazirlik.gune_cek: "bu günde kullanılabilir mi") bakıyordu.
  O kural bir belgeyi birden çok güne uygun bulur: ay sonu belgesini önce başlatılan önceki gün kapıyor (29.09 yeniden kontrol; Cuma
  30.10'un aralığı Cumartesi 31.10 ay sonunu kapsar), ay sonu günü "ekstre yok" kalıyordu. Hareketli sabah cetveli (bakiyesi önceki
  günün kapanışı) kendi tarihine gidip orada yanlış günün kapanışı diye karşılaştırılıyordu.
- Günün okuması (mutabakat/okuma.py) belgeyi sahibi olan günde kabul eder: kendi tarihli belge değişmeden; hareketsiz sabah ve Pazar
  cetveli ile Ziraat belgesi gune_cek'le o güne çekilir. Hareketli cetvel ve anı bilinmeyen hafta sonu / tatil tarihli belge çekilmez,
  "yanlış gün" olarak insana düşer — T-168'den önceki gibi (testler/test_sabah_gun_karari.py ikisinin uyumunu ölçer).
- BU_GUN: ekstrelerinden birinin sahibi bu gün → alınır. BASKA_GUN: ekstreleri var ama hiçbirinin sahibi bu gün değil → alınmaz (çağıran
  sayar, ekran söyler). BILINMIYOR: okunabilir ekstresi yok (okunamadı, tanınmayan ek) → çağıran geliş saatine bakar (eski pencere):
  okunamayan belge sessizce kaybolmaz, insana düşer (AGENTS 9).
- Belgeler yükleme yolunun kurduğu gibi kurulur: ekler, gövde ya da eksiz cevabın belgesi (eposta_alma.govde_belgesi — Garanti ekstreyi
  gövdede gönderir, Denizbank'ın "hareket yok" cevabı eksizdir). Okuma önbelleğiyle okunur (T-58): aynı belge sonra günün okumasında
  görüntüden yeniden okunmaz.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date

import psycopg

from .. import takvim
from ..dosya_turu import bicim_bul
from ..eposta_alma import govde_belgesi
from ..okuma_onbellegi import onbellek as okuma_onbellegi
from ..okuyucular import eposta
from ..okuyucular.ekstre import Ekstre
from .pencere import onceki_mutabakat_gunu

BU_GUN, BASKA_GUN, BILINMIYOR = "bu_gun", "baska_gun", "bilinmiyor"
gunluk = logging.getLogger("parity.sabah")


def sahip_gunu(e: Ekstre, tatiller: Iterable[date] = ()) -> date:
    """Ekstrenin tek sahibi olan mutabakat günü (bkz. dosya başı)."""
    kume = set(tatiller)
    if e.bakiye_ani == "gun_basi" or not takvim.mutabakat_gunu_mu(e.tarih, kume):
        return onceki_mutabakat_gunu(e.tarih, kume)
    return e.tarih


def karar(bag: psycopg.Connection, icerik: bytes, gun: date, tatiller: Iterable[date] = ()) -> str:
    """E-postanın (ham .msg / .eml baytları) bu güne ait olup olmadığı (bkz. dosya başı). Hata yükseltmez."""
    try:
        posta = eposta.oku(icerik, bicim_bul(icerik))
    except Exception as hata:  # noqa: BLE001 — çözülemeyen e-posta: günü geliş saatinden; yükleme yolu açık uyarı verir
        gunluk.warning("sabah: e-posta çözülemedi; günü geliş saatinden (%s)", type(hata).__name__)
        return BILINMIYOR
    parcalar = [(ek.ad, ek.icerik) for ek in posta.ekler]
    try:
        belge = govde_belgesi(bag, posta)
    except Exception as hata:  # noqa: BLE001 — gövde belge olarak kurulamadı: ekler yine sorulur (veritabanı bozulduysa sonraki sorgu yükseltir)
        gunluk.warning("sabah: e-postanın gövdesi okunamadı (%s)", type(hata).__name__)
        belge = None
    if belge is not None:
        parcalar.append(("govde.txt", belge))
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
            if sahip_gunu(e, kume) == gun:
                return BU_GUN
    return BASKA_GUN if tarihli else BILINMIYOR
