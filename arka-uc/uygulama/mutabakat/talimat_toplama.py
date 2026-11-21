"""
Talimatların klasörden alınması (T-201; Tuğçe 01.11 §4/§6/§7, Mehmet 01.11.2026) — ayar TALIMAT_KLASORU doluyken Yükle adımındaki
"Talimatları klasörden al": günün T-Base listeleri okunur (vadeli satırlarının valörü, döviz satırlarının işlem tarihi), klasördeki
adı uyan ve tarihi pencereye (tarih + 2 gün) düşen dosyalar açılır, şirketin unvanı geçenler (vadelide: vadesi günün listesindeki bir
vadeye uyanlar — T-215) güne eklenir (dosyalar.dosya_al: elle yükleme ile AYNI yol — tür tespiti, aynı dosya kuralı, denetim kaydı, teyidin
düşmesi). Başka şirketin talimatı, başka günün vadelisinin talimatı, talimat olmayan dosya ve açılamayan dosya atlanır ve SAYILIR (sessiz
değil); sonra kişi karşılaştırmayı çalıştırır (talimat eşleştirme calistirma.py → islem_adimi).
- Klasör yalnız okunur; hiçbir şey taşınmaz, silinmez, yazılmaz.
- Listesi olmayan günde arama yapılmaz (409 talimat_listesi_yok): pencere yokken bütün klasörü güne boşaltmak yanlış olurdu. Listeler
  klasörden ÖNCE okunur: liste yoksa ağ klasörüne hiç gidilmez (T-205).
- Klasör açılamazsa 409 talimat_klasoru_yok (ağ paylaşımı kapalı, yol yanlış): kullanıcı görür, günlüğe yazılır.
- Günün okuması gunu_oku ile (çalıştırma ve önizlemeyle aynı yol; önbellekli).
- Dosya adları cevapta döner (banka, tür, tarih, sıra numarası: kişi adı değildir); içerik dönmez.

🔴 T-205 (19.11.2026; Tuğçe: düğme her basışta "Sunucuya ulaşılamadı"): klasör `iterdir` + her dosyaya `is_file` ile listeleniyordu —
arşivdeki HER dosya için ağa ayrı sorgu (ölçüm: 20.000 dosyada aynı bilgisayarın ağ yolunda 13,7 sn, yeni yolla 0,1 sn; kurum ağında
dakikalar) ve ekranın 180 saniyelik beklemesi doluyordu. Bu yüzden:
- Klasör `os.scandir` ile listelenir: tür bilgisi klasör dökümüyle gelir, dosya başına sorgu YOK (test_talimat_toplama_hiz.py ölçer).
- Günde zaten olan talimat (aynı adla; adlar sıra numarası taşır) klasörden yeniden okunmaz: ~1,5 MB'lık zarf ağdan boşuna inmez, yine
  "zaten gündeydi" diye sayılır. Aynı adla değişmiş bir dosyayı almak için talimat günden çıkarılıp düğmeye yeniden basılır.
- Süre sınırı (SURE_SINIRI_SN): iş bu süreyi aşınca durur ve cevap DÖNER — alınanlar kalır, bakılamayan adayların adları `kalan`da; sonraki
  basış kaldığı yerden sürer (gündekiler okunmadığı için sıra kalanlara gelir). Ekran "Sunucuya ulaşılamadı" yerine ne olduğunu söyler.
- Süreler cevapta (`sure`: klasör dökümü, toplam; saniye) ve günlükte: nerede beklendiği ekran görüntüsünden de anlaşılır.

T-206 (Mehmet 19.11.2026: "tek tuş"): aynı iş sabah tek tuşun bir adımıdır (sabah/talimat_adimi.py) — `bildir` oradan canlı ilerlemeyi
besler (kaçıncı dosya / kaç dosya okunacak); başarısız denemenin izi iki yerden de `toplanamadi_yaz` ile yazılır.

🔴 T-215 (21.11.2026; Tuğçe: "vadeli olmasına rağmen talimat bulunamadı", 19.11'in ekranı): vadeliler gecelik ve vadesinde yeniden konuyor.
Dosya tarihi penceresi (tarih + 2 gün) bu yüzden ertesi günlerin vadelilerinin talimatlarını da getiriyordu; güne girip her gün "T-Base'de
karşılığı yok" uyarısı oluyorlardı (Tuğçe'nin gönderdiği 19.11 tarihli QNB talimatı 20.11'de dolan vadelinin talimatıydı). Vadeli talimat
artık yalnız VADESİ günün listesindeki bir vadeye eşitse güne alınır; değilse `baska_gun` nedeniyle, talimatın vadesiyle atlanır ve sayılır —
kendi vadesinin gününde o günün penceresiyle bulunur. Vadesi bugün olup T-Base'de satırı olmayan talimat yine alınır (gerçek "karşılığı yok"
uyarısı kaybolmaz); okunamayan talimat ve döviz talimatı burada elenmez (güne girer, okunamazlık karşılaştırmada uyarı olur).
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

import psycopg

from .. import denetim
from ..ayarlar import Ayarlar
from ..dosyalar import dosya_al
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from ..talimat import klasor as klasor_secimi
from ..talimat import zarf
from ..talimat.okuma import Talimat, TalimatHatasi, talimat_mi, unvan_gecer_mi
from ..talimat.okuma import oku as talimat_oku
from .gun import Gun
from .okuma import gunu_oku
from .sirket_adi import sirket_adi

gunluk = logging.getLogger("parity.talimat")
BASKA_SIRKET, TALIMAT_DEGIL, OKUNAMADI, YUKLENEMEDI = "baska_sirket", "talimat_degil", "okunamadi", "yuklenemedi"
BASKA_GUN = "baska_gun"  # T-215: başka günün vadelisinin talimatı (olağan, uyarı değil; cevapta talimatın vadesiyle)
# Ekran bu istekte 180 sn bekler (arayuz/src/api/talimatKlasoru.ts); cevap ondan ÖNCE dönsün diye iş 120 sn'de durur (son dosyanın
# okunması ve kayıt için pay kalır). Değişirse ikisi birlikte.
SURE_SINIRI_SN = 120.0
_saat = time.monotonic  # testler sahte saat koyar


def _dosya_adlari(klasor: Path) -> list[str]:
    """Klasördeki dosyaların adları, ad sırasıyla (alt klasörler değil). 🔴 T-205: `os.scandir` — dosya mı klasör mü bilgisi klasör
    dökümüyle gelir; `iterdir` + `is_file` her dosya için ağa ayrı sorgu atıyordu (dosya başı)."""
    try:
        with os.scandir(klasor) as girdiler:
            return sorted(g.name for g in girdiler if g.is_file())
    except OSError as hata:
        gunluk.warning("talimat klasörü açılamadı: %s", type(hata).__name__)
        raise UygulamaHatasi(409, "talimat_klasoru_yok", "Talimat klasörü açılamadı; ağ klasörü erişilebilir mi, yol doğru mu?") from None


def _pdf(icerik: bytes) -> bytes | None:
    """Zarfın içindeki PDF ya da düz PDF; ikisi de değilse None."""
    pdf = zarf.icerik(icerik) if zarf.zarf_mi(icerik) else icerik
    return pdf if pdf is not None and pdf.startswith(b"%PDF-") else None


def _baska_gunun_vadesi(pdf: bytes, tur: str, vadeler: set[date]) -> date | None:
    """T-215: vadeli talimatın vadesi günün listesindeki vadelerden biri değilse o vade (talimat başka günün işi), değilse None.
    Okunamayan talimat (TalimatHatasi) ve döviz talimatı burada elenmez: güne girer, okunamazlık karşılaştırmada uyarı olur."""
    if tur != "vadeli":
        return None
    try:
        talimat = talimat_oku(pdf)
    except TalimatHatasi:
        return None
    if not isinstance(talimat, Talimat) or talimat.vade in vadeler:
        return None
    return talimat.vade


def toplanamadi_yaz(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, kod: str) -> None:
    """Başarısız denemenin izi: günlük ve denetim kaydı (kod; dosya adı yok). Düğme (talimat_toplama_api.py) ve sabah tek tuş
    (sabah/talimat_adimi.py) aynı kaydı buradan yazar; çağıran önce `bag.rollback()` yapar."""
    gunluk.warning("talimat klasörü: %s toplanamadı — %s", gun.etiket, kod)
    denetim.yaz(bag, "talimatlar_toplanamadi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "kod": kod}, adres=adres)
    bag.commit()


def topla(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, adres: str, ayarlar: Ayarlar,
          bildir: Callable[[int, int], None] | None = None) -> dict[str, object]:
    """Klasöre bakar, uyan talimatları güne alır; cevap: bakılan, aday, pencereler, alınanlar, atlananlar, kalan (süre yetmeyenler),
    sure (bkz. dosya başı). `bildir(sıra, toplam)`: klasörden okunacak dosya sayısı belli olunca (0, toplam) ve her dosyadan önce."""
    basla = _saat()
    okuma = gunu_oku(bag, gun)  # listeler dosya başına okunur (OkunanDosya.islem / .doviz); okunamayan liste satırsızdır
    vadeli_satirlari = [s for d in okuma.islem_listeleri() if d.islem for s in d.islem.satirlar]
    vadeli = [s.valor_tarihi for s in vadeli_satirlari]
    vadeler = {s.vade_tarihi for s in vadeli_satirlari}  # T-215: vadeli talimat yalnız bu vadelerden birine aitse güne girer
    doviz = [s.islem_tarihi for d in okuma.doviz_listeleri() if d.doviz for s in d.doviz.satirlar]
    if not vadeli and not doviz:  # klasörden ÖNCE: liste yoksa ağa gidilmez (T-205)
        raise UygulamaHatasi(409, "talimat_listesi_yok", "Bu güne T-Base vadeli ya da döviz listesi yüklenmedi; talimat aramak için önce listeyi yükleyin")
    klasor = Path(ayarlar.talimat_klasoru)
    liste_basi = _saat()
    adlar = _dosya_adlari(klasor)
    liste_sn = _saat() - liste_basi
    adaylar = klasor_secimi.adaylar(adlar, vadeli, doviz)
    gunluk.info("talimat klasörü: %s — %d dosya %.1f sn'de listelendi, tarihe uyan %d", gun.etiket, len(adlar), liste_sn, len(adaylar))
    gundeki = {d.ad for d in okuma.dosyalar if d.tespit.tur == "talimat"}  # bunlar klasörden yeniden okunmaz (dosya başı)
    okunacak = sum(1 for a in adaylar if a.ad not in gundeki)
    if bildir is not None:
        bildir(0, okunacak)
    unvan = sirket_adi(bag, gun)
    alinan: list[dict[str, object]] = []
    atlanan: list[dict[str, object]] = []
    kalan: list[str] = []
    okunan = 0
    for sira, aday in enumerate(adaylar):
        if aday.ad in gundeki:
            alinan.append({"ad": aday.ad, "tur": aday.tur, "yeni": False})
            continue
        if _saat() - basla > SURE_SINIRI_SN:  # yavaş ağ: cevap dönsün, kalanlar sonraki basışa
            kalan = [a.ad for a in adaylar[sira:] if a.ad not in gundeki]
            alinan.extend({"ad": a.ad, "tur": a.tur, "yeni": False} for a in adaylar[sira:] if a.ad in gundeki)
            break
        okunan += 1
        if bildir is not None:
            bildir(okunan, okunacak)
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
        vade = _baska_gunun_vadesi(pdf, aday.tur, vadeler)
        if vade is not None:  # T-215: ertesi günün (gecelik) vadelisinin talimatı — kendi vadesinin gününde aranır
            atlanan.append({"ad": aday.ad, "neden": BASKA_GUN, "vade": vade.isoformat()})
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
    toplam_sn = _saat() - basla
    gunluk.info("talimat klasörü: %s — alınan %d, atlanan %d, süre yetmeyen %d, toplam %.1f sn", gun.etiket, len(alinan), len(atlanan),
                len(kalan), toplam_sn)
    denetim.yaz(bag, "talimatlar_toplandi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "bakilan": len(adlar), "aday": len(adaylar), "alinan": len(alinan),
                         "yeni": sum(1 for a in alinan if a["yeni"]), "atlanan": len(atlanan), "kalan": len(kalan)}, adres=adres)
    bag.commit()
    return {
        "bakilan": len(adlar), "aday": len(adaylar),
        "pencereler": {"vadeli": [[b.isoformat(), s.isoformat()] for b, s in klasor_secimi.pencere_araliklari(vadeli)],
                       "doviz": [[b.isoformat(), s.isoformat()] for b, s in klasor_secimi.pencere_araliklari(doviz)]},
        "alinan": sorted(alinan, key=lambda a: str(a["ad"])), "atlanan": atlanan, "kalan": kalan,
        "sure": {"liste": round(liste_sn, 1), "toplam": round(toplam_sn, 1)},
    }
