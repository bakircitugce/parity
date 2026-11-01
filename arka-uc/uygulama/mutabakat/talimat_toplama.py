"""
Talimatların klasörden alınması (T-201; Tuğçe 01.11 §4/§6/§7, Mehmet 01.11.2026) — ayar TALIMAT_KLASORU doluyken Yükle adımındaki
"Talimatları klasörden al": günün T-Base listeleri okunur (vadeli satırlarının valörü, döviz satırlarının işlem tarihi), klasördeki
adı uyan ve tarihi pencereye (tarih + 2 gün) düşen dosyalar açılır, şirketin unvanı geçenler güne eklenir (dosyalar.dosya_al: elle yükleme
ile AYNI yol — tür tespiti, aynı dosya kuralı, denetim kaydı, teyidin düşmesi). Başka şirketin talimatı, talimat olmayan dosya ve açılamayan
dosya atlanır ve SAYILIR (sessiz değil); sonra kişi karşılaştırmayı çalıştırır (talimat eşleştirme calistirma.py → islem_adimi).
- Klasör yalnız okunur; hiçbir şey taşınmaz, silinmez, yazılmaz.
- Listesi olmayan günde arama yapılmaz (409 talimat_listesi_yok): pencere yokken bütün klasörü güne boşaltmak yanlış olurdu.
- Klasör açılamazsa 409 talimat_klasoru_yok (ağ paylaşımı kapalı, yol yanlış): kullanıcı görür, günlüğe yazılır.
- Günün okuması gunu_oku ile (çalıştırma ve önizlemeyle aynı yol; önbellekli).
- Dosya adları cevapta döner (banka, tür, tarih, sıra numarası: kişi adı değildir); içerik dönmez.
"""

from __future__ import annotations

import logging
from pathlib import Path

import psycopg

from .. import denetim
from ..ayarlar import Ayarlar
from ..dosyalar import dosya_al
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..talimat import klasor as klasor_secimi
from ..talimat import zarf
from ..talimat.okuma import talimat_mi, unvan_gecer_mi
from .gun import Gun
from .okuma import gunu_oku
from .sirket_adi import sirket_adi

gunluk = logging.getLogger("parity.talimat")
BASKA_SIRKET, TALIMAT_DEGIL, OKUNAMADI, YUKLENEMEDI = "baska_sirket", "talimat_degil", "okunamadi", "yuklenemedi"


def _dosya_adlari(klasor: Path) -> list[str]:
    try:
        return sorted(y.name for y in klasor.iterdir() if y.is_file())
    except OSError as hata:
        gunluk.warning("talimat klasörü açılamadı: %s", type(hata).__name__)
        raise UygulamaHatasi(409, "talimat_klasoru_yok", "Talimat klasörü açılamadı; ağ klasörü erişilebilir mi, yol doğru mu?") from None


def _pdf(icerik: bytes) -> bytes | None:
    """Zarfın içindeki PDF ya da düz PDF; ikisi de değilse None."""
    pdf = zarf.icerik(icerik) if zarf.zarf_mi(icerik) else icerik
    return pdf if pdf is not None and pdf.startswith(b"%PDF-") else None


def topla(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, ayarlar: Ayarlar) -> dict[str, object]:
    """Klasöre bakar, uyan talimatları güne alır; cevap: bakılan, aday, pencereler, alınanlar, atlananlar (bkz. dosya başı)."""
    klasor = Path(ayarlar.talimat_klasoru)
    adlar = _dosya_adlari(klasor)
    okuma = gunu_oku(bag, gun)  # listeler dosya başına okunur (OkunanDosya.islem / .doviz); okunamayan liste satırsızdır
    vadeli = [s.valor_tarihi for d in okuma.islem_listeleri() if d.islem for s in d.islem.satirlar]
    doviz = [s.islem_tarihi for d in okuma.doviz_listeleri() if d.doviz for s in d.doviz.satirlar]
    if not vadeli and not doviz:
        raise UygulamaHatasi(409, "talimat_listesi_yok", "Bu güne T-Base vadeli ya da döviz listesi yüklenmedi; talimat aramak için önce listeyi yükleyin")
    unvan = sirket_adi(bag, gun)
    alinan: list[dict[str, object]] = []
    atlanan: list[dict[str, object]] = []
    adaylar = klasor_secimi.adaylar(adlar, vadeli, doviz)
    for aday in adaylar:
        try:
            icerik = (klasor / aday.ad).read_bytes()
        except OSError as hata:
            gunluk.warning("talimat klasörü: %s okunamadı (%s)", aday.ad, type(hata).__name__)
            atlanan.append({"ad": aday.ad, "neden": OKUNAMADI})
            continue
        pdf = _pdf(icerik)
        if pdf is None or not talimat_mi(pdf):
            atlanan.append({"ad": aday.ad, "neden": TALIMAT_DEGIL})
            continue
        if not unvan_gecer_mi(pdf, unvan):
            atlanan.append({"ad": aday.ad, "neden": BASKA_SIRKET})
            continue
        try:
            _, yeni = dosya_al(bag, icerik, aday.ad, gun, kullanici, adres, ayarlar.dosya_en_cok_mb, kaynak="klasor")
        except UygulamaHatasi as hata:
            bag.rollback()
            if hata.kod == "gun_kapali":  # gün arada kapandı: sonrakiler de reddedilirdi, iş durur (alınanlar kalır)
                raise
            gunluk.warning("talimat klasörü: %s güne alınamadı (%s)", aday.ad, hata.kod)
            atlanan.append({"ad": aday.ad, "neden": YUKLENEMEDI, "kod": hata.kod})
            continue
        alinan.append({"ad": aday.ad, "tur": aday.tur, "yeni": yeni})
    denetim.yaz(bag, "talimatlar_toplandi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "bakilan": len(adlar), "aday": len(adaylar), "alinan": len(alinan),
                         "yeni": sum(1 for a in alinan if a["yeni"]), "atlanan": len(atlanan)}, adres=adres)
    bag.commit()
    return {
        "bakilan": len(adlar), "aday": len(adaylar),
        "pencereler": {"vadeli": [[b.isoformat(), s.isoformat()] for b, s in klasor_secimi.pencere_araliklari(vadeli)],
                       "doviz": [[b.isoformat(), s.isoformat()] for b, s in klasor_secimi.pencere_araliklari(doviz)]},
        "alinan": alinan, "atlanan": atlanan,
    }
