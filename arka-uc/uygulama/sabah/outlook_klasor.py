"""
Outlook'ta posta kutusunun ve klasörün bulunması (T-135) — yalnız özellik okunur ve koleksiyon gezilir; hiçbir şey değişmez.

Sıra:
1. OUTLOOK_POSTA_KUTUSU boş → kişinin kendi gelen kutusu: Namespace.GetDefaultFolder(6). Klasör yolu verildiyse yol kutunun kökünden
   (gelen kutusunun üstü) izlenir.
2. Dolu → önce Namespace.Folders'ta (profildeki kutuların kök klasörleri) adı eşleşen kutu aranır. Gelen kutusu kutunun deposundan
   alınır: Store.GetDefaultFolder(6) — dilden bağımsız ("Gelen Kutusu" / "Inbox" adına bakılmaz).
3. Profilde yoksa → CreateRecipient(ad).Resolve() + Namespace.GetSharedDefaultFolder(alıcı, 6): kutu Outlook'a eklenmemiş ama izin var.
Neden Folders ÖNCE: IT bir kişiye ortak kutuda "tam erişim" verince Exchange kutuyu o kişinin Outlook'una kendiliğinden ekler; klasör
ağacının tamamı Namespace.Folders'ta görünür, alt klasörler de okunur. GetSharedDefaultFolder ise yalnız varsayılan klasörü güvenle verir
(alt klasörleri önbellekli kipte okunamayabilir; kökü izin yalnız gelen kutusu içinse hiç okunamaz) ve adın adres defterinde çözülmesini
ister. Tuğçe'nin betiği gelince hangisini kullandığına bakılır (sabah/__init__.py varsayım 2); iki yol da ayarla seçilir, kod değişmez.

Klasör yolu (OUTLOOK_KLASORU): kökten, "/" ya da "\\" ile ayrılmış parçalar, Outlook'un klasör listesinde göründüğü gibi ("Gelen
Kutusu/Bankalar"); adlar büyük-küçük harf ve Türkçe İ/ı farkı gözetmeden eşleşir. Bulunamayan parça sırasıyla söylenir — adı değil
(günlüğe kutu ya da kişi adı yazılmaz).
COM hataları pywintypes.com_error'dır; pywin32 olmadan da yüklenebilsin diye türüyle değil genel olarak yakalanır, kendi koduna çevrilir.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from typing import Any, TypeVar

from .kaynak import OUTLOOK_ACILAMADI, POSTA_KLASORU_YOK, POSTA_KUTUSU_YOK, PostaHatasi

OL_GELEN_KUTUSU = 6  # olFolderInbox
T = TypeVar("T")


def hata_adi(hata: BaseException) -> str:
    """COM hatasının günlüğe yazılabilen kısa adı: tür + HRESULT. Metni yazılmaz (klasör, kutu ya da kişi adı taşıyabilir)."""
    kod = getattr(hata, "hresult", None)
    if kod is None and hata.args and isinstance(hata.args[0], int):
        kod = hata.args[0]
    return type(hata).__name__ + (f" {kod}" if kod is not None else "")


def cagir(is_: Callable[[], T], kod: str, mesaj: str) -> T:
    """COM çağrısı; hata verirse PostaHatasi(kod). Mesaj günlüğe gider: içinde ad ya da adres olmaz."""
    try:
        return is_()
    except PostaHatasi:
        raise
    except Exception as hata:  # noqa: BLE001 — pywintypes.com_error (bkz. dosya başı)
        raise PostaHatasi(kod, f"{mesaj} ({hata_adi(hata)})") from None


def ad_esit(a: str, b: str) -> bool:
    """Klasör / kutu adı eşit mi: büyük-küçük harf, baştaki-sondaki boşluk ve Türkçe "İ"nin noktası gözetilmez."""
    def sade(metin: str) -> str:
        return unicodedata.normalize("NFKC", metin).strip().casefold().replace("̇", "")
    return sade(a) == sade(b)


def yol_parcalari(yol: str) -> list[str]:
    """"Gelen Kutusu/Bankalar" → ["Gelen Kutusu", "Bankalar"]; boş parçalar atılır."""
    return [p.strip() for p in re.split(r"[\\/]", yol or "") if p.strip()]


def _cocugu_bul(klasor: Any, ad: str) -> Any | None:
    """Klasörün (ya da ad alanının) alt klasörlerinden adı eşleşen; yoksa None. Koleksiyon 1'den sayılır (COM)."""
    koleksiyon = klasor.Folders
    for sira in range(1, int(koleksiyon.Count) + 1):
        cocuk = koleksiyon.Item(sira)
        if ad_esit(str(cocuk.Name), ad):
            return cocuk
    return None


def _yolu_izle(kok: Any, parcalar: list[str]) -> Any:
    klasor = kok
    for sira, ad in enumerate(parcalar, start=1):
        bulunan = cagir(lambda k=klasor, a=ad: _cocugu_bul(k, a), POSTA_KLASORU_YOK, f"klasör yolunun {sira}. parçası okunamadı")
        if bulunan is None:
            raise PostaHatasi(POSTA_KLASORU_YOK, f"klasör yolunun {sira}. parçası bulunamadı (OUTLOOK_KLASORU)")
        klasor = bulunan
    return klasor


def _ortak_gelen_kutusu(ns: Any, ad: str) -> Any:
    """Profilde olmayan kutunun gelen kutusu (GetSharedDefaultFolder); ad adres defterinde çözülmeli, izin olmalı."""
    alici = cagir(lambda: ns.CreateRecipient(ad), POSTA_KUTUSU_YOK, "posta kutusu adı çözülemedi")
    if not cagir(lambda: bool(alici.Resolve()), POSTA_KUTUSU_YOK, "posta kutusu adı çözülemedi"):
        raise PostaHatasi(POSTA_KUTUSU_YOK, "posta kutusu Outlook'ta yok ve adres defterinde bulunamadı (OUTLOOK_POSTA_KUTUSU)")
    return cagir(lambda: ns.GetSharedDefaultFolder(alici, OL_GELEN_KUTUSU), POSTA_KUTUSU_YOK,
                 "ortak kutunun gelen kutusu açılamadı (izin yok ya da kutu kapalı)")


def klasoru_bul(ns: Any, posta_kutusu: str, klasor_yolu: str) -> Any:
    """Ayarlara göre e-postaların okunacağı Outlook klasörü (bkz. dosya başı: sıra ve nedeni)."""
    parcalar = yol_parcalari(klasor_yolu)
    if not posta_kutusu.strip():
        gelen = cagir(lambda: ns.GetDefaultFolder(OL_GELEN_KUTUSU), OUTLOOK_ACILAMADI, "kendi gelen kutusu açılamadı")
        if not parcalar:
            return gelen
        return _yolu_izle(cagir(lambda: gelen.Parent, POSTA_KLASORU_YOK, "posta kutusunun kökü okunamadı"), parcalar)
    kok = cagir(lambda: _cocugu_bul(ns, posta_kutusu), OUTLOOK_ACILAMADI, "Outlook'taki posta kutuları listelenemedi")
    if kok is not None:
        if parcalar:
            return _yolu_izle(kok, parcalar)
        return cagir(lambda: kok.Store.GetDefaultFolder(OL_GELEN_KUTUSU), POSTA_KUTUSU_YOK, "posta kutusunun gelen kutusu açılamadı")
    gelen = _ortak_gelen_kutusu(ns, posta_kutusu.strip())
    if not parcalar:
        return gelen
    kok = cagir(lambda: gelen.Parent, POSTA_KLASORU_YOK, "ortak kutunun kökü okunamadı (izin yalnız gelen kutusu için olabilir)")
    return _yolu_izle(kok, parcalar)
