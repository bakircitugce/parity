"""
"Yedekten geri dön" penceresi (T-73) — başlatıcı penceresinden açılır: yedekler listesi (en yeni üstte; tarih · tür · boyut), seçim,
açık uyarı ve onay. Yalnız gösterir ve seçimi bildirir: yazılar yedek_listesi.py'den (orada test edilir), işi çağıran yapar
(baslat.pyw → Parity.geri_don → geri_donus.akis).

- Liste kendiliğinden bir yedek SEÇMEZ: "Geri dön"e basmadan önce kişi bir satıra tıklar (yanlışlıkla en yeniye dönülmesin).
- Onay sorusunda varsayılan cevap "Hayır": Enter'a basınca geri dönülmez.
- Pencere açıkken başlatıcı penceresi kullanılamaz; "Vazgeç" ya da pencereyi kapatmak hiçbir şey yapmaz.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import yedek_listesi
from yedek_listesi import Yedek

GORUNEN_SATIR = 10  # daha çok yedek varsa liste kayar


def ac(kok, yedekler: list[Yedek], secildi: Callable[[Yedek], None], dugme: Callable[..., object],  # type: ignore[no-untyped-def]
       ikon: Path | None = None) -> None:
    """Pencereyi açar. `secildi(yedek)` yalnız kişi bir yedek seçip onay sorusuna "Evet" dediğinde çağrılır (pencere kapanınca).
    `dugme(üst, yazı, komut, ana=False)` başlatıcının düğme biçimi."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    ust = tk.Toplevel(kok)
    ust.title(yedek_listesi.PENCERE_BASLIGI)
    ust.configure(bg="white")
    ust.resizable(False, False)
    if ikon is not None:
        try:
            ust.iconbitmap(str(ikon))
        except tk.TclError:
            pass
    cerceve = ttk.Frame(ust, padding=20)
    cerceve.pack(fill="both", expand=True)
    ttk.Label(cerceve, text=yedek_listesi.PENCERE_BASLIGI, style="Baslik.TLabel").pack(anchor="w")
    if not yedekler:
        ttk.Label(cerceve, text=yedek_listesi.BOS_LISTE, wraplength=440, justify="left").pack(anchor="w", pady=(8, 12))
        dugme(cerceve, yedek_listesi.DUGME_KAPAT, ust.destroy).pack(anchor="w")
        _modal(ust, kok)
        return
    ttk.Label(cerceve, text=yedek_listesi.PENCERE_ACIKLAMASI, wraplength=460, justify="left").pack(anchor="w", pady=(6, 10))
    satir = tk.Frame(cerceve, bg="white", highlightthickness=1, highlightbackground="#C9D3E0")  # ince çerçeve, yazı kenara yapışmasın
    satir.pack(anchor="w", fill="x")
    liste = tk.Listbox(satir, height=min(GORUNEN_SATIR, len(yedekler)), width=54, activestyle="none", exportselection=False,
                       font=("Segoe UI", 10), relief="flat", bd=0, highlightthickness=0, selectbackground="#2F7FD8",
                       selectforeground="white")
    for yedek in yedekler:
        liste.insert("end", yedek_listesi.satir_metni(yedek))
    liste.pack(side="left", fill="x", padx=6, pady=4)
    if len(yedekler) > GORUNEN_SATIR:
        kaydirma = ttk.Scrollbar(satir, orient="vertical", command=liste.yview)
        kaydirma.pack(side="left", fill="y")
        liste.configure(yscrollcommand=kaydirma.set)
    uyari = ttk.Label(cerceve, text="", style="Hata.TLabel", wraplength=440)
    uyari.pack(anchor="w", pady=(6, 0))

    def geri_don() -> None:
        yedek = yedek_listesi.secilen(yedekler, liste.curselection())
        if yedek is None:
            uyari.configure(text=yedek_listesi.SECIM_YOK)
            return
        if not messagebox.askyesno(yedek_listesi.PENCERE_BASLIGI, yedek_listesi.onay_metni(yedek), icon="warning", default="no",
                                   parent=ust):
            return
        ust.destroy()
        secildi(yedek)

    dugmeler = ttk.Frame(cerceve)
    dugmeler.pack(anchor="w", pady=(12, 0))
    dugme(dugmeler, yedek_listesi.DUGME_GERI_DON, geri_don, ana=True).pack(side="left")
    dugme(dugmeler, yedek_listesi.DUGME_VAZGEC, ust.destroy).pack(side="left", padx=8)
    _modal(ust, kok)


def _modal(ust, kok) -> None:  # type: ignore[no-untyped-def]
    """Pencere öne gelir; açıkken başlatıcı penceresi tıklanmaz."""
    ust.transient(kok)
    ust.grab_set()
    ust.focus_set()
