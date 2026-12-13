"""
Portal robotu (T-220) — bu bilgisayardaki tarayıcının durumu, açık fatura formunun bulunması, doldurma işinin tek seferde tek iş
olarak yürütülmesi, canlı ilerleme ve tanılama dosyası. Süreç içi tek nesne (masaüstü kurulumu tek süreç, tek kişi).

Sınırlar (Mehmet 06.12.2026: "Parity kendisi otomatik kesmesi gerekiyor"; ilk sürümün kuralı — docs/kararlar.md):
- Portala GİRİŞİ insan yapar (şifre, doğrulama resmi). Parity şifre görmez, saklamaz, giriş sayfasına yazmaz.
- Parity yalnız portalın adresindeki (ayar IADE_PORTAL_ADRESI) sekmeyle konuşur; başka sitedeki sekmeye dokunmaz.
- Bu dosya "Kaydet"e BASMAZ: formu doldurur, sonucu adım adım gösterir. Toplu kesimde (T-223, ayar IADE_TOPLU) taslağı kaydetmek
  kayit_isi.py'nin işidir (`self.kayit`); "Kaydet ve Gönder"e hiçbir yerde basılmaz.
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
from .form_arama import PortalHatasi, ana_harita, bos_mu, formlar, sayfayi_sec
from .kayit_isi import KayitIsi
from .sayfa import Cerceve, Sayfa
from .tarayici import Tarayici, ayni_site, profil_klasoru, tarayici_bul
from .yurutucu import FormYurutucu

FORM_BEKLEME = 120.0  # "Fatura Oluştur"dan sonra formun açılması için (şirket sorusunu insan cevaplar)
EN_COK_DOLU_FORM = 6  # bu kadar dolu form açıkken yenisi açtırılmaz (toplu kesimde kapanmayan sekmeler tarayıcıyı boğmasın)


class Robot:
    def __init__(self, adres: str, tarayici_yolu: str = "", profil: str = "", ek: tuple[str, ...] = (), form_bekleme: float = FORM_BEKLEME) -> None:
        self.adres = adres
        self._tarayici_yolu, self._profil, self._ek, self._form_bekleme = tarayici_yolu, profil, ek, form_bekleme
        self._kilit = threading.Lock()
        self._durum_kilidi = threading.Lock()
        self._is: dict[str, Any] | None = None
        self._tani: dict[str, Any] | None = None
        self._tarayici: Tarayici | None = None
        self._son_form: tuple[str, Cerceve] | None = None  # son doldurulan form: sekmenin bağlantı adresi ve çerçevesi
        self.kayit = KayitIsi(self)  # T-223 toplu kesim: taslağı kaydetme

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
        acik = formlar(sayfa)
        boslar = [c for c in acik if bos_mu(sayfa, c)]
        ana = next((c for c in sayfa.cerceveler() if not c.ust), None)
        if len(boslar) > 1:
            gorunen = {str(f.get("ad")) for f in ana_harita(sayfa, ana).get("cerceveler", []) if f.get("gorunur")}
            boslar = [c for c in boslar if c.ad in gorunen] or boslar
        if len(boslar) == 1:
            return boslar[0]
        if len(boslar) > 1:
            raise PortalHatasi("form_birden_cok")
        if len(acik) >= EN_COK_DOLU_FORM:
            raise PortalHatasi("form_cok")
        eskiler = {c.kimlik for c in acik}
        bitis, dolu_var, basildi, deneme = time.monotonic() + self._form_bekleme, bool(acik), False, 0
        while time.monotonic() < bitis:
            if not basildi and deneme % 4 == 0:  # düğme hemen yoksa (sayfa yükleniyor, kişi daha giriş yapıyor) ~2 sn'de bir yeniden aranır
                basildi = self._dugmeye_bas(sayfa)
                self._asama("form_bekleniyor" if basildi else "form_acilmali")
            deneme += 1
            time.sleep(0.5)
            simdi = formlar(sayfa)
            boslar = [c for c in simdi if bos_mu(sayfa, c)]  # yeni açılan ya da portalın aynı çerçevede boşalttığı form
            if boslar:
                return next((c for c in reversed(boslar) if c.kimlik not in eskiler), boslar[-1])
            dolu_var = dolu_var or any(c.kimlik not in eskiler for c in simdi)
        ana = next((c for c in sayfa_cerceveleri(sayfa) if not c.ust), None)
        kod = "form_dolu" if dolu_var else "form_yok"
        self._tani = tanilama.doldurma(kod, None, None, sayfa_cerceveleri(sayfa), ana_harita(sayfa, ana))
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
            self.kayit.sifirla()
            self._son_form = None
            sonuc = self._doldur(form, bugun)
            if self._son_form is not None:
                self.kayit.doldu(sirket_id, referans, *self._son_form, sonuc.sonuc)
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
            sayfa = sayfayi_sec(self._portal_sayfalari(tarayici, kapi))
        except CdpHatasi as hata:  # sekme cevap vermiyorsa (açık bir tarayıcı uyarısı sayfayı bekletiyor olabilir) ayrı söylenir
            raise PortalHatasi("sayfa_cevapsiz" if hata.kod == "zaman_asimi" else "tarayici_kapali", hata.mesaj) from None
        try:
            try:
                cerceve = self._formu_bul(sayfa)
            except CdpHatasi as hata:
                raise PortalHatasi("sayfa_cevapsiz" if hata.kod in ("zaman_asimi", "tarayici_uyarisi") else "form_yok", hata.mesaj) from None
            self._asama("dolduruluyor")
            self._son_form = (sayfa.adres, cerceve)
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
            sayfa = sayfayi_sec(self._portal_sayfalari(tarayici, kapi))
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

    def kayit_asama(self, asama: str) -> None:
        """Kaydetme işinin aşaması (kayit_isi.py): "kaydediliyor" sürerken, "bitti" bitince — ekran canlı cümleyi buradan yazar."""
        with self._durum_kilidi:
            if self._is is not None:
                self._is.update(asama=asama, bitti=asama == "bitti")

    def kayit_tanisi(self, bilgi: dict[str, Any]) -> None:
        """Son "Kaydet" denemesinin sonucu tanılama dosyasına eklenir (kayit_isi.py çağırır)."""
        self._tani = tanilama.kayit(self._tani, bilgi)


def sayfa_cerceveleri(sayfa: Sayfa) -> list[Cerceve]:
    try:
        return sayfa.cerceveler()
    except CdpHatasi:
        return []
