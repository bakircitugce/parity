"""
Son günler (T-19) — GET /api/gunler?adet=14

Dosyası ya da çalıştırması olan son günler, yeniden eskiye: şirket, dosya sayısı, geçerli OK'ler (ikisi de varsa hazine ve
muhasebe teyidi var — T-120, teyit.py), geçerli çalıştırmanın sonuç sayıları, kapanış ve sıradaki onay kademesi. Ana sayfa bununla
"hangi gün ne durumda" listesini gösterir.
Okuma adresidir; oturum açmış herkes görebilir. `adet` 1 ile 60 arasına çekilir.
Şirket (T-36): X-Sirket / ?sirket=KOD söylenirse o şirketin günleri; söylenmezse kişinin görebildiği bütün şirketlerin günleri
(aynı tarihte iki şirket iki ayrı satırdır).
Satırı `gun_ozeti` kurar; ay sayfası da (T-87, ay_api.py) iş günlerini bununla kurar: iki ekran aynı kaynaktan. Ay sayfası
`gun_ozeti_ve_onayi` ile satırın hesaplanırken okunan onay durumunu da alır (kapatan kişi oradan; onay_durumu gün başına ikinci
kez sorgulanmaz — T-87 denetimi: kapalı günde +2 sorgu).
Yeniden açılmış gün (T-106): gün kapanmamışsa ve daha önce yeniden açıldıysa satırda "yenidenAcildi": true (ekranın küçük işareti; durum
yine olağan kuraldan — karşılaştırma yoksa "Karşılaştırmaya hazır", varsa teyit / onay bekliyor). Öteki günlerde alan yok (satır aynı).
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends

from ..sirketler import Sirket, gorunen_sirketler
from ..veritabani import baglanti
from .gun import Gun
from .gun_durumu import gecerli_oklar, gun_kapali_mi
from .kapanislar import son_yeniden_acma
from .onaylar import onay_durumu
from .sorgular import calisma_ozeti

yonlendirici = APIRouter()
# Günün dosyaları arasında T-Base raporu var mı (dosya.tur — yüklemede tespit edilen tür). Durum (ay_api.gun_durumu_kodu) ve takvim
# rengi (gun_rengi.takvim_alanlari) bu alandan okur; ikisi ayrı sorgu yazmaz.
TBASE_VAR = ("SELECT EXISTS (SELECT 1 FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id "
             "WHERE g.sirket_id = %s AND g.tarih = %s AND d.tur = 'tbase_raporu')")


def gun_ozeti_ve_onayi(bag: psycopg.Connection, gun: Gun) -> tuple[dict[str, object], dict[str, object] | None]:
    """Günün liste satırı ve geçerli çalıştırmanın onay durumu (onaylar.onay_durumu; çalıştırma yoksa None). Satır: dosya sayısı,
    geçerli OK'ler, geçerli çalıştırmanın sayıları, kapanış, sıradaki kademe."""
    ozet = calisma_ozeti(bag, gun)
    onay = onay_durumu(bag, int(ozet["id"])) if ozet else None  # type: ignore[arg-type]
    dosya = bag.execute("SELECT count(*) FROM gun_dosyasi WHERE sirket_id = %s AND tarih = %s", (gun.sirket_id, gun.tarih)).fetchone()[0]
    tbase = bool(dosya) and bool(bag.execute(TBASE_VAR, (gun.sirket_id, gun.tarih)).fetchone()[0])
    satir: dict[str, object] = {
        **gun.disari(), "dosyaSayisi": dosya, "tbaseVar": tbase, "oklar": sorted(gecerli_oklar(bag, gun)),
        "calisma": {"id": ozet["id"], "baslatildi": ozet["baslatildi"], "sayilar": ozet["sayilar"], "payroll": ozet["payroll"]} if ozet else None,
        "kapali": gun_kapali_mi(bag, gun),
        "siradaki": onay["siradaki"] if onay else None,
    }
    if not satir["kapali"] and son_yeniden_acma(bag, gun) is not None:  # T-106: yeniden açılmış, henüz kapanmamış gün — açık iş
        satir["yenidenAcildi"] = True
    return satir, onay


def gun_ozeti(bag: psycopg.Connection, gun: Gun) -> dict[str, object]:
    """Bir günün liste satırı (gun_ozeti_ve_onayi'nin satırı)."""
    return gun_ozeti_ve_onayi(bag, gun)[0]


@yonlendirici.get("/api/gunler")
def son_gunler(adet: int = 14, sirketler: list[Sirket] = Depends(gorunen_sirketler),
               bag: psycopg.Connection = Depends(baglanti)) -> list[dict[str, object]]:
    kodlar = {s.id: s.kod for s in sirketler}
    gunler = [Gun(s, kodlar[s], t) for s, t in bag.execute(
        "SELECT g.sirket_id, g.tarih FROM (SELECT sirket_id, tarih FROM gun_dosyasi UNION SELECT sirket_id, tarih FROM mutabakat_calismasi) g "
        "JOIN sirket s ON s.id = g.sirket_id WHERE g.sirket_id = ANY(%s) ORDER BY g.tarih DESC, s.kod LIMIT %s",
        (list(kodlar), max(1, min(adet, 60)))).fetchall()]
    return [gun_ozeti(bag, g) for g in gunler]
