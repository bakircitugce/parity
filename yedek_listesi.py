"""
Yedek listesi ve geri dönüş yazıları (T-73) — masaüstü başlatıcısının "Yedekten geri dön" penceresi ve sessiz kip bunları kullanır.

Saf: klasöre yalnız okumak için bakar, veritabanına dokunmaz. Pencerede görünen her yazı buradan gelir ki test edilebilsin; pencere
(geri_donus_penceresi.py) yalnız gösterir, işi geri_donus.py yapar.

- Yedek adı: parity_<tür>_<yyyy-aa-gg_ssddss>.dump (baslat.pyw yedek_al ve kutu/yedek_al.ps1 aynı adı verir). Tür: elle · otomatik
  (kapanışta günde bir) · guncelleme (sürüm değişince) · geri_donus_oncesi (geri dönüşten hemen önce alınan, o anki hâl).
- Bu kalıba uymayan .dump dosyası da listelenir (ör. eski bilgisayardan kopyalanmış yedek): zamanı dosyanın değişme zamanı, türü
  "Başka yedek". Liste en yeni üstte; aynı zamanlı iki yedekten adı büyük olan üstte — sıra her açılışta aynı kalır.
- Zaman, adındaki zamandır (bilgisayarın yerel saati; yedek_al öyle adlandırır).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

_AD = re.compile(r"^parity_(?P<tur>[a-z_]+)_(?P<zaman>\d{4}-\d{2}-\d{2}_\d{6})\.dump$")
TUR_ADLARI = {"elle": "Elle alınan", "otomatik": "Günlük (otomatik)", "guncelleme": "Güncelleme öncesi",
              "geri_donus_oncesi": "Geri dönüş öncesi"}
BASKA_YEDEK = "Başka yedek"

# Pencerenin sabit yazıları (tek yerde; pencere bunları gösterir)
PENCERE_BASLIGI = "Yedekten geri dön"
PENCERE_ACIKLAMASI = ("Geri dönmek istediğiniz yedeği seçin. En yeni yedek en üsttedir. Seçtiğiniz yedeğin anından sonra yapılan "
                      "işler Parity'de görünmez olur; önce şu anki hâlin güvenlik yedeği alınır.")
BOS_LISTE = ("Bu bilgisayarda henüz yedek yok. Yedekler Parity kapanırken günde bir kez kendiliğinden alınır; "
             "'Yedek al' düğmesiyle de alınabilir.")
SECIM_YOK = "Önce listeden bir yedek seçin."
DUGME_GERI_DON, DUGME_VAZGEC, DUGME_KAPAT = "Geri dön", "Vazgeç", "Kapat"
BEKLEME_BASLIGI = "Yedekten geri dönülüyor"
BEKLEME = "Birkaç dakika sürebilir; bu sırada Parity kapalıdır. Pencereyi kapatmayın."
SURUYOR = "Yedekten geri dönüş sürüyor; bitince kapatabilirsiniz."
OLMADI_BASLIGI = "Yedekten geri dönülemedi"

_NEDENLER = {
    "sunucu": "Parity durdurulamadığı için geri dönülmedi.",
    "guvenlik_yedegi": "Şu anki hâlin güvenlik yedeği alınamadığı için geri dönülmedi (disk dolu olabilir).",
    "yukleme": "Yedek dosyası okunamadı: dosya bozuk ya da yarım.",
    "parity_yedegi_degil": "Bu dosya bir Parity yedeği değil.",
    "yeni_surum": "Bu yedek daha yeni bir Parity sürümünden alınmış; önce Parity'yi güncelleyin.",
    "goc": "Yedek bu Parity sürümüne uyarlanamadı.",
    "yer_degistirme": "Yedekteki veriler yerine konamadı.",
    "acilis": "Parity yedekteki verilerle açılamadı.",
}


@dataclass(frozen=True)
class Yedek:
    yol: Path
    zaman: datetime
    tur: str  # elle · otomatik · guncelleme · geri_donus_oncesi · "" (adı kalıba uymayan)
    boyut: int  # bayt

    @property
    def tur_adi(self) -> str:
        return TUR_ADLARI.get(self.tur, BASKA_YEDEK)


def bilgi(yol: Path) -> Yedek:
    """Tek yedek dosyasının bilgisi: tür ve zaman adından; ad kalıba uymuyorsa zaman dosyanın değişme zamanı, tür boş."""
    durum = yol.stat()
    eslesme = _AD.match(yol.name)
    if eslesme:
        try:
            return Yedek(yol, datetime.strptime(eslesme["zaman"], "%Y-%m-%d_%H%M%S"), eslesme["tur"], durum.st_size)
        except ValueError:  # ör. 13. ay: kalıba benziyor ama tarih değil
            pass
    return Yedek(yol, datetime.fromtimestamp(durum.st_mtime).replace(microsecond=0), "", durum.st_size)


def listele(klasor: Path) -> list[Yedek]:
    """Klasördeki yedekler, en yeni üstte. Klasör yoksa boş liste."""
    if not klasor.is_dir():
        return []
    yedekler = [bilgi(yol) for yol in klasor.glob("*.dump") if yol.is_file()]
    return sorted(yedekler, key=lambda y: (y.zaman, y.yol.name), reverse=True)


def secilen(yedekler: list[Yedek], secim: tuple[int, ...]) -> Yedek | None:
    """Listedeki seçimin yedeği (liste kutusu yedekleri listele'nin sırasıyla gösterir); seçim yoksa None."""
    return yedekler[secim[0]] if secim and 0 <= secim[0] < len(yedekler) else None


def boyut_metni(bayt: int) -> str:
    """Dosya boyutu, Türkçe yazımla: 800 bayt · 12 KB · 1,2 MB · 1,5 GB."""
    if bayt < 1024:
        return f"{bayt} bayt"
    if bayt < 1024 ** 2:
        return f"{round(bayt / 1024)} KB"
    if bayt < 1024 ** 3:
        return f"{bayt / 1024 ** 2:.1f} MB".replace(".", ",")
    return f"{bayt / 1024 ** 3:.1f} GB".replace(".", ",")


def satir_metni(yedek: Yedek) -> str:
    """Listedeki satır: "04.10.2026 18:00 · Günlük (otomatik) · 1,2 MB"."""
    return f"{yedek.zaman:%d.%m.%Y %H:%M} · {yedek.tur_adi} · {boyut_metni(yedek.boyut)}"


def onay_metni(yedek: Yedek) -> str:
    """Onay sorusu: ne olacağını açıkça söyler (hangi an, ne görünmez olur, güvenlik yedeği, süre)."""
    return (f"Şu anki veriler bu yedeğin anına döner: {yedek.zaman:%d.%m.%Y %H:%M} ({yedek.tur_adi}).\n\n"
            "O andan sonra yapılan işler (yüklenen dosyalar, karşılaştırmalar, teyitler, onaylar) Parity'de görünmez olur. "
            "Giriş şifreleri de o anki şifrelerdir.\n\n"
            "Önce şu anki hâlin güvenlik yedeği alınır; gerekirse ona da geri dönebilirsiniz. İşlem birkaç dakika sürer, "
            "bu sırada Parity kapalıdır.\n\nDevam edilsin mi?")


def basari_metni(yedek: Yedek, guvenlik: Path) -> str:
    """Geri dönüş bitince."""
    return (f"Yedekten geri dönüldü: veriler {yedek.zaman:%d.%m.%Y %H:%M} anına döndü. "
            f"Geri dönüşten önceki hâl de saklandı: {guvenlik.name}")


def neden_metni(asama: str, veri_yerinde: bool, sunucu_acik: bool, guvenlik: str = "") -> str:
    """Geri dönüş olmadıysa: neden (hangi adımda kaldı) + verinin ve Parity'nin şu anki durumu, sade cümleyle."""
    neden = _NEDENLER.get(asama, "Yedekten geri dönülemedi.")
    if not veri_yerinde:
        yer = f": {guvenlik}" if guvenlik else ""
        return (f"{neden} Önceki verileriniz kaybolmadı, güvenlik yedeğinde duruyor{yer}. Parity'yi kapatıp yeniden açın; "
                "düzelmezse destek isteyin.")
    if not sunucu_acik:
        return f"{neden} Verileriniz olduğu gibi duruyor, ama Parity yeniden açılamadı: Parity'yi kapatıp yeniden açın."
    return f"{neden} Verileriniz olduğu gibi duruyor; Parity eskisi gibi çalışıyor."
