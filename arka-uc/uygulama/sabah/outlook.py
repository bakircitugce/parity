"""
Outlook posta kaynağı (T-135) — bu bilgisayardaki Outlook'tan (COM, pywin32) bir pencerede alınmış e-postalar. YALNIZ OKUMA.

- Neden Outlook: Tuğçe'nin betiği posta kutusuna Microsoft 365 uygulama izniyle değil, bilgisayarındaki Outlook üzerinden bağlanıyordu;
  IT bunu sorun etmedi. Parity masaüstü paketi aynı bilgisayarda Tuğçe'nin kullanıcısıyla çalışır: ek izin yok, ağdan sunucuya gidilmez.
- pywin32 TEMBEL içe aktarılır ve yalnız Windows'ta: kutu (Linux) ve pywin32'siz kurulum bu dosyayı yükler, Outlook istenince
  outlook_yok döner. Outlook.Application için Dispatch: çalışan Outlook'a bağlanır, kapalıysa arka planda açar (betiğin yaptığı gibi).
- COM her bağlantıda o iş parçacığında açılır (CoInitialize) ve kapanır: FastAPI eşzamanlı uçları iş parçacığı havuzunda koşar, COM
  nesnesi iş parçacıkları arasında taşınmaz. Bağlantı kapanırken COM nesneleri CoUninitialize'dan ÖNCE bırakılır.
- Öğeler: klasörün öğeleri önce alınma tarihine göre GENİŞ süzülür (Restrict, pencere ±1 gün: DASL karşılaştırması UTC'dir, saat
  dilimine güvenilmez), sonra pencere Python'da KESİN uygulanır. Süzgeç desteklenmezse bütün öğeler gezilir (sonuç aynı, daha yavaş;
  günlüğe yazılır). Yalnız posta öğesi (Class 43) alınır; toplantı isteği, teslim raporu atlanır.
- Alınma zamanı ReceivedTime: Outlook bilgisayarın YEREL saatini verir; pywin32 bu değere UTC dilimi iliştirebilir — değer yereldir,
  dilim atılır (pencere de yerel saattedir).
- Gönderen SenderEmailAddress; Exchange içinden gelen (EX, ör. kurum içinden iletilen) e-postada birincil SMTP adresi.
- İleti kimliği PR_INTERNET_MESSAGE_ID (PropertyAccessor.GetProperty — okuma). Kurum içi bazı e-postalarda yoktur: o zaman boş kalır,
  EntryID yedek kimliktir (hata değil, sayılmaz).
- Kaydetme MailItem.SaveAs(yol, olMSGUnicode): e-postanın KOPYASI dosyaya yazılır (Türkçe harfler korunur); posta kutusunda hiçbir şey
  değişmez.
- Okunamayan öğe (korumalı/IRM, bozuk) işi durdurmaz: sayılır, günlüğe türüyle yazılır.
YASAK — hiç çağrılmaz (testler sahte COM'la ölçer): Send, Delete, Move, Copy, Save, Close, Display, Reply/Forward ve UnRead, FlagStatus,
Categories gibi bir özelliğe değer atamak. E-posta gönderilmez, silinmez, taşınmaz, okundu işaretlenmez.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .kaynak import OUTLOOK_ACILAMADI, OUTLOOK_YOK, POSTA_KAYDEDILEMEDI, POSTA_OKUNAMADI, Pencere, PostaHatasi, PostaOgesi, Toplanan
from .outlook_klasor import cagir, hata_adi, klasoru_bul

gunluk = logging.getLogger("parity.sabah")

OL_POSTA = 43  # olMail: MailItem.Class
OL_MSG_UNICODE = 9  # olMSGUnicode: SaveAs biçimi
PR_INTERNET_MESSAGE_ID = "http://schemas.microsoft.com/mapi/proptag/0x1035001F"
_PAY = timedelta(days=1)
_SUZGEC = ('@SQL="urn:schemas:httpmail:datereceived" >= \'{bas:%Y-%m-%d %H:%M}\' '
           'AND "urn:schemas:httpmail:datereceived" < \'{son:%Y-%m-%d %H:%M}\'')
_SINIF_YOK = (-2147221005, -2147221164)  # CO_E_CLASSSTRING, REGDB_E_CLASSNOTREG: Outlook bu bilgisayarda kurulu değil


def gercek_outlook() -> Any:
    """Bu bilgisayarın Outlook.Application nesnesi. COM açıkken (com_ortami içinde) çağrılır."""
    if sys.platform != "win32":
        raise PostaHatasi(OUTLOOK_YOK, "Outlook yalnız Windows'ta; bu kurulum (kutu, Linux) Outlook'a ulaşamaz")
    try:
        import win32com.client  # tembel: pywin32 yalnız Windows'ta ve yalnız burada gerekir
    except ImportError:
        raise PostaHatasi(OUTLOOK_YOK, "pywin32 kurulu değil (masaüstü paketinde olmalı)") from None
    try:
        return win32com.client.Dispatch("Outlook.Application")
    except Exception as hata:  # noqa: BLE001 — pywintypes.com_error
        hresult = getattr(hata, "hresult", None) or (hata.args[0] if hata.args else None)
        kod = OUTLOOK_YOK if hresult in _SINIF_YOK else OUTLOOK_ACILAMADI
        raise PostaHatasi(kod, f"Outlook'a bağlanılamadı ({hata_adi(hata)})") from None


@contextmanager
def com_ortami() -> Iterator[None]:
    """Bu iş parçacığında COM'u açar ve sonunda kapatır; pywin32 yoksa bir şey yapmaz (gercek_outlook outlook_yok der)."""
    try:
        import pythoncom
    except ImportError:
        yield
        return
    pythoncom.CoInitialize()
    try:
        yield
    finally:
        pythoncom.CoUninitialize()


def yerel_zaman(deger: object) -> datetime:
    """ReceivedTime → yerel saat, saat dilimsiz (bkz. dosya başı); tarih değilse hata (öğe okunamayan sayılır)."""
    if not isinstance(deger, datetime):
        raise TypeError("ReceivedTime tarih değil")
    return deger.replace(tzinfo=None, microsecond=0)


def _gonderen(oge: Any) -> str:
    adres = str(oge.SenderEmailAddress or "").strip()
    if str(oge.SenderEmailType or "").upper() == "EX":  # Exchange içinden: "/O=…" biçimi, SMTP adresi kullanıcıdan
        try:
            kullanici = oge.Sender.GetExchangeUser()
            if kullanici is not None and kullanici.PrimarySmtpAddress:
                adres = str(kullanici.PrimarySmtpAddress).strip()
        except Exception as hata:  # noqa: BLE001 — adres eşleşmezse e-posta "listede yok" sayılır, sayısı ekranda
            gunluk.info("sabah: Exchange göndericisinin SMTP adresi okunamadı (%s)", hata_adi(hata))
    return adres


def _ileti_kimligi(oge: Any) -> str:
    try:
        return str(oge.PropertyAccessor.GetProperty(PR_INTERNET_MESSAGE_ID) or "").strip()
    except Exception:  # noqa: BLE001 — özellik yok (kurum içi e-posta): yedek kimlik EntryID (bkz. dosya başı)
        return ""


class OutlookBaglantisi:
    """Açık bir Outlook klasörü: pencerede alınmış e-postaları verir, istenen e-postayı kaydeder. Yalnız okur."""

    def __init__(self, klasor: Any) -> None:
        self._klasor = klasor
        self._ogeler: list[Any] = []  # PostaOgesi.sira → COM öğesi (kaydetmek için); bağlantı kapanınca bırakılır

    def epostalar(self, pencere: Pencere) -> Toplanan:
        toplanan = Toplanan()
        ogeler = cagir(lambda: self._klasor.Items, POSTA_OKUNAMADI, "klasörün e-postaları okunamadı")
        try:
            ogeler = ogeler.Restrict(_SUZGEC.format(bas=pencere.baslangic - _PAY, son=pencere.bitis + _PAY))
        except Exception as hata:  # noqa: BLE001 — süzgeç desteklenmiyor: bütün öğeler gezilir (doğru, daha yavaş)
            gunluk.warning("sabah: Outlook tarih süzgeci kullanılamadı, bütün öğeler geziliyor (%s)", hata_adi(hata))
        oge = cagir(ogeler.GetFirst, POSTA_OKUNAMADI, "e-postalar okunamadı")
        while oge is not None:
            self._oku(oge, pencere, toplanan)
            oge = cagir(ogeler.GetNext, POSTA_OKUNAMADI, "e-postalar okunamadı")
        return toplanan

    def _oku(self, oge: Any, pencere: Pencere, toplanan: Toplanan) -> None:
        try:
            if int(oge.Class) != OL_POSTA:
                return
            alindi = yerel_zaman(oge.ReceivedTime)
            if not pencere.icinde_mi(alindi):
                return
            gonderen, konu, kimlik, yedek = _gonderen(oge), str(oge.Subject or ""), _ileti_kimligi(oge), str(oge.EntryID or "")
        except Exception as hata:  # noqa: BLE001 — korumalı ya da bozuk öğe: sayılır, iş sürer (bkz. dosya başı)
            toplanan.okunamayan += 1
            gunluk.warning("sabah: bir Outlook öğesi okunamadı (%s)", hata_adi(hata))
            return
        toplanan.ogeler.append(PostaOgesi(len(self._ogeler), gonderen, konu, alindi, kimlik, yedek, "msg"))
        self._ogeler.append(oge)

    def kaydet(self, oge: PostaOgesi, yol: Path) -> None:
        """E-postanın kopyası .msg (Unicode) olarak `yol`a; posta kutusunda hiçbir şey değişmez."""
        com_ogesi = self._ogeler[oge.sira]
        try:
            com_ogesi.SaveAs(str(yol), OL_MSG_UNICODE)
        except Exception as hata:  # noqa: BLE001 — pywintypes.com_error
            raise PostaHatasi(POSTA_KAYDEDILEMEDI, f"e-posta gün klasörüne kaydedilemedi ({hata_adi(hata)})") from None

    def birak(self) -> None:
        self._ogeler.clear()
        self._klasor = None


class OutlookKaynagi:
    """POSTA_KAYNAGI=outlook. `uygulama_al` testlerde sahte COM verir; None = bu bilgisayarın Outlook'u (COM bu bağlantıda açılır)."""

    tur = "outlook"

    def __init__(self, posta_kutusu: str = "", klasor_yolu: str = "", uygulama_al: Callable[[], Any] | None = None) -> None:
        self.posta_kutusu = posta_kutusu
        self.klasor_yolu = klasor_yolu
        self._uygulama_al = uygulama_al

    @contextmanager
    def baglan(self) -> Iterator[OutlookBaglantisi]:
        with com_ortami() if self._uygulama_al is None else nullcontext():
            uygulama: Any = None
            ad_alani: Any = None
            baglanti: OutlookBaglantisi | None = None
            try:
                uygulama = (self._uygulama_al or gercek_outlook)()
                ad_alani = cagir(lambda: uygulama.GetNamespace("MAPI"), OUTLOOK_ACILAMADI, "Outlook'un posta ad alanı açılamadı")
                baglanti = OutlookBaglantisi(klasoru_bul(ad_alani, self.posta_kutusu, self.klasor_yolu))
                yield baglanti
            finally:
                if baglanti is not None:
                    baglanti.birak()
                baglanti = ad_alani = uygulama = None  # COM nesneleri CoUninitialize'dan ÖNCE bırakılır (hata yolunda da)
