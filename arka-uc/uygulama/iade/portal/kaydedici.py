"""
Taslağı kaydetme (T-223 toplu kesim) — doldurulmuş ve BÜTÜN adımları doğrulanmış formda "Kaydet"e basar, portalın mesajını okur ve
"kaydedildi mi" kararını verir. Tarayıcıyı bilmez: komutları bir yürütücü çalıştırır (kayit_isi.py gerçek tarayıcıyı, testler sahtesini).

Karar (Mehmet 07.12.2026 17:41, "evet"): toplu kesimde "Kaydet"e Parity basar — yalnız TASLAK; "Kaydet ve Gönder"e basılmaz, gönderme
insanda. Portalı Parity'yi yazan GÖRMEDİ; "Kaydet"ten sonra ne olduğu Tuğçe'nin kendi aracının kaydından biliniyor (bir mesaj kutusu
açılır, "Tamam" denir) ama mesajın YAZISI bilinmiyor. Bu yüzden:
- Basmadan önce form hâlâ BU faturayı taşıyor mu bakılır (VKN, asıl fatura numarası tabloda tam bir kez, satır sayısı); açık bir uyarı
  varsa ya da "Kaydet" düğmesi yoksa basılmaz (`Baslamadi` — hiçbir şey olmadı, kalem kilitlenmez).
- Basmadan HEMEN önce çağıran "basılıyor" kaydını yazar (`basmadan_once`): süreç o an ölse de kalem "kayıt belirsiz" kalır, ikinci kez
  doldurulmaz (mükerrer iade olmasın).
- Bastıktan sonra iki sonuç vardır: `kaydedildi` (mesaj TANINDI: kalıbı kişinin daha önce "bu, kaydedildi demek" dediği kalıplardan
  biri; kutu kapatılır) ya da `belirsiz` (mesaj tanınmadı · portal soru sordu · mesaj çıkmadı · başka pencere açıldı · bağlantı koptu).
  Belirsizde kutuya DOKUNULMAZ: insan okur, Parity'ye "kaydedilmiş" ya da "kaydedilmemiş" der. Tahmin yok (AGENTS kural 9).
- Mesajın kalıbı: küçük harf, Türkçe harf ayrımı yok, rakam taşıyan her sözcük # (belge numarası, tarih, sıra no değişir; cümle aynı kalır).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import tarif
from .cdp import CdpHatasi
from .doldurucu import Yurutucu

BEKLEME = 45.0  # "Kaydet"ten sonra portalın mesajı en çok bu kadar beklenir (saniye)
ARALIK = 0.3
_KAPATAN = ("tamam", "ok", "kapat")  # tek düğmeli bilgi kutusunun düğmesi
_TURLER = {"error": "hata", "warning": "uyari", "question": "soru"}


class Baslamadi(Exception):
    """"Kaydet"e BASILMADI: kod (form_degisti · uyari_acik · kaydet_yok · kaydet_kapali · baglanti) ve ayrıntı. `kayit_yazildi`: "basılıyor"
    kaydı yazılmıştı ama düğmeye basılamadı — çağıran kalemin kilidini geri alır."""

    def __init__(self, kod: str, ayrinti: dict[str, Any] | None = None, kayit_yazildi: bool = False) -> None:
        super().__init__(kod)
        self.kod, self.ayrinti, self.kayit_yazildi = kod, ayrinti or {}, kayit_yazildi


@dataclass
class KayitSonucu:
    sonuc: str  # kaydedildi · belirsiz
    neden: str = ""  # belirsizse: mesaj_taninmadi · mesaj_soru · mesaj_yok · pencere · baglanti
    mesaj: dict[str, Any] = field(default_factory=dict)  # portalın kutusu: baslik, metin, tur (bilgi · uyari · hata · soru)
    kalip: str = ""  # mesajın kalıbı (öğrenilen / tanınan)
    dugme_sayisi: int = 0  # formda kaç "Kaydet" düğmesi vardı (ilkine basılır)
    kutu_kapandi: bool = False
    sekme: str = ""  # kaydedildiyse formun sekmesi: kapandi · acik (kayit_isi.py doldurur)

    @property
    def taninabilir(self) -> bool:
        """Kişi "kaydedildi" derse bu mesaj öğrenilebilir mi: tek düğmeli, yazısı okunmuş BİLGİ kutusu. Soru, hata ve uyarı kutusu
        öğrenilmez: yanlışlıkla "kaydedildi" denen bir hata mesajı, sonraki her başarısız kaydı "kaydedildi" gösterirdi."""
        return self.neden == "mesaj_taninmadi" and bool(self.kalip) and self.mesaj.get("tur") == "bilgi"

    def disari(self) -> dict[str, Any]:
        """Ekrana giden hâl: portalın mesajı kişiye AYNEN gösterilir (kararı o verecek)."""
        return {"sonuc": self.sonuc, "neden": self.neden, "taninabilir": self.taninabilir, "sekme": self.sekme,
                "mesaj": {k: str(self.mesaj.get(k) or "")[:600] for k in ("baslik", "metin", "tur")}}


def mesaj_kalibi(metin: object) -> str:
    """Mesajın tanıma kalıbı: katlanmış yazı, rakam taşıyan sözcükler #; boşsa ''."""
    sozcukler = ["#" if re.search(r"\d", s) else s for s in tarif.kat(metin).split()]
    return " ".join(sozcukler)[:300]


def mesaj_turu(kutu: dict[str, Any]) -> str:
    """Kutunun türü: soru (birden çok düğme, tanınmayan tek düğme ya da soru simgesi) · hata · uyari · bilgi."""
    dugmeler = [str(d) for d in kutu.get("dugmeler") or []]
    if len(dugmeler) != 1 or dugmeler[0] not in _KAPATAN or kutu.get("simge") == "question":
        return "soru"
    return _TURLER.get(str(kutu.get("simge") or ""), "bilgi")


def _komut(yurutucu: Yurutucu, ad: str, arg: dict[str, Any], sure: float = 20.0) -> dict[str, Any]:
    try:
        return yurutucu.komut(ad, arg, sure)
    except CdpHatasi as hata:
        raise Baslamadi("baglanti", {"metin": hata.mesaj[:300]}) from None


def on_denetim(yurutucu: Yurutucu, form: dict[str, Any]) -> int:
    """Basmadan önce (yalnız okur): form hâlâ bu fatura mı, uyarı açık mı, "Kaydet" düğmesi var ve açık mı. Düğme sayısını döner."""
    vkn = _komut(yurutucu, "oku", {"bul": [{"id": tarif.FORM_KIMLIGI}]})
    asil = _komut(yurutucu, "depoda_ara", {"deger": form["asilFaturaNo"]})
    durum = _komut(yurutucu, "durum", {"bosOlmali": [], "izgara": tarif.IZGARA, "form": tarif.FORM_KIMLIGI})
    if durum.get("pencere"):
        raise Baslamadi("uyari_acik", dict(durum["pencere"]))
    ayni = (vkn.get("tamam") and str(vkn.get("okunan", "")).strip() == str(form["alici"]["kimlik"]).strip() and asil.get("sayi") == 1
            and durum.get("satir") == len(form["satirlar"]))
    if not ayni:
        raise Baslamadi("form_degisti", {"sayi": asil.get("sayi"), "satir": durum.get("satir")})
    _komut(yurutucu, "sakin", {"sure": 10000, "form": tarif.FORM_KIMLIGI}, 20.0)
    bak = _komut(yurutucu, "kaydet_bak", {"form": tarif.FORM_KIMLIGI})
    if bak.get("pencere"):
        raise Baslamadi("uyari_acik", dict(bak["pencere"]))
    if not bak.get("sayi"):
        raise Baslamadi("kaydet_yok")
    if bak.get("kapali"):
        raise Baslamadi("kaydet_kapali")
    return int(bak["sayi"])


def kaydet(yurutucu: Yurutucu, form: dict[str, Any], taninan_mi: Callable[[str], bool], basmadan_once: Callable[[], None],
           bekleme: float | None = None, saat: Callable[[], float] = time.monotonic, uyku: Callable[[float], None] = time.sleep) -> KayitSonucu:
    """Doldurulmuş formda "Kaydet"e basar. `Baslamadi` atarsa düğmeye basılmamıştır; dönen sonuç her zaman basıldıktan sonrasıdır."""
    sayi = on_denetim(yurutucu, form)
    basmadan_once()
    try:
        basildi = yurutucu.komut("kaydet_bas", {"form": tarif.FORM_KIMLIGI}, 20.0)
    except CdpHatasi as hata:  # komut gitti mi gitmedi mi bilinmiyor (ya da basınca tarayıcı uyarısı açıldı): basılmış sayılır
        return _kesildi(hata, sayi)
    if not basildi.get("tamam"):  # yardımcı son anda vazgeçti (araya uyarı girdi, düğme kayboldu): basılmadı
        kod = {"pencere": "uyari_acik", "dugme_bulunamadi": "kaydet_yok", "dugme_kapali": "kaydet_kapali"}.get(str(basildi.get("kod")), "baglanti")
        raise Baslamadi(kod, dict(basildi.get("ayrinti") or {}), kayit_yazildi=True)
    bitis, koptu = saat() + (BEKLEME if bekleme is None else bekleme), ""
    while True:
        try:
            cevap = yurutucu.komut("mesaj_oku", {"form": tarif.FORM_KIMLIGI}, 15.0)
            kutu, pencere = cevap.get("kutu"), cevap.get("pencere")
            if isinstance(kutu, dict):
                return _karar(yurutucu, kutu, taninan_mi, sayi)
            if isinstance(pencere, dict):
                return KayitSonucu("belirsiz", "pencere", {"baslik": pencere.get("baslik"), "metin": pencere.get("metin"), "tur": "hata"},
                                   dugme_sayisi=sayi)
            koptu = ""
        except CdpHatasi as hata:  # form çerçevesi o an yenileniyor ya da kapandı: süre dolana kadar yeniden bakılır
            if hata.kod == "tarayici_uyarisi":
                return _kesildi(hata, sayi)
            koptu = hata.mesaj[:300]
        if saat() >= bitis:
            return KayitSonucu("belirsiz", "baglanti" if koptu else "mesaj_yok", {"metin": koptu} if koptu else {}, dugme_sayisi=sayi)
        uyku(ARALIK)


def _kesildi(hata: CdpHatasi, sayi: int) -> KayitSonucu:
    """Tarayıcı uyarısı (alert) açıldıysa portalın sözü odur (`pencere`); değilse bağlantı koptu. İkisinde de sonuç belirsizdir."""
    uyari = hata.kod == "tarayici_uyarisi"
    return KayitSonucu("belirsiz", "pencere" if uyari else "baglanti", {"metin": hata.mesaj[:300], "tur": "hata" if uyari else ""}, dugme_sayisi=sayi)


def _karar(yurutucu: Yurutucu, kutu: dict[str, Any], taninan_mi: Callable[[str], bool], sayi: int) -> KayitSonucu:
    tur, kalip = mesaj_turu(kutu), mesaj_kalibi(kutu.get("metin"))
    mesaj = {"baslik": kutu.get("baslik"), "metin": kutu.get("metin"), "tur": tur}
    if tur == "soru":
        return KayitSonucu("belirsiz", "mesaj_soru", mesaj, dugme_sayisi=sayi)
    if not (tur == "bilgi" and kalip and taninan_mi(kalip)):
        return KayitSonucu("belirsiz", "mesaj_taninmadi", mesaj, kalip, sayi)
    return KayitSonucu("kaydedildi", "", mesaj, kalip, sayi, kutu_kapandi=kutuyu_kapat(yurutucu, str(kutu.get("metin") or "")))


def kutuyu_kapat(yurutucu: Yurutucu, metin: str) -> bool:
    """Yazısı `metin` olan tek düğmeli kutuyu kapatır; kutu değiştiyse, soru soruyorsa ya da bağlantı koptuysa dokunmaz (False)."""
    try:
        cevap = yurutucu.komut("mesaj_kapat", {"metin": metin}, 15.0)
    except CdpHatasi:
        return False
    return bool(cevap.get("tamam") and cevap.get("kapandi"))
