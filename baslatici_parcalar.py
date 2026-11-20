"""
Başlatıcı penceresinin küçük parçaları: yazı tipleri, renkler, Windows başlık çubuğunun rengi, "hareketi azalt" tercihi ve tıklanır
düğme / bağlantı. Ekranları baslatici_pencere.py dizer; resimleri baslatici_cizim.py çizer.

- Başlık çubuğu: Windows 11'de pencerenin lacivert gövdesiyle aynı renk (DWM); eski Windows'ta koyu başlık ya da sistemin rengi —
  olmazsa pencere yine açılır (yalnız görünüş).
- Hareket: Windows'ta "Animasyonları göster" kapalıysa akış ve gidip gelen çubuk durur (yazılar aynı).
- Düğme: Tk'nın kendi düğmesi yuvarlak köşe çizemiyor; tuvalde resim + yazı. Basılınca bırakıldığı yer düğmenin üstündeyse iş yapılır
  (yanlışlıkla sürüklenip bırakılan tık işlemez — Windows düğmesi gibi).
"""

from __future__ import annotations

import ctypes
from collections.abc import Callable

from isaret import Renkler, rgba

BEYAZ = "#FFFFFF"
BAGLANTI = "#9CC8FF"
UYARI = "#FFB4AB"
NOKTA = {"yesil": "#12B76A", "amber": "#F79009", "gri": "#98A2B3", "kirmizi": "#F04438"}


def yazi_tipleri(tk_font) -> dict:  # type: ignore[no-untyped-def]
    """Segoe UI (Windows'un yazısı); büyüklükler nokta — Tk ekranın ölçeğine göre büyütür."""
    f = tk_font.Font
    return {
        "ad": f(family="Segoe UI Semibold", size=16), "alt_ad": f(family="Segoe UI", size=9),
        "etiket": f(family="Segoe UI Semibold", size=7), "baslik": f(family="Segoe UI Semibold", size=14),
        "metin": f(family="Segoe UI", size=10), "dugme": f(family="Segoe UI Semibold", size=10),
        "kucuk": f(family="Segoe UI", size=9), "baglanti": f(family="Segoe UI Semibold", size=9),
        "baglanti_alti": f(family="Segoe UI Semibold", size=9, underline=True), "alt_not": f(family="Segoe UI", size=8),
        "alan": f(family="Segoe UI Semibold", size=9), "girdi": f(family="Segoe UI", size=10),
    }


def renk_tablosu(renkler: Renkler) -> dict[str, str]:
    """Tk yazısı saydamlık bilmez: beyazın lacivert zemindeki karşılıkları (zeminin orta rengine göre)."""
    from baslatici_cizim import karisim

    a, b = rgba(renkler.ana), rgba(renkler.ana_koyu)
    orta = "#%02X%02X%02X" % tuple((a[i] + b[i]) // 2 for i in range(3))
    return {"aciklama": karisim(BEYAZ, orta, 0.78), "bilgi": karisim(BEYAZ, orta, 0.80), "soluk": karisim(BEYAZ, orta, 0.62),
            "etiket": karisim(BEYAZ, orta, 0.55), "girdi_cizgi": karisim(BEYAZ, orta, 0.35), "orta": orta}


def baslik_cubugu(kok, renk: str) -> None:  # type: ignore[no-untyped-def]
    """Windows 11: başlık çubuğu pencerenin rengi (DWMWA_CAPTION_COLOR 35, yazı beyaz 36); öncesinde koyu başlık (20)."""
    try:
        kok.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(kok.winfo_id())
        dwm = ctypes.windll.dwmapi
        koyu = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(koyu), ctypes.sizeof(koyu))
        r, g, b, _ = rgba(renk)
        for ozellik, deger in ((35, r | (g << 8) | (b << 16)), (36, 0xFFFFFF)):
            d = ctypes.c_int(deger)
            dwm.DwmSetWindowAttribute(hwnd, ozellik, ctypes.byref(d), ctypes.sizeof(d))
    except (AttributeError, OSError):
        pass  # eski Windows ya da DWM yok: sistemin başlık rengi — pencere yine çalışır


def hareket_acik() -> bool:
    """Windows "Animasyonları göster" (SPI_GETCLIENTAREAANIMATION); okunamazsa açık."""
    try:
        deger = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(deger), 0):
            return bool(deger.value)
    except (AttributeError, OSError):
        pass
    return True


class TuvalDugmesi:
    """Tuvalde yuvarlak düğme: üç hâlin resmi (normal, üzeri, basılı) + yazı; iş bırakınca yapılır."""

    def __init__(self, tuval, x: int, y: int, resimler: dict, yazi: str, yazi_x: int, renk: str, yazi_tipi,  # type: ignore[no-untyped-def]
                 komut: Callable[[], None]) -> None:
        self.tuval, self.resimler, self.komut = tuval, resimler, komut
        self.etiket = f"dugme{id(self)}"
        self.resim = tuval.create_image(x, y, image=resimler["normal"], anchor="nw", tags=(self.etiket, "dugme"))
        yukseklik = resimler["normal"].height()
        self.yazi = tuval.create_text(x + yazi_x, y + yukseklik // 2, text=yazi, fill=renk, font=yazi_tipi, anchor="w",
                                      tags=(self.etiket, "dugme", "yazi"))
        self.basili = False
        for olay, is_ in (("<Enter>", self._uzerinde), ("<Leave>", self._ayrildi), ("<ButtonPress-1>", self._basti),
                          ("<ButtonRelease-1>", self._birakti)):
            tuval.tag_bind(self.etiket, olay, is_)

    def _hal(self, ad: str) -> None:
        self.tuval.itemconfigure(self.resim, image=self.resimler[ad])

    def _uzerinde(self, _olay=None) -> None:  # type: ignore[no-untyped-def]
        self.tuval.configure(cursor="hand2")
        self._hal("basili" if self.basili else "uzeri")

    def _ayrildi(self, _olay=None) -> None:  # type: ignore[no-untyped-def]
        self.tuval.configure(cursor="")
        self._hal("normal")

    def _basti(self, _olay=None) -> None:  # type: ignore[no-untyped-def]
        self.basili = True
        self._hal("basili")

    def _birakti(self, olay=None) -> None:  # type: ignore[no-untyped-def]
        basiliydi, self.basili = self.basili, False
        x0, y0, x1, y1 = self.tuval.bbox(self.resim)
        icinde = olay is None or (x0 <= olay.x <= x1 and y0 <= olay.y <= y1)
        self._hal("uzeri" if icinde else "normal")
        if basiliydi and icinde:
            self.komut()

    def bas(self) -> None:
        """Klavye ve testler için: düğmeye basılmış gibi."""
        self.basili = True
        self._birakti(None)


def baglanti(tuval, x: int, y: int, yazi: str, yazi_tipleri_: dict, komut: Callable[[], None]) -> int:  # type: ignore[no-untyped-def]
    """Açık mavi bağlantı yazısı; üstüne gelince altı çizili. Öğenin kimliği."""
    oge = tuval.create_text(x, y, text=yazi, fill=BAGLANTI, font=yazi_tipleri_["baglanti"], anchor="nw", tags=("baglanti",))

    def uzerinde(_olay=None) -> None:  # type: ignore[no-untyped-def]
        tuval.configure(cursor="hand2")
        tuval.itemconfigure(oge, font=yazi_tipleri_["baglanti_alti"])

    def ayrildi(_olay=None) -> None:  # type: ignore[no-untyped-def]
        tuval.configure(cursor="")
        tuval.itemconfigure(oge, font=yazi_tipleri_["baglanti"])

    tuval.tag_bind(oge, "<Enter>", uzerinde)
    tuval.tag_bind(oge, "<Leave>", ayrildi)
    tuval.tag_bind(oge, "<Button-1>", lambda _olay: komut())
    return oge
