"""
Portal sekmesi (T-220) — açık bir tarayıcı sekmesine bağlanır, içindeki çerçeveleri (iframe) bulur ve yardımcı betiği o çerçevede
çalıştırır.

Portalın fatura formu ana sayfanın içindeki ayrı bir çerçevede açılır; betik doğru çerçevede çalışmazsa formu göremez. Bu yüzden
her çerçevenin kendi "çalışma ortamı" izlenir (tarayıcı bunları olay olarak bildirir) ve komut istenen ortama gönderilir.

- Betik sayfaya KALICI bir şey bırakmaz: her komutta yardımcı (yardimci.js + izgara.js + iade_satiri.js + kaydet.js + harita.js) tek bir kapalı işlevin içinde gönderilir,
  iş bitince geriye yalnız dönen değer kalır. Portalın kendi değişkenlerine dokunulmaz.
- Sayfa tarayıcı uyarısı (alert / confirm) açarsa betik orada bekler; komut `tarayici_uyarisi` ile kesilir, pencere İNSANA kalır —
  Parity uyarıyı kendisi kapatmaz (ne dediğini insan görmeli).
- Odak öykünmesi açılır: tarayıcı penceresi arkada kalsa da alanlara girip çıkma olayları gerçek kullanımdaki gibi oluşur.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .cdp import Cdp, CdpHatasi, WebSoket

_KLASOR = Path(__file__).parent
_BETIKLER = ("yardimci.js", "izgara.js", "iade_satiri.js", "kaydet.js", "harita.js")


def betik_kaynagi() -> str:
    """Sayfaya gönderilen yardımcının bütün kaynağı (her çağrıda diskten: geliştirirken sunucuyu yeniden başlatmak gerekmesin)."""
    return "\n".join((_KLASOR / ad).read_text(encoding="utf-8") for ad in _BETIKLER)


@dataclass(frozen=True)
class Cerceve:
    """Bir çerçevenin çalışma ortamı: `ortam` komutun gideceği numara; `ust` boşsa ana sayfadır."""

    ortam: int
    kimlik: str
    ust: str
    ad: str
    adres: str


class Sayfa:
    """Bir sekmeye açık bağlantı. İş bitince `kapat` — bağlantı açık kaldıkça başka araç (DevTools) aynı sekmeyi izleyebilir, sorun olmaz."""

    def __init__(self, ws_adresi: str, sure: float = 10.0) -> None:
        self.adres = ws_adresi  # aynı sekmeye yeniden bağlanmak için (kayit_isi.py)
        self._cdp = Cdp(WebSoket(ws_adresi, sure))
        self._ortamlar: dict[int, str] = {}  # ortam numarası → çerçeve kimliği (yalnız çerçevenin asıl ortamı)
        self._uyari: str | None = None
        self._cdp.dinle(self._olay)
        try:
            self._cdp.komut("Page.enable", sure=sure)
            self._cdp.komut("Runtime.enable", sure=sure)
            try:
                self._cdp.komut("Emulation.setFocusEmulationEnabled", {"enabled": True}, sure=sure)
            except CdpHatasi:
                pass  # eski tarayıcıda yoksa: pencere öndeyken yine çalışır
        except BaseException:
            self._cdp.kapat()
            raise

    def _olay(self, yontem: str, p: dict[str, Any]) -> None:
        if yontem == "Runtime.executionContextCreated":
            ortam = p.get("context") or {}
            ek = ortam.get("auxData") or {}
            if ek.get("isDefault") and ek.get("frameId"):
                self._ortamlar[int(ortam["id"])] = str(ek["frameId"])
        elif yontem == "Runtime.executionContextDestroyed":
            self._ortamlar.pop(int(p.get("executionContextId", -1)), None)
        elif yontem == "Runtime.executionContextsCleared":
            self._ortamlar.clear()
        elif yontem == "Page.javascriptDialogOpening":
            self._uyari = str(p.get("message", ""))[:300]
        elif yontem == "Page.javascriptDialogClosed":
            self._uyari = None

    def _kesinti(self) -> CdpHatasi | None:
        return CdpHatasi("tarayici_uyarisi", self._uyari or "") if self._uyari is not None else None

    def cerceveler(self) -> list[Cerceve]:
        """Sekmedeki çerçeveler, ana sayfa önde; her birinin komut gönderilecek ortamıyla."""
        agac = self._cdp.komut("Page.getFrameTree").get("frameTree") or {}
        bilgiler: dict[str, tuple[str, str, str]] = {}

        def gez(dugum: dict[str, Any]) -> None:
            c = dugum.get("frame") or {}
            bilgiler[str(c.get("id"))] = (str(c.get("parentId") or ""), str(c.get("name") or ""), str(c.get("url") or ""))
            for alt in dugum.get("childFrames") or []:
                gez(alt)

        gez(agac)
        sonuc = [Cerceve(ortam, kimlik, *bilgiler[kimlik]) for ortam, kimlik in sorted(self._ortamlar.items()) if kimlik in bilgiler]
        return sorted(sonuc, key=lambda c: (c.ust != "", c.ortam))

    def ortam_bul(self, kimlik: str) -> int | None:
        """Çerçevenin BUGÜNKÜ ortamı: çerçeve yeniden yüklendiyse numarası değişir (portal bir seçimden sonra formu yenileyebilir). Önce
        bekleyen olaylar işlenir; ortam yoksa (sayfa o an yükleniyor ya da çerçeve kapandı) None."""
        self._cdp.komut("Page.getFrameTree", sure=10.0)
        uyanlar = [ortam for ortam, cerceve in self._ortamlar.items() if cerceve == kimlik]
        return max(uyanlar) if uyanlar else None

    def calistir(self, ortam: int, komut: str, arg: dict[str, Any] | None = None, sure: float = 20.0) -> dict[str, Any]:
        """Yardımcının `komut`unu verilen ortamda çalıştırır; dönen değer hep bir sözlüktür ({tamam: …})."""
        ifade = ("(function(){\n" + betik_kaynagi() + "\nreturn parityCalistir(" + json.dumps(komut) + ","
                 + json.dumps(arg or {}, ensure_ascii=False) + ");\n})()")
        if self._uyari is not None:
            raise CdpHatasi("tarayici_uyarisi", self._uyari)
        cevap = self._cdp.komut("Runtime.evaluate", {"expression": ifade, "contextId": ortam, "returnByValue": True, "awaitPromise": True,
                                                    "userGesture": True}, sure=sure, kesinti=self._kesinti)
        if cevap.get("exceptionDetails"):
            ayrinti = cevap["exceptionDetails"]
            metin = str((ayrinti.get("exception") or {}).get("description") or ayrinti.get("text") or "")[:300]
            return {"tamam": False, "kod": "betik_hatasi", "ayrinti": {"mesaj": metin}}
        deger = (cevap.get("result") or {}).get("value")
        return deger if isinstance(deger, dict) else {"tamam": False, "kod": "betik_hatasi", "ayrinti": {"mesaj": "beklenmeyen cevap"}}

    def ifade(self, ortam: int, ifade: str, sure: float = 10.0) -> Any:
        """Verilen ortamda tek bir ifadenin değeri (yalnız okuma; testler sahte portalın durumunu bununla okur)."""
        cevap = self._cdp.komut("Runtime.evaluate", {"expression": ifade, "contextId": ortam, "returnByValue": True, "awaitPromise": True},
                                sure=sure, kesinti=self._kesinti)
        return (cevap.get("result") or {}).get("value")

    def git(self, adres: str, sure: float = 20.0) -> None:
        """Sekmeyi adrese götürür (yalnız testler: her deneme temiz sayfayla başlasın)."""
        self._ortamlar.clear()
        self._cdp.komut("Page.navigate", {"url": adres}, sure=sure)

    def one_getir(self) -> None:
        """Sekmeyi öne alır (kişi "Portalı aç"a bastığında pencere arkada kalmasın)."""
        try:
            self._cdp.komut("Page.bringToFront", sure=5.0)
        except CdpHatasi:
            pass

    def uyariyi_kapat(self) -> None:
        """Yalnız testler (başsız tarayıcıda uyarıyı kapatacak insan yok)."""
        self._cdp.komut("Page.handleJavaScriptDialog", {"accept": True}, sure=5.0)
        self._uyari = None

    def kapat(self) -> None:
        self._cdp.kapat()
