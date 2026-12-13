"""
Robotun kaydetme işi (T-223 toplu kesim) — son doldurulan formun tutamağı, o formda "Kaydet"e basma (kaydedici.py), sonucu belirsiz
kalan kaydın bekletilmesi ve kaydedilen formun sekmesinin kapatılması. robot.py doldurmayı yürütür; bu dosya kaydetmeyi (tek sorumluluk).

Sınırlar (Mehmet 07.12.2026 17:41 "evet": toplu kesimde "Kaydet"e Parity basar — yalnız taslak; gönderme insanda):
- "Kaydet"e yalnız Parity'nin AZ ÖNCE doldurduğu ve BÜTÜN adımları doğrulanan formda basılır (`doldu` yalnız sonuç "tamam"sa tutamak
  bırakır). Tutamak şirkete ve referansa bağlıdır, yeni bir doldurma başlayınca düşer, basıldığı an tüketilir: aynı forma iki kez basılmaz.
- Basılacak form, doldurulan formun AYNI çerçevesidir (aynı sekme, aynı çerçeve kimliği); çerçeve kapandıysa basılmaz.
- Sonuç belirsizse (portalın mesajı tanınmadı …) kutuya ve forma dokunulmaz; kayıt `bekleyen`de durur, kişi karar verir (`bitir`).
- Yalnız TANINAN mesajla kaydedilen formun sekmesi kapatılır (sonraki fatura temiz formla başlasın, açık formlar birikmesin);
  kapatılamazsa iş sürer — sonraki doldurma yeni form açtırır.
Aynı anda tek iş: robotun kilidi doldurma ile ortaktır (doldururken kaydedilmez, kaydederken doldurulmaz).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from . import kaydedici
from .cdp import CdpHatasi
from .form_arama import PortalHatasi
from .sayfa import Cerceve, Sayfa
from .yurutucu import FormYurutucu

if TYPE_CHECKING:
    from .robot import Robot

gunluk = logging.getLogger(__name__)


def sekmeyi_kapat(sayfa: Sayfa, cerceve: Cerceve) -> str:
    """Formun sekmesini kendi çarpısından kapatır: `kapandi` ya da `acik` (tanınamadı, çarpısı yok, portal soru sordu, bağlantı koptu)."""
    try:
        ana = next((c for c in sayfa.cerceveler() if not c.ust), None)
        if ana is None or not cerceve.ad:
            return "acik"
        cevap = sayfa.calistir(ana.ortam, "sekme_kapat", {"ad": cerceve.ad}, 15.0)
    except CdpHatasi:
        return "acik"
    return "kapandi" if cevap.get("tamam") and cevap.get("kapandi") else "acik"


class KayitIsi:
    def __init__(self, robot: Robot) -> None:
        self._robot = robot
        self._dolu: dict[str, Any] | None = None  # az önce doldurulan ve hepsi doğrulanan form: sirket, referans, ws, cerceve
        self._bekleyen: dict[str, Any] | None = None  # "Kaydet"e basıldı, sonucu belirsiz: sirket, referans, sonuc, ws, cerceve

    def sifirla(self) -> None:
        """Yeni bir doldurma başlıyor: önceki formun tutamağı düşer."""
        self._dolu = None

    def doldu(self, sirket_id: int, referans: str, ws: str, cerceve: Cerceve, sonuc: str) -> None:
        """Doldurma bitti. Yalnız BÜTÜN adımları doğrulanan form kaydedilebilir."""
        self._dolu = {"sirket": sirket_id, "referans": referans, "ws": ws, "cerceve": cerceve} if sonuc == "tamam" else None

    def kaydet(self, sirket_id: int, referans: str, form: dict[str, Any], taninan_mi: Callable[[str], bool],
               basmadan_once: Callable[[], None]) -> kaydedici.KayitSonucu:
        """Az önce doldurulan formda "Kaydet"e basar. `PortalHatasi` (mesgul · kayda_hazir_degil · tarayici_kapali) ya da
        `kaydedici.Baslamadi` atarsa düğmeye basılmamıştır."""
        robot = self._robot
        if not robot._kilit.acquire(blocking=False):
            raise PortalHatasi("mesgul")
        try:
            dolu = self._dolu
            if dolu is None or (dolu["sirket"], dolu["referans"]) != (sirket_id, referans):
                raise PortalHatasi("kayda_hazir_degil")
            try:
                sayfa = Sayfa(dolu["ws"])
            except CdpHatasi as hata:
                raise PortalHatasi("tarayici_kapali", hata.mesaj) from None
            robot.kayit_asama("kaydediliyor")
            try:
                def once() -> None:
                    self._dolu = None  # tek kullanımlık: bu formda "Kaydet"e bir daha basılmaz
                    basmadan_once()

                try:
                    sonuc = kaydedici.kaydet(FormYurutucu(sayfa, dolu["cerceve"], 8.0), form, taninan_mi, once)
                except kaydedici.Baslamadi as hata:  # basılmadı: nedeni tanılama dosyasına (ör. "Kaydet" bulunamadı — düğmeler haritada)
                    robot.kayit_tanisi({"sonuc": "basilmadi", "neden": hata.kod})
                    raise
                if sonuc.sonuc == "kaydedildi":
                    sonuc.sekme = sekmeyi_kapat(sayfa, dolu["cerceve"])
                    self._bekleyen = None
                else:
                    self._bekleyen = {"sirket": sirket_id, "referans": referans, "sonuc": sonuc, "ws": dolu["ws"], "cerceve": dolu["cerceve"]}
                robot.kayit_tanisi({"sonuc": sonuc.sonuc, "neden": sonuc.neden, "tur": sonuc.mesaj.get("tur") or "", "kalip": sonuc.kalip,
                                    "dugmeSayisi": sonuc.dugme_sayisi, "kutuKapandi": sonuc.kutu_kapandi, "sekme": sonuc.sekme})
                return sonuc
            finally:
                sayfa.kapat()
                robot.kayit_asama("bitti")
        finally:
            robot._kilit.release()

    def bekleyen(self, sirket_id: int) -> dict[str, Any] | None:
        """Sonucu belirsiz kalan kayıt (ekran portalın mesajını kişiye gösterir); başka şirketinki verilmez."""
        b = self._bekleyen
        if b is None or b["sirket"] != sirket_id:
            return None
        return {"referans": b["referans"], "kalip": b["sonuc"].kalip if b["sonuc"].taninabilir else "", **b["sonuc"].disari()}

    def bitir(self, sirket_id: int, referans: str, kaydedildi: bool) -> None:
        """Kişi belirsiz kaydın sonucunu söyledi. "Kaydedilmiş" dediyse ve portalın tek düğmeli kutusu hâlâ aynı yazıyla açıksa kutu
        kapatılır, sonra formun sekmesi; başka her durumda portala dokunulmaz. Hata yutulur (günlüğe yazılır): karar kayda geçti."""
        b = self._bekleyen
        if b is None or (b["sirket"], b["referans"]) != (sirket_id, referans):
            return
        self._bekleyen = None
        sonuc: kaydedici.KayitSonucu = b["sonuc"]
        if not (kaydedildi and sonuc.taninabilir) or not self._robot._kilit.acquire(blocking=False):
            return
        try:
            sayfa = Sayfa(b["ws"])
            try:
                if kaydedici.kutuyu_kapat(FormYurutucu(sayfa, b["cerceve"], 5.0), str(sonuc.mesaj.get("metin") or "")):
                    sekmeyi_kapat(sayfa, b["cerceve"])
            finally:
                sayfa.kapat()
        except CdpHatasi as hata:
            gunluk.warning("belirsiz kayıttan sonra portal toplanamadı: %s", hata.kod)
        finally:
            self._robot._kilit.release()
