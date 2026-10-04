"""
Yedekten geri dönme (T-73) — masaüstü başlatıcısının "Yedekten geri dön" işi: adımların sırası, hata yolu ve PostgreSQL adımları.

Sıra (akis):
1. Sunucu durur: geri dönüş sürerken kimse yazmasın.
2. Şu anki hâlin güvenlik yedeği alınır (tür geri_donus_oncesi). Alınamazsa hiçbir şeye dokunulmaz.
3. Seçilen yedek YAN veritabanına yüklenir (parity_geri_donus); asıl veritabanına dokunulmaz. Yan veritabanında göçler uygulanır
   (yedek eski sürümdense; açılıştaki kurulum adımının aynısı), uygulama hesabının yetkileri kurulur ve geri dönüş denetim kaydına
   yazılır. Yedek okunamıyorsa, Parity yedeği değilse ya da bu sürümden yeniyse yan veritabanı silinir, asıl veri olduğu gibi kalır.
4. Yer değiştirme: asıl veritabanı parity_onceki_<zaman> adını, yan veritabanı asıl adı alır (iki ad değişikliği; veri taşınmaz).
5. Sunucu yeni veriyle açılır. Açılamazsa yer değiştirme geri alınır ve sunucu eski veriyle açılır.
6. Hepsi yolundaysa eski veritabanı silinir; güvenlik yedeği dosya olarak kalır (geri dönüşün de geri dönüşü).
Asıl veri, yerine geçecek olan yüklenip denenmeden hiçbir adımda silinmez; her durumda ayrıca güvenlik yedeği vardır.

Denetim kaydı: geri dönülen verinin kaydına bir satır eklenir (eylem yedekten_geri_donuldu, nesne veritabani; ayrıntıda yedeğin ve
güvenlik yedeğinin adı). Yedekteki satırlar olduğu gibi kalır; bu satırda gün tarihi yoktur, kapalı günün kanıt paketine girmez.
Yedek pg_restore ile sahipsiz ve yetkisiz yüklenir (--no-owner --no-privileges): nesneler yükleyen şema sahibinin olur, uygulama
hesabının yetkilerini kurulum adımı yeniden kurar — yedek başka bir kurulumdan (başka şifreler, kutu) gelse de yüklenir.
"""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

import yedek_listesi

gunluk = logging.getLogger("parity.baslatici")
GERI_DONUS_EYLEMI = "yedekten_geri_donuldu"


class GeriDonusHatasi(RuntimeError):
    """Geri dönüş olmadı. asama: hangi adımda kaldı · veri_yerinde: asıl veri yerinde mi · sunucu_acik: Parity yine açık mı."""

    def __init__(self, asama: str, *, veri_yerinde: bool, sunucu_acik: bool, guvenlik: Path | None) -> None:
        super().__init__(asama)
        self.asama, self.veri_yerinde, self.sunucu_acik, self.guvenlik = asama, veri_yerinde, sunucu_acik, guvenlik

    @property
    def metin(self) -> str:
        """Kullanıcıya gösterilen sade neden (yedek_listesi.neden_metni)."""
        return yedek_listesi.neden_metni(self.asama, self.veri_yerinde, self.sunucu_acik, self.guvenlik.name if self.guvenlik else "")


class AsamaHatasi(RuntimeError):
    """Adımın kendisinin bildirdiği daha belirli neden (ör. yükleme sırasında 'yeni_surum')."""

    def __init__(self, asama: str) -> None:
        super().__init__(asama)
        self.asama = asama


class Adimlar(Protocol):
    def sunucuyu_durdur(self) -> None: ...
    def guvenlik_yedegi(self) -> Path: ...
    def yukle(self, yedek: Path) -> None: ...  # yan veritabanına; asıl veritabanına dokunmaz
    def hazirla(self, yedek: Path, guvenlik: Path) -> None: ...  # yan veritabanında göçler + yetkiler + denetim kaydı
    def yan_sil(self) -> None: ...
    def yer_degistir(self) -> None: ...
    def geri_al(self) -> None: ...  # yer değiştirmeyi geri alır: asıl veri yeniden asıl adla
    def sunucuyu_ac(self) -> None: ...
    def onceki_sil(self) -> None: ...


def akis(adimlar: Adimlar, yedek: Path, durum_yaz: Callable[[str], None] = lambda _metin: None) -> Path:
    """Yedekten geri döner (sıra dosya başında); güvenlik yedeğinin yolu. Olmazsa asıl veriyi yerine koyar, sunucuyu açar ve
    GeriDonusHatasi yükseltir (asama, veri_yerinde, sunucu_acik)."""
    asama, guvenlik, yer_degisti = "sunucu", None, False
    try:
        durum_yaz("Parity durduruluyor…")
        adimlar.sunucuyu_durdur()
        asama = "guvenlik_yedegi"
        durum_yaz("Şu anki hâlin güvenlik yedeği alınıyor…")
        guvenlik = adimlar.guvenlik_yedegi()
        asama = "yukleme"
        durum_yaz("Yedek yükleniyor…")
        adimlar.yukle(yedek)
        asama = "goc"
        durum_yaz("Yedek bu sürüme uyarlanıyor…")
        adimlar.hazirla(yedek, guvenlik)
        asama = "yer_degistirme"
        adimlar.yer_degistir()
        yer_degisti, asama = True, "acilis"
        durum_yaz("Parity açılıyor…")
        adimlar.sunucuyu_ac()
    except Exception as hata:  # noqa: BLE001 — her hata aynı kurtarma yoluna girer; ayrıntı günlükte
        asama = hata.asama if isinstance(hata, AsamaHatasi) else asama
        gunluk.exception("yedekten geri dönülemedi (adım: %s, yedek: %s)", asama, yedek.name)
        if asama == "sunucu":  # hiçbir şeye dokunulmadı; sunucu durmadıysa zaten açık
            raise GeriDonusHatasi(asama, veri_yerinde=True, sunucu_acik=True, guvenlik=None) from hata
        veri_yerinde = _asil_veriyi_yerine_koy(adimlar, yer_degisti)
        raise GeriDonusHatasi(asama, veri_yerinde=veri_yerinde, sunucu_acik=_sunucuyu_yeniden_ac(adimlar),
                              guvenlik=guvenlik) from hata
    try:
        adimlar.onceki_sil()
    except Exception:  # noqa: BLE001 — zararsız: geri dönüş tamam, yalnız eski veritabanı yer kaplıyor
        gunluk.warning("geri dönüş tamam; eski veritabanı silinemedi (elle silinebilir)", exc_info=True)
    gunluk.info("yedekten geri dönüldü: %s (güvenlik yedeği %s)", yedek.name, guvenlik.name)
    return guvenlik


def _asil_veriyi_yerine_koy(adimlar: Adimlar, yer_degisti: bool) -> bool:
    """Hata yolunda asıl veriyi asıl adına koyar; koyabildiyse True."""
    if yer_degisti:
        try:
            adimlar.geri_al()
        except Exception:  # noqa: BLE001
            gunluk.exception("yer değiştirme geri alınamadı: asıl veri eski adla duruyor, güvenlik yedeği de var")
            return False
        return True
    try:
        adimlar.yan_sil()
    except Exception:  # noqa: BLE001 — zararsız: yan veritabanı bir sonraki denemede baştan kurulur
        gunluk.warning("yan veritabanı silinemedi", exc_info=True)
    return True


def _sunucuyu_yeniden_ac(adimlar: Adimlar) -> bool:
    try:
        adimlar.sunucuyu_ac()
    except Exception:  # noqa: BLE001
        gunluk.exception("geri dönüş olmadı; sunucu da yeniden açılamadı")
        return False
    return True


@dataclass
class PgAdimlari:
    """Gerçek adımlar: başlatıcının araçlarıyla (pg_restore, kurulum adımı, sunucu) ve şema sahibinin bağlantısıyla."""

    pg: Path  # PostgreSQL araçlarının klasörü (pg_restore.exe)
    kapi: int
    sahip: str  # şema sahibi (kümenin süper kullanıcısı)
    sifre: str
    arka_uc: Path  # uygulamanın kodu: göç klasörü (yedek bu sürümden yeni mi) ve denetim kaydı (uygulama.denetim)
    calistir: Callable[..., str]  # başlatıcının komut çalıştırıcısı: çıktı günlüğe, başarısızsa hata
    ortam: Callable[[dict[str, str]], dict[str, str]]  # başlatıcının alt süreç ortamı (dışarıdan PG*, PYTHON* sızmaz)
    durdur: Callable[[], None]
    guvenlik_yedegi_al: Callable[[], Path]
    kurulum: Callable[[str], None]  # verilen veritabanında göçler + uygulama hesabının yetkileri
    ac: Callable[[], None]
    ad: str = "parity"
    zaman: str = field(default_factory=lambda: f"{datetime.now():%Y%m%d_%H%M%S}")

    @property
    def yan(self) -> str:
        return f"{self.ad}_geri_donus"

    @property
    def onceki(self) -> str:
        return f"{self.ad}_onceki_{self.zaman}"

    def _baglan(self, vt: str = "postgres"):  # type: ignore[no-untyped-def]
        import psycopg  # paketteki kütüphane (başlatıcı gibi gerektiğinde yüklenir)

        return psycopg.connect(host="127.0.0.1", port=self.kapi, user=self.sahip, password=self.sifre, dbname=vt, autocommit=True,
                               connect_timeout=15)

    def _ad_degistir(self, bag, eski: str, yeni: str) -> None:  # type: ignore[no-untyped-def]
        """Veritabanının adını değiştirir; ona bağlı kalmış oturumlar (ör. kapanan sunucunun) kesilir, kısa süre yeniden denenir."""
        from psycopg import errors, sql

        for deneme in range(40):
            bag.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()", (eski,))
            try:
                bag.execute(sql.SQL("ALTER DATABASE {} RENAME TO {}").format(sql.Identifier(eski), sql.Identifier(yeni)))
                return
            except errors.ObjectInUse:
                if deneme == 39:
                    raise
                time.sleep(0.25)

    def _sil(self, vt: str) -> None:
        from psycopg import sql

        with self._baglan() as bag:
            bag.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(vt)))

    def sunucuyu_durdur(self) -> None:
        self.durdur()

    def guvenlik_yedegi(self) -> Path:
        return self.guvenlik_yedegi_al()

    def yukle(self, yedek: Path) -> None:
        from psycopg import sql

        self.yan_sil()  # yarıda kalmış bir denemeden kalan
        with self._baglan() as bag:
            bag.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(self.yan)))
        self.calistir([self.pg / "pg_restore.exe", "-h", "127.0.0.1", "-p", str(self.kapi), "-U", self.sahip, "-d", self.yan,
                       "--no-owner", "--no-privileges", "--exit-on-error", yedek], ad="yedek yükleme", sure=1800,
                      ortam=self.ortam({"PGPASSWORD": self.sifre}))
        with self._baglan(self.yan) as bag:
            if bag.execute("SELECT to_regclass('public.sema_gocleri') IS NULL").fetchone()[0]:
                raise AsamaHatasi("parity_yedegi_degil")
            yedekteki = bag.execute("SELECT coalesce(max(surum), 0) FROM sema_gocleri").fetchone()[0]
        if yedekteki > self._bilinen_son_goc():
            raise AsamaHatasi("yeni_surum")

    def _uygulama_yolu(self) -> None:
        """Uygulamanın kendi kodu (göç düzeni, denetim kaydı) içe aktarılabilsin: başlatıcının şifre yenilemesi gibi."""
        if str(self.arka_uc) not in sys.path:
            sys.path.insert(0, str(self.arka_uc))

    def _bilinen_son_goc(self) -> int:
        self._uygulama_yolu()
        from uygulama import goc  # noqa: PLC0415 (paketin kendi kodu)

        goclar = goc.goclari_oku(self.arka_uc / "gocler")
        return goclar[-1].surum if goclar else 0

    def hazirla(self, yedek: Path, guvenlik: Path) -> None:
        self.kurulum(self.yan)
        self._uygulama_yolu()
        from uygulama import denetim  # noqa: PLC0415

        with self._baglan(self.yan) as bag:
            denetim.yaz(bag, GERI_DONUS_EYLEMI, nesne="veritabani",
                        ayrinti={"yedek": yedek.name, "guvenlik_yedegi": guvenlik.name, "kaynak": "masaustu_baslatici"})

    def yan_sil(self) -> None:
        self._sil(self.yan)

    def yer_degistir(self) -> None:
        with self._baglan() as bag:
            self._ad_degistir(bag, self.ad, self.onceki)
            try:
                self._ad_degistir(bag, self.yan, self.ad)
            except Exception:
                self._ad_degistir(bag, self.onceki, self.ad)
                raise

    def geri_al(self) -> None:
        basarisiz = f"{self.ad}_basarisiz_{self.zaman}"
        with self._baglan() as bag:
            self._ad_degistir(bag, self.ad, basarisiz)
            try:
                self._ad_degistir(bag, self.onceki, self.ad)
            except Exception:
                self._ad_degistir(bag, basarisiz, self.ad)
                raise
        try:
            self._sil(basarisiz)
        except Exception:  # noqa: BLE001 — zararsız: yüklenen yedeğin kopyası, dosyası duruyor
            gunluk.warning("açılamayan yedeğin veritabanı silinemedi: %s", basarisiz, exc_info=True)

    def sunucuyu_ac(self) -> None:
        self.ac()

    def onceki_sil(self) -> None:
        self._sil(self.onceki)
