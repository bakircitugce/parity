"""
Kapanmış günü yeniden açma (T-106; Tuğçe 03.10: "Yeniden açıp ekstreyi koyuyorum; yetki sınırlaması olmaksızın tanımlı mutabakatı yapan
kişiler ekstre koyabilir"). Geç gelen ekstreyle kapanmış günü tamamlamanın yolu: gün açılır, ekstre eklenir, yeniden karşılaştırılır ve
yeniden onaylanır. Okuma tarafı (eski kapanışın indirmesi, önceki kapanışlar) kapanislar.py'de; adres yeniden_acma_api.py'de.

- Kim: mutabakatı yapan tanımlı kullanıcılar — hazırlayan ve yönetici (adresin YAZAN'ı; dosya yükleme ve teyitle aynı). Öteki roller 403.
  Ayar gun_yeniden_acma (göç 0027, varsayılan kapalı) kapalıyken 403 yeniden_acma_kapali — öteki denetimlerden önce.
- Neden zorunlu: baştaki / sondaki boşluk atılır; boşluk sayılmadan en az 10, en çok 500 karakter (422 neden_gecersiz). Ekran aynı kuralı
  kullanır (arayuz/src/gun/yenidenAcma.ts nedenGecerliMi); veritabanı da denetler (göç 0027 CHECK).
- Kişinin GÖRDÜĞÜ kapanış yeniden açılır: istek ekrandaki çalıştırmanın numarasını taşır; kilit altında günün geçerli çalıştırmasıyla
  karşılaştırılır, değiştiyse 409 sonuc_degisti (onaylar.gorulen_mi — onay ve geri göndermenin deseni). Gün kapalı değilse 409
  gun_kapali_degil (ör. başka bir sekmede az önce açıldı).
- Tek işlem: gün kilitlenir (gunu_kilitle, T-28) → kapalı mı / görülen mi → kapanış anının görüntüsü yazılır (gun_yeniden_acma: günün
  teyidi, belge seçimleri, dosyaları, kredi / döviz beyanı — gün kapalıyken değişemedikleri için bu an kapanış anıdır) → çalıştırma
  geçersiz olur (nedeni "yeniden açıldı: <neden>", gun_durumu.calismayi_bozar; onayları o çalıştırmanın tarihçesinde kalır) → denetim
  kaydı gun_yeniden_acildi {neden, eski_calisma, sonraki_kapali_gunler}. Kaydetme (commit) çağıranın işidir.
- Teyit DÜŞMEZ (dosyalar değişmedi): geç ekstre eklenince bugünkü kuralla düşer (gun_durumu.gunu_boz, DOSYA_DEGISTI) — ekran "yeniden
  işaretleyin" der. Ret denetim kaydına yazılmaz (onay retleri gibi).
- Aynı ayın sonraki kapanmış günlerine dokunulmaz: yeniden açma dosya değiştirmez, geç ekstre eklenince de calistirma.sonraki_gunleri_yenile
  kapanmış günü atlar. Listesi ekrandaki soruda ve denetim kaydında — sessiz değil.
"""

from __future__ import annotations

import re

import psycopg
from psycopg.types.json import Jsonb

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from .gun import Gun
from .gun_durumu import calismayi_bozar, gecerli_calisma, gecerli_oklar, gun_kapali_mi, gunu_kilitle
from .islem_saklama import BEYAN_LISTELERI
from .islem_sorgular import beyan_bolumu
from .kapanislar import sonraki_kapali_gunler, yeniden_acma_acik_mi
from .onaylar import gorulen_mi
from .sorgular import gun_dosyalari, secimler

NEDEN_EN_AZ = 10  # boşluk sayılmadan
NEDEN_EN_COK = 500
_BOSLUK = re.compile(r"\s")


def neden_coz(neden: str) -> str:
    """Nedenin kaydedilecek hâli (baştaki / sondaki boşluk atılmış); kural dışıysa 422 neden_gecersiz."""
    metin = neden.strip()
    if len(metin) > NEDEN_EN_COK or len(_BOSLUK.sub("", metin)) < NEDEN_EN_AZ:
        raise UygulamaHatasi(422, "neden_gecersiz",
                             f"Neden boşluk sayılmadan en az {NEDEN_EN_AZ}, en çok {NEDEN_EN_COK} karakter olmalı")
    return metin


def kapanis_goruntusu(bag: psycopg.Connection, gun: Gun) -> dict[str, object]:
    """Kapalı günün güne bağlı parçaları (raporun ve kanıt paketinin ekran sorgularıyla AYNI biçimi): oklar · secimler · dosyalar ·
    beyanlar. Eski kapanışın raporu bunlarla kurulur (rapor/veri.topla); çalıştırmaya bağlı parçalar çalıştırmanın kaydında."""
    return {"oklar": gecerli_oklar(bag, gun), "secimler": secimler(bag, gun), "dosyalar": gun_dosyalari(bag, gun),
            "beyanlar": {liste: beyan_bolumu(bag, gun, liste) for liste in BEYAN_LISTELERI}}


def yeniden_ac(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, neden: str, adres: str = "", *, gorulen_calisma: int) -> int:
    """Kapanmış günü yeniden açar (modül açıklaması); geçersiz kılınan çalıştırmanın numarası. Kaydetme çağıranın işidir."""
    if not yeniden_acma_acik_mi(bag):
        raise UygulamaHatasi(403, "yeniden_acma_kapali", "Kapanmış gün yeniden açılamaz: ayar kapalı (Yönetim → Ayarlar)")
    metin = neden_coz(neden)
    gunu_kilitle(bag, gun)  # T-28: kapanış denetimi ile geçersiz kılma arasına başka bir işlem giremesin
    calisma = gecerli_calisma(bag, gun)
    if calisma is None or not gun_kapali_mi(bag, gun):
        raise UygulamaHatasi(409, "gun_kapali_degil", "Bu gün kapalı değil; yeniden açılacak bir kapanış yok")
    gorulen_mi(calisma, gorulen_calisma)
    sonraki = sonraki_kapali_gunler(bag, gun)
    bag.execute("INSERT INTO gun_yeniden_acma (sirket_id, tarih, calisma_id, neden, acan_id, kapanis) VALUES (%s, %s, %s, %s, %s, %s)",
                (gun.sirket_id, gun.tarih, calisma, metin, kullanici.id, Jsonb(kapanis_goruntusu(bag, gun))))
    calismayi_bozar(bag, gun, f"yeniden açıldı: {metin}")
    denetim.yaz(bag, "gun_yeniden_acildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=gun.etiket,
                ayrinti={**gun.denetim(), "neden": metin, "eski_calisma": calisma, "sonraki_kapali_gunler": sonraki}, adres=adres)
    return calisma
