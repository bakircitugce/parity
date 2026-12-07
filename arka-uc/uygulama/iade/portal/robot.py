"""
Portal robotu (T-220) — bu bilgisayardaki tarayıcının durumu, açık fatura formunun bulunması, doldurma işinin tek seferde tek iş
olarak yürütülmesi, canlı ilerleme ve tanılama dosyası. Süreç içi tek nesne (masaüstü kurulumu tek süreç, tek kişi).

Sınırlar (Mehmet 06.12.2026: "Parity kendisi otomatik kesmesi gerekiyor"; ilk sürümün kuralı — docs/kararlar.md):
- Portala GİRİŞİ insan yapar (şifre, doğrulama resmi). Parity şifre görmez, saklamaz, giriş sayfasına yazmaz.
- Parity yalnız portalın adresindeki (ayar IADE_PORTAL_ADRESI) sekmeyle konuşur; başka sitedeki sekmeye dokunmaz.
- Parity "Kaydet"e BASMAZ, "Kaydet ve Gönder"e hiç basmaz: formu doldurur, sonucu adım adım gösterir; kaydı insan yapar.
- Parity'nin sunucusu internete çıkmaz: konuştuğu tek şey bu bilgisayardaki tarayıcının yerel kapısıdır (cdp.py).

Form açık değilse ana sayfadaki "Fatura Oluştur"a bir kez basılır ve form beklenir (şirket sorusu çıkarsa insan cevaplar).
Her doldurmadan sonra sayfanın YAPISI tanılama için saklanır (tani.py, harita.js; yazılmış değerler girmez); kişi dosyayı indirip
iletir. Dosya istendiğinde tarayıcı açıksa (ve Parity o an doldurmuyorsa) sayfanın O ANKİ yapısı da eklenir (T-222).
"""

from __future__ import annotations

import threading
import time
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from . import doldurucu, tarif
from . import tani as tanilama
from .cdp import CdpHatasi
from .sayfa import Cerceve, Sayfa
from .tarayici import Tarayici, ayni_site, profil_klasoru, tarayici_bul
from .yurutucu import FormYurutucu

FORM_BEKLEME = 120.0  # "Fatura Oluştur"dan sonra formun açılması için (şirket sorusunu insan cevaplar)


class PortalHatasi(Exception):
    """Doldurma başlayamadı: kod (ayar_eksik · tarayici_yok · acilamadi · tarayici_kapali · sekme_yok · sayfa_cevapsiz · form_yok · form_dolu · form_birden_cok · mesgul)."""

    def __init__(self, kod: str, mesaj: str = "") -> None:
        super().__init__(mesaj or kod)
        self.kod = kod
        self.mesaj = mesaj or kod


class Robot:
    def __init__(self, adres: str, tarayici_yolu: str = "", profil: str = "", ek: tuple[str, ...] = (), form_bekleme: float = FORM_BEKLEME) -> None:
        self.adres = adres
        self._tarayici_yolu, self._profil, self._ek, self._form_bekleme = tarayici_yolu, profil, ek, form_bekleme
        self._kilit = threading.Lock()
        self._durum_kilidi = threading.Lock()
        self._is: dict[str, Any] | None = None
        self._tani: dict[str, Any] | None = None
        self._tarayici: Tarayici | None = None

    # ── tarayıcı ──
    def eksik(self) -> str:
        """Özellik kullanılabilir mi: '' ya da neden (ayar_eksik: portal adresi verilmemiş · tarayici_yok: kurulu tarayıcı bulunamadı)."""
        p = urlsplit(self.adres)
        if p.scheme not in ("https", "http") or not p.hostname:
            return "ayar_eksik"
        return "" if tarayici_bul(self._tarayici_yolu) else "tarayici_yok"

    def _tarayiciyi_al(self) -> Tarayici:
        neden = self.eksik()
        if neden:
            raise PortalHatasi(neden)
        if self._tarayici is None:
            self._tarayici = Tarayici(str(tarayici_bul(self._tarayici_yolu)), profil_klasoru(self._profil), self._ek)
        return self._tarayici

    def tarayici_acik(self) -> bool:
        try:
            return self._tarayiciyi_al().kapi() is not None
        except PortalHatasi:
            return False

    def _portal_sayfalari(self, tarayici: Tarayici, kapi: int) -> list[dict[str, Any]]:
        return [s for s in tarayici.sayfalar(kapi) if ayni_site(str(s.get("url", "")), self.adres)]

    def ac(self) -> None:
        """Tarayıcıyı portalın adresinde açar; açıksa ve portal sekmesi duruyorsa onu öne alır (yeni sekme açmaz)."""
        tarayici = self._tarayiciyi_al()
        try:
            kapi = tarayici.kapi()
            sayfalar = self._portal_sayfalari(tarayici, kapi) if kapi is not None else []
            if not sayfalar:
                tarayici.ac(self.adres)
                return
            sayfa = Sayfa(str(sayfalar[0]["webSocketDebuggerUrl"]))
            try:
                sayfa.one_getir()
            finally:
                sayfa.kapat()
        except CdpHatasi as hata:
            raise PortalHatasi("acilamadi", hata.mesaj) from None

    # ── form ──
    def _formlar(self, sayfa: Sayfa) -> list[Cerceve]:
        """Fatura formunun açık olduğu bütün çerçeveler (öndeki ve arkada kalan sekmeler)."""
        adaylar = []
        for c in sayfa.cerceveler():
            try:
                if sayfa.calistir(c.ortam, "yokla", {"kimlik": tarif.FORM_KIMLIGI}, 8.0).get("form"):
                    adaylar.append(c)
            except CdpHatasi as hata:
                if hata.kod == "tarayici_uyarisi":
                    raise
        return adaylar

    @staticmethod
    def _bos_mu(sayfa: Sayfa, cerceve: Cerceve) -> bool:
        """Form boş mu: dolu forma (kaydedilmiş ya da yarım kalmış) ikinci kez yazılmaz."""
        durum = sayfa.calistir(cerceve.ortam, "durum", {"bosOlmali": list(tarif.BOS_OLMALI), "izgara": tarif.IZGARA, "form": tarif.FORM_KIMLIGI}, 8.0)
        return bool(durum.get("tamam")) and not durum.get("dolu") and not int(durum.get("satir") or 0)

    @staticmethod
    def _ana_harita(sayfa: Sayfa, ana: Cerceve | None) -> dict[str, Any]:
        if ana is None:
            return {}
        try:
            return dict(sayfa.calistir(ana.ortam, "ana_harita", {"duzen": tarif.ANA_DUGME}, 8.0).get("harita") or {})
        except CdpHatasi:
            return {}

    def _sayfayi_sec(self, adaylar: list[dict[str, Any]]) -> Sayfa:
        """Portalın sitesindeki sekmelerden çalışılacak olanı. Tek sekme varsa o; birden çoksa (portal girişten sonra uygulamayı yeni
        pencerede açabilir; giriş sayfası arkada kalır) en uygun olan: boş form açık > form açık > "Fatura Oluştur" görünüyor > hiçbiri."""
        if not adaylar:
            raise PortalHatasi("sekme_yok")
        if len(adaylar) == 1:
            return Sayfa(str(adaylar[0]["webSocketDebuggerUrl"]))
        secilen, en_iyi, son_hata = None, -1, None
        for aday in adaylar:
            try:
                sayfa = Sayfa(str(aday["webSocketDebuggerUrl"]), 5.0)
            except CdpHatasi as hata:
                son_hata = hata
                continue
            try:
                formlar = self._formlar(sayfa)
                ana = next((c for c in sayfa.cerceveler() if not c.ust), None)
                puan = 3 if any(self._bos_mu(sayfa, c) for c in formlar) else 2 if formlar else 1 if self._ana_harita(sayfa, ana).get("dugme") else 0
            except CdpHatasi:
                puan = -1
            if puan > en_iyi:
                if secilen is not None:
                    secilen.kapat()
                secilen, en_iyi = sayfa, puan
            else:
                sayfa.kapat()
        if secilen is None:
            raise son_hata or PortalHatasi("sayfa_cevapsiz")
        return secilen

    @staticmethod
    def _dugmeye_bas(sayfa: Sayfa) -> bool:
        """Ana sayfadaki "Fatura Oluştur"a basar; düğme (henüz) yoksa ya da sayfa o an yenileniyorsa False — çağıran yeniden dener.
        Basıldıktan sonra bir daha basılmaz (ikinci tık ikinci bir form açardı)."""
        try:
            ana = next((c for c in sayfa.cerceveler() if not c.ust), None)
            return ana is not None and bool(sayfa.calistir(ana.ortam, "ana_dugme", {"duzen": tarif.ANA_DUGME}, 8.0).get("tamam"))
        except CdpHatasi as hata:
            if hata.kod == "tarayici_uyarisi":
                raise
            return False

    def _formu_bul(self, sayfa: Sayfa) -> Cerceve:
        """Doldurulacak BOŞ formun çerçevesi. Açık boş form tekse o; yoksa ana sayfadaki "Fatura Oluştur"a bir kez basılır ve YENİ açılan
        form beklenir (şirket sorusu çıkarsa insan cevaplar). Birden çok boş form varsa ana sayfada görüneni; yine belirsizse durur."""
        acik = self._formlar(sayfa)
        boslar = [c for c in acik if self._bos_mu(sayfa, c)]
        ana = next((c for c in sayfa.cerceveler() if not c.ust), None)
        if len(boslar) > 1:
            gorunen = {str(f.get("ad")) for f in self._ana_harita(sayfa, ana).get("cerceveler", []) if f.get("gorunur")}
            boslar = [c for c in boslar if c.ad in gorunen] or boslar
        if len(boslar) == 1:
            return boslar[0]
        if len(boslar) > 1:
            raise PortalHatasi("form_birden_cok")
        eskiler = {c.kimlik for c in acik}
        bitis, dolu_var, basildi, deneme = time.monotonic() + self._form_bekleme, bool(acik), False, 0
        while time.monotonic() < bitis:
            if not basildi and deneme % 4 == 0:  # düğme hemen yoksa (sayfa yükleniyor, kişi daha giriş yapıyor) ~2 sn'de bir yeniden aranır
                basildi = self._dugmeye_bas(sayfa)
                self._asama("form_bekleniyor" if basildi else "form_acilmali")
            deneme += 1
            time.sleep(0.5)
            yeniler = [c for c in self._formlar(sayfa) if c.kimlik not in eskiler]
            bos_yeniler = [c for c in yeniler if self._bos_mu(sayfa, c)]
            if bos_yeniler:
                return bos_yeniler[-1]
            dolu_var = dolu_var or bool(yeniler)
        ana = next((c for c in sayfa_cerceveleri(sayfa) if not c.ust), None)
        kod = "form_dolu" if dolu_var else "form_yok"
        self._tani = tanilama.doldurma(kod, None, None, sayfa_cerceveleri(sayfa), self._ana_harita(sayfa, ana))
        raise PortalHatasi(kod)

    # ── iş ──
    def _asama(self, asama: str) -> None:
        with self._durum_kilidi:
            if self._is is not None:
                self._is["asama"] = asama

    def _adim(self, adim: doldurucu.AdimSonucu) -> None:
        with self._durum_kilidi:
            if self._is is not None:
                self._is["adimlar"].append(adim.disari())

    def doldur(self, sirket_id: int, referans: str, form: dict[str, Any], bugun: date) -> doldurucu.Sonuc:
        """Açık portal sekmesindeki boş fatura formunu doldurur. Aynı anda tek iş: ikincisi `mesgul`."""
        if not self._kilit.acquire(blocking=False):
            raise PortalHatasi("mesgul")
        try:
            with self._durum_kilidi:
                self._is = {"sirket": sirket_id, "referans": referans, "asama": "form_araniyor", "adimlar": [], "bitti": False, "sonuc": ""}
            sonuc = self._doldur(form, bugun)
            with self._durum_kilidi:
                self._is.update(asama="bitti", bitti=True, sonuc=sonuc.sonuc)  # type: ignore[union-attr]
            return sonuc
        except BaseException:
            with self._durum_kilidi:
                if self._is is not None:
                    self._is.update(asama="bitti", bitti=True, sonuc="baslamadi")
            raise
        finally:
            self._kilit.release()

    def _doldur(self, form: dict[str, Any], bugun: date) -> doldurucu.Sonuc:
        tarayici = self._tarayiciyi_al()
        try:
            kapi = tarayici.kapi()
            if kapi is None:
                raise PortalHatasi("tarayici_kapali")
            sayfa = self._sayfayi_sec(self._portal_sayfalari(tarayici, kapi))
        except CdpHatasi as hata:  # sekme cevap vermiyorsa (açık bir tarayıcı uyarısı sayfayı bekletiyor olabilir) ayrı söylenir
            raise PortalHatasi("sayfa_cevapsiz" if hata.kod == "zaman_asimi" else "tarayici_kapali", hata.mesaj) from None
        try:
            try:
                cerceve = self._formu_bul(sayfa)
            except CdpHatasi as hata:
                raise PortalHatasi("sayfa_cevapsiz" if hata.kod in ("zaman_asimi", "tarayici_uyarisi") else "form_yok", hata.mesaj) from None
            self._asama("dolduruluyor")
            yurutucu = FormYurutucu(sayfa, cerceve)
            sonuc = doldurucu.doldur(yurutucu, form, bugun, self._adim)
            # Sonuç "tamam" olsa da saklanır: formda tarifin hiç bilmediği bir alan olabilir (T-222: "Onay Hiyerarşileri" böyle çıktı)
            self._tani = tanilama.doldurma(sonuc.neden or sonuc.sonuc, sonuc.adimlar, self._harita(yurutucu), sayfa_cerceveleri(sayfa),
                                           ayrinti=sonuc.ayrinti)
            return sonuc
        finally:
            sayfa.kapat()

    @staticmethod
    def _harita(yurutucu: FormYurutucu) -> dict[str, Any] | None:
        try:
            return yurutucu.komut("harita", {"form": tarif.FORM_KIMLIGI}, 20.0).get("harita")
        except CdpHatasi:
            return None

    # ── ekran ──
    def durum(self, sirket_id: int) -> dict[str, Any]:
        """Ekranın gördüğü hâl. Başka şirketin işinin ayrıntısı verilmez (yalnız "meşgul")."""
        eksik = self.eksik()
        with self._durum_kilidi:
            is_ = dict(self._is, adimlar=list(self._is["adimlar"])) if self._is is not None else None
        if is_ is not None and is_.pop("sirket") != sirket_id:
            is_ = None
        acik = not eksik and self.tarayici_acik()
        return {"eksik": eksik or None, "tarayici": "acik" if acik else "kapali",
                "mesgul": self._kilit.locked(), "is": is_, "taniVar": self._tani is not None or acik}

    def _simdiki_yapi(self) -> dict[str, Any] | None:
        """Portal sekmesinin o anki yapısı; tarayıcı kapalıysa, sekme yoksa ya da Parity o an form dolduruyorsa (araya girilmez) None."""
        if not self._kilit.acquire(blocking=False):
            return None
        try:
            tarayici = self._tarayiciyi_al()
            kapi = tarayici.kapi()
            if kapi is None:
                return None
            sayfa = self._sayfayi_sec(self._portal_sayfalari(tarayici, kapi))
            try:
                return tanilama.simdi(sayfa)
            finally:
                sayfa.kapat()
        except (PortalHatasi, CdpHatasi):
            return None
        finally:
            self._kilit.release()

    def tani(self) -> dict[str, Any] | None:
        """İndirilecek tanılama dosyası: son doldurma + sayfanın o anki yapısı (tani.py); ikisi de yoksa None."""
        return tanilama.dosya(self._tani, self._simdiki_yapi())


def sayfa_cerceveleri(sayfa: Sayfa) -> list[Cerceve]:
    try:
        return sayfa.cerceveler()
    except CdpHatasi:
        return []
