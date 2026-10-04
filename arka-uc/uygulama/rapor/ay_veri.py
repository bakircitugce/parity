"""
Ay raporunun bilgisi (T-90) — aylık mutabakat sayfasının (GET /api/aylar/{ay}) AYNI gövdesi, ay sonu gününün sonuç satırları ve
kapanmış günlerin kapanışı. Raporun sayfaları bunlardan yazılır (ay_excel.py, ay_ozet.py); orada sayım yapılmaz.

- Gövde mutabakat/ay_api.ay_govdesi'nden: ekranın takvimi (günlerin durumu, OK / incelenecek sayıları), ay sonu kartı (durum, hesap,
  OK, istisna, açık hesaplar, işlem bölümü) ve ayın özeti. Sayfa ile rapor iki ayrı hesap yapsa iki ayrı hata çıkardı. Takvim rengi
  (T-127, ayar TOPLU_YUKLEME) raporda kullanılmaz: gövde o alanlar olmadan istenir (öteki alanlar aynı).
- Ay sonu sayfası ay sonu gününün GEÇERLİ çalıştırmasının satırlarından: sorgular.sonuc_satirlari — günün sonuç ucunun (GET
  /api/gunler/{tarih}/sonuc) ve ay sonu kartının kullandığı sorgu; neden raporun dilinde. Çalıştırma yoksa None (karşılaştırılmadı).
- Kapatan ve kapanış zamanı: kapanmış günün son onayı (zincirin sonu; ay_api.kapatan'ın baktığı onay). Kişi T-89 kuralıyla
  (veri.kisi): onay anında kayda yazılan ad soyad, yoksa kullanıcı adı. Ekranın takvimi kapatanı profilin BUGÜNKÜ adıyla gösterir; rapor
  kayıttakini yazar ki kişi adını sonradan değiştirse de aynı ayın raporu değişmesin. Ad değişmedikçe ikisi aynıdır.
- Dosyanın iç zamanı (belge özellikleri, zip damgaları) VERİDEN gelir: aydaki geçerli çalıştırmaların başlama ve kapanış onaylarının
  en yenisi (UTC, saniyeye kadar); ayda hiç çalıştırma yoksa ayın ilk günü 00:00 UTC. Şimdiki saat dosyaya girmez: aynı veri → bayt
  bayt aynı rapor (günün raporunun deseni: zaman damgası çalıştırmanın zamanı).
- Gövde tek anlık görüntü değildir (ay ucuyla aynı: READ COMMITTED, okuma kilitsiz). İndirme sırasında bir yazma olursa sonraki
  indirme farklı çıkar; o da yeni verinin raporudur.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone

import psycopg

from ..mutabakat.ay_api import ay_govdesi
from ..mutabakat.gun import Gun
from ..mutabakat.gun_durumu import gecerli_calisma
from ..mutabakat.onaylar import onay_durumu
from ..mutabakat.sorgular import sonuc_satirlari
from ..sirketler import Sirket
from .veri import kisi


@dataclass(frozen=True)
class GunKapanisi:
    """Kapanmış günün son onayı: kim (kayıttaki ad soyad ya da kullanıcı adı) ve ne zaman (ISO, saat dilimli)."""
    kapatan: str
    zaman: str


@dataclass(frozen=True)
class AyRaporVerisi:
    sirket: Sirket
    yil: int
    ay: int
    govde: dict[str, object]  # GET /api/aylar/{ay} gövdesi (ay_api.ay_govdesi)
    ay_sonu_satirlari: list[dict[str, object]] | None  # ay sonu gününün sonuç satırları; karşılaştırılmadıysa None
    kapanislar: dict[str, GunKapanisi]  # kapanmış gün (ISO tarih) → son onay
    zaman: datetime  # dosyanın iç zamanı, UTC

    @property
    def ay_metni(self) -> str:
        """'2026-09' — adresteki ay, dosya adı ve denetim kaydı."""
        return f"{self.yil:04d}-{self.ay:02d}"

    @property
    def kart(self) -> dict[str, object]:
        """Ay sonu kartı (gövdenin aySonu'su)."""
        return self.govde["aySonu"]  # type: ignore[return-value]


def gun_kapanisi(onay: dict[str, object] | None) -> GunKapanisi | None:
    """Onay durumundan (onaylar.onay_durumu) son onay: zincirin son kademesi, günü kapatan. Onay yoksa None."""
    verilen = onay["verilen"] if onay else None
    if not verilen:
        return None
    son = verilen[-1]  # type: ignore[index]
    return GunKapanisi(kisi(son.get("onaylayanAdSoyad"), son["kullaniciAdi"]), str(son["onaylandi"]))


def veri_zamani(govde: dict[str, object], kapanislar: dict[str, GunKapanisi], yil: int, ay: int) -> datetime:
    """Saf: dosyanın iç zamanı — günlerin geçerli çalıştırma başlangıçları ve kapanışların en yenisi (UTC, mikrosaniyesiz); hiçbiri
    yoksa ayın ilk günü 00:00 UTC. Saat dilimsiz damga UTC sayılır (veritabanı oturumu UTC)."""
    anlar = [datetime.fromisoformat(str(g["calisma"]["baslatildi"])) for g in govde["gunler"] if g["calisma"]]  # type: ignore[attr-defined, index]
    anlar += [datetime.fromisoformat(k.zaman) for k in kapanislar.values()]
    if not anlar:
        return datetime(yil, ay, 1, tzinfo=timezone.utc)
    en_yeni = max(an if an.tzinfo else an.replace(tzinfo=timezone.utc) for an in anlar)
    return en_yeni.astimezone(timezone.utc).replace(microsecond=0)


def ay_raporu_verisi(bag: psycopg.Connection, sirket: Sirket, yil: int, ay: int, dil: str) -> AyRaporVerisi:
    """Ayın raporunun bilgisi (dosya başı). `dil`: nedenlerin dili (gövde ve ay sonu satırları aynı dilde)."""
    govde = ay_govdesi(bag, sirket, yil, ay, dil)
    kart: dict[str, object] = govde["aySonu"]  # type: ignore[assignment]
    calisma = gecerli_calisma(bag, Gun(sirket.id, sirket.kod, date.fromisoformat(str(kart["tarih"]))))
    satirlar = None if calisma is None else sonuc_satirlari(bag, calisma, dil)
    kapanislar: dict[str, GunKapanisi] = {}
    for g in govde["gunler"]:  # type: ignore[attr-defined]
        if g["kapali"] and g["calisma"]:
            kapanis = gun_kapanisi(onay_durumu(bag, int(g["calisma"]["id"])))
            if kapanis is not None:
                kapanislar[str(g["tarih"])] = kapanis
    return AyRaporVerisi(sirket, yil, ay, govde, satirlar, kapanislar, veri_zamani(govde, kapanislar, yil, ay))
