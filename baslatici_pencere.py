"""
Başlatıcı penceresi (Mehmet 20.11 "işte bu olsun" — docs/tasarim/baslatici önizlemesindeki B): tam lacivert gövde; üstte SAP · T-Base ·
banka çizgileri Parity işaretinde buluşur; altında durum (renkli nokta + başlık), açıklama, düğmeler, bilgi kutusu, bağlantılar, durum
satırı ve güven notu. Yalnız GÖRÜNÜŞ: yazılar ve işler baslat.pyw'den gelir (bugünkü yazıların aynısı); bu sınıf ekranı çizer ve basılanı
bildirir. Ekranlar: calisiyor · bekleme (açılış, kapanış, yedekten dönüş) · hata · ilk_kurulum.

Neden tuval: yuvarlak köşe, yumuşak çizgi ve saydam katman Tk'nın kendi parçalarıyla olmuyor; zemin ve süsler resim, yazılar Tk yazısı.
Ölçüler 96 dpi'de piksel, ekranın ölçeğiyle (`o`) çarpılır — yüksek çözünürlükte bulanık resim olmasın.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import baslatici_cizim as cz
import baslatici_parcalar as bp
from isaret import Renkler, isaret

KENAR = 24  # gövdenin iç boşluğu
GENIS = cz.GENISLIK - 2 * KENAR
SAHNE_YAZILARI = ("SAP", "T-BASE", "BANKA")
GUVEN_NOTU = "Yalnız bu bilgisayarda çalışır · internete ve dış servislere veri gönderilmez"


@dataclass
class Dugme:
    yazi: str
    komut: Callable[[], None]
    tur: str = "ikincil"  # ana | ikincil
    simge: str | None = None  # dis | yedek | kapat


class Pencere:
    def __init__(self, kok, renkler: Renkler, logo: Path | None = None, ikon: Path | None = None) -> None:  # type: ignore[no-untyped-def]
        import tkinter as tk
        from tkinter import font as tk_font

        self.tk, self.kok, self.renkler = tk, kok, renkler
        self.o = kok.winfo_fpixels("1i") / 96
        self.hareket = bp.hareket_acik()
        self.yazi = bp.yazi_tipleri(tk_font)
        self.renk = bp.renk_tablosu(renkler)
        kok.title("Parity")
        kok.resizable(False, False)
        kok.configure(bg=renkler.ana_koyu)
        if ikon is not None:
            try:
                kok.iconbitmap(str(ikon))
            except tk.TclError:
                pass
        self.tuval = tk.Canvas(kok, width=self.p(cz.GENISLIK), height=self.p(300), bd=0, highlightthickness=0, bg=renkler.ana)
        self.tuval.pack()
        self.logo = self._logo(logo)
        self.resimler: list = []  # PhotoImage'lar çöpe gitmesin
        self.girdiler: dict[str, object] = {}
        self.dugmeler: list[bp.TuvalDugmesi] = []
        self.durum_ogesi: int | None = None
        self.uyari_ogesi: int | None = None
        self.ekran = ""
        self._zaman: dict[str, str] = {}  # hareketin zamanlayıcıları (akış, çubuk) — ekran değişince durur
        self._ana: Callable[[], None] | None = None
        kok.bind("<Return>", lambda _o: self._ana() if self._ana else None)
        bp.baslik_cubugu(kok, renkler.ana)

    # ── yardımcılar ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def p(self, n: float) -> int:
        return cz.px(n, self.o)

    def _logo(self, yol: Path | None):  # type: ignore[no-untyped-def]
        """Kurumun beyaz logosu (marka/logo-beyaz.png), 36 px yükseklik; yoksa logosuz (beyaz etiket)."""
        if yol is None or not yol.is_file():
            return None
        from PIL import Image

        try:
            resim = Image.open(yol).convert("RGBA")
        except OSError:
            return None
        yukseklik = self.p(36)
        return resim.resize((max(1, round(resim.width * yukseklik / resim.height)), yukseklik), Image.LANCZOS)

    def _foto(self, resim):  # type: ignore[no-untyped-def]
        from PIL import ImageTk

        foto = ImageTk.PhotoImage(resim, master=self.kok)
        self.resimler.append(foto)
        return foto

    def _alt(self, oge: int) -> int:
        return self.tuval.bbox(oge)[3]

    def _yaz(self, x: int, y: int, metin: str, yazi: str, renk: str, genislik: int | None = None) -> int:
        return self.tuval.create_text(x, y, text=metin, fill=renk, font=self.yazi[yazi], anchor="nw", width=genislik or 0)

    def _temizle(self, ekran: str) -> None:
        for kimlik in self._zaman.values():
            self.kok.after_cancel(kimlik)
        self._zaman.clear()
        for girdi in self.girdiler.values():
            girdi.master.destroy()  # type: ignore[attr-defined]  # girdinin çerçevesi (girdiyle birlikte gider)
        self.tuval.delete("all")
        self.resimler, self.girdiler, self.dugmeler = [], {}, []
        self.durum_ogesi = self.uyari_ogesi = self._ana = None
        self.ekran = ekran

    # ── ekranın iskeleti ──────────────────────────────────────────────────────────────────────────────────────────────────────
    def _ciz(self, ekran: str, sahne: str, nokta: str | None, baslik: str, aciklama: str, govde: Callable[[int], int]) -> None:
        """Ortak iskelet: başlık + açıklama, sonra ekranın kendi gövdesi (`govde(y) -> y`), durum satırı, güven notu; en son zemin."""
        self._temizle(ekran)
        self._kutular: list[tuple] = []
        self._dugme_istekleri: list[tuple] = []
        y = self.p(cz.SAHNE_YUKSEKLIGI + 6)
        x = self.p(KENAR)
        if nokta:
            yazi_x = x + self.p(26)
        else:
            yazi_x = x
        b = self._yaz(yazi_x, y, baslik, "baslik", bp.BEYAZ)
        if nokta:
            orta = (self.tuval.bbox(b)[1] + self.tuval.bbox(b)[3]) // 2
            resim = cz.nokta(bp.NOKTA[nokta], self.o)
            self.tuval.create_image(x - self.p(4), orta, image=self._foto(resim), anchor="w")
        y = self._alt(self._yaz(x, self._alt(b) + self.p(4), aciklama, "metin", self.renk["aciklama"], self.p(GENIS)))
        y = govde(y)
        y += self.p(18)
        yukseklik = y + self.p(cz.ALT_SERIT)
        zemin = cz.zemin(self.p(cz.GENISLIK), yukseklik, self.renkler, self.p(cz.ALT_SERIT))
        for kx, ky, kg, kyuk, yaricap, dolgu, cizgi in self._kutular:
            cz.kutu_ekle(zemin, kx, ky, kg, kyuk, yaricap, dolgu, cizgi)
        self.tuval.configure(height=yukseklik)
        self.tuval.create_image(0, 0, image=self._foto(zemin), anchor="nw", tags=("zemin",))
        self.tuval.tag_lower("zemin")
        kilit = cz.ikon("kilit", self.p(13), self.renk["soluk"])
        self.tuval.create_image(x, y + self.p(cz.ALT_SERIT) // 2, image=self._foto(kilit), anchor="w")
        self.tuval.create_text(x + self.p(20), y + self.p(cz.ALT_SERIT) // 2, text=GUVEN_NOTU, fill=self.renk["soluk"],
                               font=self.yazi["alt_not"], anchor="w")
        self._sahne(sahne)
        self._dugmeleri_koy(zemin)

    def _sahne(self, durum: str) -> None:
        etiket_x = self.p(KENAR)
        for metin, cy in zip(SAHNE_YAZILARI, cz.CIZGI_Y):
            self.tuval.create_text(etiket_x, self.p(cy), text=metin, fill=self.renk["etiket"], font=self.yazi["etiket"], anchor="w")
        if durum == "acilis" and self.hareket:
            kareler = [self._foto(cz.sahne(durum, self.o, k)) for k in range(cz.KARE_SAYISI)]
            oge = self.tuval.create_image(0, 0, image=kareler[0], anchor="nw")

            def akis(k: int = 1) -> None:
                self.tuval.itemconfigure(oge, image=kareler[k % len(kareler)])
                self._zaman["akis"] = self.kok.after(90, akis, k + 1)

            self._zaman["akis"] = self.kok.after(90, akis)
        else:
            self.tuval.create_image(0, 0, image=self._foto(cz.sahne(durum, self.o)), anchor="nw")
        isaret_resmi = isaret(self.p(cz.ISARET_BOY), self.renkler)
        if durum == "kapaniyor":
            isaret_resmi = cz.solgun(isaret_resmi, 0.45)
        self.tuval.create_image(self.p(cz.ISARET_X), self.p(cz.ISARET_Y), image=self._foto(isaret_resmi), anchor="nw")
        ad = self._yaz(self.p(268), self.p(33), "Parity", "ad", bp.BEYAZ)
        self._yaz(self.p(268), self._alt(ad), "Günlük banka mutabakatı", "alt_ad", self.renk["aciklama"])
        if self.logo is not None:
            self.tuval.create_image(self.p(cz.GENISLIK - 22), self.p(34), image=self._foto(self.logo), anchor="ne")

    # ── gövde parçaları ───────────────────────────────────────────────────────────────────────────────────────────────────────
    def _dugme_sirasi(self, y: int, dugmeler: list[Dugme]) -> int:
        y += self.p(16)
        x = self.p(KENAR)
        for d in dugmeler:
            genislik = self.p(14 + 16) + (self.p(22) if d.simge else 0) + self.yazi["dugme"].measure(d.yazi)
            self._dugme_istekleri.append((x, y, genislik, self.p(36), d))
            if d.tur == "ana" and self._ana is None:
                self._ana = d.komut
            x += genislik + self.p(8)
        return y + self.p(36)

    def _dugmeleri_koy(self, zemin) -> None:  # type: ignore[no-untyped-def]
        for x, y, genislik, yukseklik, d in self._dugme_istekleri:
            parca = zemin.crop((x, y, x + genislik, y + yukseklik))
            yazi_rengi = self.renkler.ana if d.tur == "ana" else bp.BEYAZ
            simge = cz.ikon(d.simge, self.p(15), yazi_rengi) if d.simge else None
            resimler = {hal: self._foto(cz.dugme(parca, d.tur, hal, self.o, simge)) for hal in ("normal", "uzeri", "basili")}
            yazi_x = self.p(14) + (self.p(22) if d.simge else 0)
            self.dugmeler.append(bp.TuvalDugmesi(self.tuval, x, y, resimler, d.yazi, yazi_x, yazi_rengi, self.yazi["dugme"], d.komut))

    def _bilgi(self, y: int, satirlar: list[str]) -> int:
        y += self.p(16)
        x, ic = self.p(KENAR), self.p(14)
        alt = y + self.p(11)
        for i, satir in enumerate(satirlar):
            yazi, renk = ("kucuk", self.renk["bilgi"]) if i == 0 else ("kucuk", self.renk["soluk"])
            alt = self._alt(self._yaz(x + ic, alt + (self.p(5) if i else 0), satir, yazi, renk, self.p(GENIS) - 2 * ic))
        alt += self.p(11)
        self._kutular.append((x, y, self.p(GENIS), alt - y, self.p(10), (255, 255, 255, 18), (255, 255, 255, 36)))
        return alt

    def _durum_satiri(self, y: int, metin: str = "") -> int:
        y += self.p(10)
        self.durum_ogesi = self._yaz(self.p(KENAR), y, metin, "kucuk", self.renk["soluk"], self.p(GENIS))
        return y + self.yazi["kucuk"].metrics("linespace")

    # ── ekranlar ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
    def calisiyor(self, adres: str, surum: str, eylemler: dict[str, Callable[[], None]], notu: str, geri_donus_yazisi: str) -> None:
        def govde(y: int) -> int:
            y = self._dugme_sirasi(y, [Dugme("Parity'yi aç", eylemler["ac"], "ana", "dis"), Dugme("Yedek al", eylemler["yedek"], simge="yedek"),
                                       Dugme("Kapat", eylemler["kapat"], simge="kapat")])
            y = self._bilgi(y, [notu, f"Adres: {adres}   ·   Sürüm: {surum}"])
            y += self.p(12)
            ilk = bp.baglanti(self.tuval, self.p(KENAR), y, "Şifremi unuttum", self.yazi, eylemler["sifre"])
            bp.baglanti(self.tuval, self.tuval.bbox(ilk)[2] + self.p(18), y, geri_donus_yazisi, self.yazi, eylemler["geri_donus"])
            return self._durum_satiri(self._alt(ilk))

        self._ciz("calisiyor", "calisiyor", "yesil", "Parity çalışıyor", "Tarayıcıda açıldı. Açılmadıysa aşağıdaki düğmeye basın.", govde)

    def bekleme(self, baslik: str, metin: str, sahne: str = "acilis") -> None:
        """Açılış / kapanış / yedekten dönüş: gidip gelen çubuk ve durum satırı (sahne: acilis | kapaniyor)."""
        def govde(y: int) -> int:
            y += self.p(18)
            iz_x, iz_y, iz_g, iz_y_boy = self.p(KENAR), y, self.p(GENIS), self.p(6)
            self._kutular.append((iz_x, iz_y, iz_g, iz_y_boy, iz_y_boy / 2, (255, 255, 255, 41), None))
            cubuk_g = round(iz_g * 0.34)
            cubuk = self.tuval.create_image(iz_x, iz_y, image=self._foto(cz.ilerleme_cubugu(cubuk_g, iz_y_boy)), anchor="nw")
            if self.hareket:
                self._gidip_gel(cubuk, iz_x, iz_g - cubuk_g)
            return self._durum_satiri(y + iz_y_boy)

        self._ciz("bekleme", sahne, "gri" if sahne == "kapaniyor" else "amber", baslik, metin, govde)

    def _gidip_gel(self, oge: int, sol: int, yol: int, adim: int = 0) -> None:
        import math

        t = (1 - math.cos(math.pi * ((adim % 90) / 45))) / 2  # 0 → 1 → 0, yumuşak (90 adım × 30 ms)
        self.tuval.coords(oge, sol + round(yol * t), self.tuval.coords(oge)[1])
        self._zaman["cubuk"] = self.kok.after(30, self._gidip_gel, oge, sol, yol, adim + 1)

    def hata(self, neden: str, gunluk_yeri: str, kapat: Callable[[], None]) -> None:
        def govde(y: int) -> int:
            y = self._bilgi(y, [f"Ayrıntı günlükte: {gunluk_yeri}"])
            return self._dugme_sirasi(y, [Dugme("Kapat", kapat, simge="kapat")])

        self._ciz("hata", "hata", "kirmizi", "Parity açılamadı", f"Neden: {neden}", govde)

    def ilk_kurulum(self, metin: str, alanlar: list[tuple[str, str, str, bool]], notu: str | None, dugme_yazisi: str,
                    gonder: Callable[[dict[str, str]], None]) -> None:
        """İlk açılış formu: alanlar (anahtar, etiket, değer, gizli mi) iki sütunda; `gonder` girilenleri alır."""
        def govde(y: int) -> int:
            y += self.p(4)
            sutun = (self.p(GENIS) - self.p(12)) // 2
            for i, (anahtar, etiket, deger, gizli) in enumerate(alanlar):
                x = self.p(KENAR) + (i % 2) * (sutun + self.p(12))
                if i % 2 == 0:
                    y += self.p(10)
                e = self._yaz(x, y, etiket, "alan", bp.BEYAZ)
                cerceve = self.tk.Frame(self.tuval, bg=bp.BEYAZ, bd=0, highlightthickness=1, highlightbackground=self.renk["girdi_cizgi"])
                girdi = self.tk.Entry(cerceve, font=self.yazi["girdi"], relief="flat", bd=0, bg=bp.BEYAZ, fg="#101828",
                                      insertbackground="#101828", highlightthickness=0, show="•" if gizli else "")
                girdi.pack(fill="both", expand=True, padx=self.p(9))
                girdi.bind("<FocusIn>", lambda _o, c=cerceve: c.configure(highlightbackground=bp.BAGLANTI))
                girdi.bind("<FocusOut>", lambda _o, c=cerceve: c.configure(highlightbackground=self.renk["girdi_cizgi"]))
                girdi.insert(0, deger)
                self.tuval.create_window(x, self._alt(e) + self.p(5), window=cerceve, anchor="nw", width=sutun, height=self.p(34))
                self.girdiler[anahtar] = girdi
                if i % 2 == 1 or i == len(alanlar) - 1:
                    y = self._alt(e) + self.p(5 + 34)
            if notu:
                y = self._alt(self._yaz(self.p(KENAR), y + self.p(10), notu, "kucuk", self.renk["soluk"], self.p(GENIS)))
            self.uyari_ogesi = self._yaz(self.p(KENAR), y + self.p(6), "", "kucuk", bp.UYARI, self.p(GENIS))
            y += self.p(6) + self.yazi["kucuk"].metrics("linespace")
            komut = lambda: gonder({k: g.get() for k, g in self.girdiler.items()})  # type: ignore[attr-defined]  # noqa: E731
            return self._dugme_sirasi(y, [Dugme(dugme_yazisi, komut, "ana")])

        self._ciz("ilk", "ilk", None, "Parity'ye hoş geldiniz", metin, govde)
        if self.girdiler:
            next(iter(self.girdiler.values())).focus_set()  # type: ignore[attr-defined]

    # ── sonradan değişen yazılar ──────────────────────────────────────────────────────────────────────────────────────────────
    def durum_yaz(self, metin: str) -> None:
        if self.durum_ogesi is not None:
            self.tuval.itemconfigure(self.durum_ogesi, text=metin)

    def uyari(self, metin: str) -> None:
        if self.uyari_ogesi is not None:
            self.tuval.itemconfigure(self.uyari_ogesi, text=metin)

    def yazilar(self) -> list[str]:
        """Ekrandaki bütün yazılar, yukarıdan aşağı (testler ve teşhis için)."""
        ogeler = [o for o in self.tuval.find_all() if self.tuval.type(o) == "text" and self.tuval.itemcget(o, "text")]
        return [self.tuval.itemcget(o, "text") for o in sorted(ogeler, key=lambda o: (self.tuval.bbox(o)[1], self.tuval.bbox(o)[0]))]


def renkler_ve_logo(marka: Path) -> tuple[Renkler, Path | None]:
    """Paketteki marka klasöründen renkler ve beyaz logo (yoksa varsayılan renkler, logosuz)."""
    from isaret import marka_renkleri

    logo = marka / "logo-beyaz.png"
    return marka_renkleri(marka / "marka.json"), (logo if logo.is_file() else None)

