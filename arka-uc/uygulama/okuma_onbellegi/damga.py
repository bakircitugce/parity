"""
Okuma önbelleğinin sürüm damgası (T-58) — okumayı etkileyen her şey tek bir özette; biri değişince bütün kayıtlar eski sayılır.

Damganın parçaları:
- ONBELLEK_SURUMU: elle artırılır — kayıt biçimi değişince ya da aşağıdakilerin göremediği bir şey okumayı değiştirince.
- Okuma kodunun özeti (`okuma_kodu_ozeti`): okuma yolundaki modüllerin dosya özetlerinden tek özet — okuyucular/ paketinin ve bu paketin
  bütün dosyaları + okuyucuların dayandığı modüller (_DAYANAKLAR: tespit kuralları dosya_turu, metin, para, iban, takvim, eslesme,
  hatalar). Okuyucu kodu değişip sürümü artırılmasa da kayıtlar eskir. 🔴 04.10: QNB okuyucusu 2 sayfalı ekstrede 1. sayfanın
  "Sayfa: 1/2" dipnotunda durup 2. sayfayı okumuyordu (yanlış kapanış); düzeltme gelince önbellekteki eski okuma kullanılsaydı düzeltme o
  dosyalarda hiç devreye girmezdi. mutabakat/hazirlik.py burada yok: belgeden saf okuma (önbelleğe giren) saf.py'dedir, hazirlik.py'de
  kalanlar her okumada yeniden yapılır. Kapsamın eksiksiz olduğunu testler/test_okuma_onbellegi_damga.py içe aktarmalardan ölçer.
  🔴 Özetler SÜREÇ AÇILIRKEN bir kez alınır, okuyucular o an yüklenir: sunucu çalışırken depo güncellenirse (git pull) bellekteki eski kod
  eski damgayla yazmaya devam eder; yeni kod yeniden başlatınca yeni damgayla okur.
- Okuyucuların ad/sürüm listesi (ekstrenin `okuyucu` alanı da bundan).
- Kitaplık sürümleri (openpyxl, xlrd, pypdf, pypdfium2, pillow, olefile) ve Python'un ana sürümü — süreç açılırken.
- Görüntüden okuma aracı: Tesseract'ın sürüm çıktısı, dil dosyalarının (tur, eng, osd) içerik özetleri, çözünürlük; araç yoksa "yok".
  Araç süreç dışında çalıştığı için her damgada yeniden bakılır (aracın ve dil dosyalarının yolu, boyu, zamanı değişmedikçe sürüm ve
  özetler yeniden hesaplanmaz).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import pkgutil
import subprocess
import sys
import threading
from importlib import metadata
from pathlib import Path

from ..okuyucular import ekstre, ocr, pdf

ONBELLEK_SURUMU = 1
_UYGULAMA = Path(__file__).resolve().parents[1]
_DAYANAKLAR = ("okuyucular", "dosya_turu", "metin", "para", "iban", "takvim", "eslesme", "hatalar",
               "talimat", "talimat.zarf", "talimat.okuma", "talimat.okuma_doviz")  # T-197: tür tespiti (dosya_turu) talimat paketine dayanır; "okuyucular", "talimat": paketin __init__.i
_KITAPLIKLAR = ("openpyxl", "xlrd", "pypdf", "pypdfium2", "pillow", "olefile")
_DILLER = ("tur", "eng", "osd")


def _dosya_ozeti(yol: Path) -> str:
    return hashlib.sha256(yol.read_bytes()).hexdigest()


def kod_dosyalari() -> dict[str, Path]:
    """Damgaya giren kod dosyaları (modül adı → dosya). Okuyucu modülleri önce yüklenir (tembel içe aktarılanlar dahil): damganın
    özetlediği kod, sürecin çalıştıracağı koddur. Bu paketin dosyaları içe aktarılmadan alınır (döngü olmasın)."""
    dosyalar: dict[str, Path] = {}
    for bilgi in pkgutil.iter_modules([str(_UYGULAMA / "okuyucular")]):
        modul = importlib.import_module(f"uygulama.okuyucular.{bilgi.name}")
        dosyalar[modul.__name__] = Path(str(modul.__file__))
    for yol in (_UYGULAMA / "okuma_onbellegi").glob("*.py"):
        dosyalar["uygulama.okuma_onbellegi" + ("" if yol.stem == "__init__" else f".{yol.stem}")] = yol
    for ad in _DAYANAKLAR:
        modul = importlib.import_module(f"uygulama.{ad}")
        dosyalar[modul.__name__] = Path(str(modul.__file__))
    return dict(sorted(dosyalar.items()))


def okuyucu_listesi() -> list[str]:
    """Bilinen okuyucuların "ad/sürüm" listesi: üç kayıt listesi + modül başındaki AD/SURUM (ör. mt940)."""
    adlar = {f"{o.ad}/{o.surum}" for o in (*ekstre.okuyucular(), *pdf.okuyucular(), *pdf.ocr_okuyucular())}
    for ad in kod_dosyalari():
        modul = sys.modules.get(ad)
        if modul is not None and hasattr(modul, "AD") and hasattr(modul, "SURUM"):
            adlar.add(f"{modul.AD}/{modul.SURUM}")
    return sorted(adlar)


def _kitapliklar() -> dict[str, str]:
    surumler = {"python": f"{sys.version_info[0]}.{sys.version_info[1]}"}
    for ad in _KITAPLIKLAR:
        try:
            surumler[ad] = metadata.version(ad)
        except metadata.PackageNotFoundError:
            surumler[ad] = "yok"
    return surumler


# Süreç açılırken bir kez (dosya başı): kod dosyalarının özetleri, okuyucu listesi, kitaplıklar
KOD_DOSYALARI: dict[str, str] = {ad: _dosya_ozeti(y) for ad, y in kod_dosyalari().items()}
_OKUMA_KODU_OZETI = hashlib.sha256(json.dumps(KOD_DOSYALARI, sort_keys=True).encode("ascii")).hexdigest()
_SABIT: dict[str, object] = {"onbellek": ONBELLEK_SURUMU, "okuyucular": okuyucu_listesi(), "kitapliklar": _kitapliklar()}


def okuma_kodu_ozeti() -> str:
    """Okuma yolundaki bütün kodun tek özeti (süreç açılırken alınan dosya özetlerinden; dosya başı). Okuyucunun kaynağı değişince değişir."""
    return _OKUMA_KODU_OZETI
_ocr_kilidi = threading.Lock()
_arac_dizinleri: dict[str, Path | None] = {}  # komut → aracın kendi dil klasörü (TESSDATA_PREFIX yokken)
_ocr_son: tuple[tuple[object, ...], dict[str, object]] | None = None  # (imza, damga)


def _aracin_dil_dizini(komut: str) -> Path | None:
    """TESSDATA_PREFIX yokken aracın bildirdiği klasör ('List of available languages in "…/tessdata/" (3):')."""
    try:
        cikti = subprocess.run([komut, "--list-langs"], capture_output=True, env=ocr._ortam(), timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    metin = (cikti.stdout + cikti.stderr).decode("utf-8", "replace")
    return Path(metin.split('"')[1]) if metin.count('"') >= 2 else None


def _dil_dizini(komut: str) -> Path | None:
    """Okumanın kullandığı dil dosyaları klasörü — ocr._ortam'la aynı kural (okuma da o ortamla çalışır)."""
    onek = ocr._ortam().get("TESSDATA_PREFIX")
    if onek:
        return Path(onek)
    if komut not in _arac_dizinleri:
        _arac_dizinleri[komut] = _aracin_dil_dizini(komut)
    return _arac_dizinleri[komut]


def _imza(komut: str, dizin: Path | None) -> tuple[object, ...]:
    """Aracın ve dil dosyalarının yolu, boyu ve değişme zamanı: değişmedikçe sürüm ve özetler yeniden hesaplanmaz."""
    yollar = [Path(komut), *((dizin / f"{d}.traineddata") for d in _DILLER)] if dizin else [Path(komut)]
    return tuple((str(y), *((y.stat().st_size, y.stat().st_mtime_ns) if y.is_file() else (None, None))) for y in yollar)


def _ocr_hesapla(komut: str, dizin: Path | None) -> dict[str, object]:
    """Aracın kimliği İÇERİKTEN: sürüm çıktısının tamamı (Tesseract, leptonica ve görüntü kitaplıklarının sürümleri, işlemci
    özellikleri) ve dil dosyalarının özetleri. Kurulum yolu girmez: aynı araç başka klasöre taşınınca kayıtlar boşuna eskimesin."""
    try:
        cikti = subprocess.run([komut, "--version"], capture_output=True, env=ocr._ortam(), timeout=30)
        surum = [s.strip() for s in (cikti.stdout + cikti.stderr).decode("utf-8", "replace").splitlines() if s.strip()]
    except (OSError, subprocess.TimeoutExpired) as hata:
        surum = [f"calismadi:{type(hata).__name__}"]
    diller = {d: _dosya_ozeti(dizin / f"{d}.traineddata") if dizin and (dizin / f"{d}.traineddata").is_file() else "yok" for d in _DILLER}
    return {"surum": surum, "diller": diller, "dpi": ocr.DPI, "dil": ocr.DIL}


def ocr_damgasi() -> dict[str, object]:
    """Görüntüden okuma aracının damgası (araç yoksa {"arac": "yok"})."""
    global _ocr_son
    komut = ocr.tesseract_komutu()
    if komut is None:
        return {"arac": "yok"}
    with _ocr_kilidi:
        dizin = _dil_dizini(komut)
        imza = (komut, str(dizin), _imza(komut, dizin))
        if _ocr_son is None or _ocr_son[0] != imza:
            _ocr_son = (imza, _ocr_hesapla(komut, dizin))
        return dict(_ocr_son[1])


def damga() -> str:
    """Bugünkü sürüm damgası (64 haneli onaltılık özet)."""
    parcalar = {**_SABIT, "kod": okuma_kodu_ozeti(), "ocr": ocr_damgasi()}
    return hashlib.sha256(json.dumps(parcalar, sort_keys=True, ensure_ascii=True).encode("ascii")).hexdigest()
