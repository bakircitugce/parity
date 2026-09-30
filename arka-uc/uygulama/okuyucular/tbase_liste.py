"""
T-Base liste dışa aktarımlarının ortak katmanı (T-42a) — "Investment List" (vadeli mevduat), ileride "Loans" ve "FX Transactions".

T-Base bu listeleri günlük raporla aynı "Export to Excel" yoluyla verir (03–07.08 gerçek dosyaları, beşi de aynı düzen): tek
sayfa, adı dosya adıyla aynı ("05082026 INVESTMENT"); 1. satır başlık; bütün hücreler METİN — tutar İngilizce yazım
("12,500,000.00"), tarih gün/ay/yıl ("31/07/2026"), IBAN dörtlü boşluklu, para birimi "TL". Bu dosya listelerin ORTAK
kurallarını tutar; her liste kendi okuyucusunda yalnız kendi kolonlarını ve kurallarını söyler (tbase_yatirim.py).

- Başlık satırı kolon ADLARINDAN bulunur, T-Base raporuyla aynı yazım esnekliğiyle (tbase._kolon_adi: büyük/küçük harf, boşluk,
  tire, nokta önemsiz); sırası değişse de okunur, fazla kolon yok sayılır. Aynı anlamdaki kolon iki kez geçerse hangisinin
  doğru olduğu tahmin edilmez: açık hata.
- Tarih: T-Base yazımı gg/aa/yyyy — YALNIZ "/" ile ve iki haneli gün/ay. tablo.tarih_hucresi bu yazımı bilerek reddeder (gün
  ≤ 12 iken gün/ay sırası tek başına belirsizdir); T-Base'in sırası gerçek dosyalarda doğrulandı ve okuyucuda güvenceye alınır:
  listenin günü dosya adı, sayfa adı ve yüklendiği günle aynı olmalı, satırın kendi günü (vadeli: Mature Date) bu günle
  karşılaştırılır. Excel tarih hücresi, "31.07.2026" ve "2026-07-31" gibi tek anlamlı yazımlar da okunur (tablo.tarih_hucresi).
- Tutar: metin de sayı hücresi de okunur ve AYNI değere çevrilir. 🔴 Tuğçe'nin 06.08 sayfasında değerler metin olarak
  yapıştırılmıştı; metin ile sayıyı eşit saymayan Excel kontrolü "False" verdi (tutar aynıydı). Yazım belgenin tek anlamlı metin
  tutarlarından bulunur (tablo.tutar_bicimi_sec), hücre tablo.tutar_hucresi ile çevrilir. Boş zorunlu tutar sıfır SAYILMAZ.
- IBAN iban.dogrula ile (sağlama), para birimi para.para_birimi_kodu ile ("TL" → TRY) — tek kaynaklar.
- Listenin günü: dosya adının ve sayfa adının başındaki ggaayyyy ile yüklendiği gün; uyuşmazlık açık hata.
  Neden sayfa adı da: boş liste ("bugün vadesi gelen mevduat yok") başka günün dosyasıysa satırlardan kanıt çıkmaz; T-Base
  sayfaya dışa aktarımın adını yazar, dosya sonradan yeniden adlandırılsa da sayfa adı kalır.
"""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from openpyxl import load_workbook

from .. import iban, para
from .eski_excel import sayfa_adi as _xls_sayfa_adi
from .tablo import OkumaHatasi, bos_mu, metin, tarih_hucresi, tutar_hucresi
from .tbase import _kolon_adi, addan_tarih, baglam_tarihi

_logger = logging.getLogger("parity.okuma")
BASLIK_ARAMA = 20  # başlık ilk satırlardan birinde aranır (T-Base'de 1. satır)
_TBASE_TARIHI = re.compile(r"(\d{2})/(\d{2})/(\d{4})")  # 31/07/2026 — gün/ay/yıl


def baslik_adlari(satir: Iterable[object]) -> set[str]:
    """Satırdaki başlıkların karşılaştırma yazımı (tbase._kolon_adi: "Mature Date" → "maturedate")."""
    return {_kolon_adi(deger) for deger in satir} - {""}


def kolon_yerleri(satir: Iterable[object], kolonlar: dict[str, str]) -> dict[str, tuple[int, ...]]:
    """Bir satırda alan → o alanın başlığının geçtiği kolonlar (sıfırdan). `kolonlar`: alan → T-Base'in başlık yazısı."""
    adlar = {_kolon_adi(baslik): alan for alan, baslik in kolonlar.items()}
    yerler: dict[str, tuple[int, ...]] = {}
    for sira, deger in enumerate(satir):
        alan = adlar.get(_kolon_adi(deger))
        if alan is not None:
            yerler[alan] = yerler.get(alan, ()) + (sira,)
    return yerler


def basligi_bul(satirlar: list[list[object]], kolonlar: dict[str, str], imza: Iterable[str]) -> tuple[int, dict[str, tuple[int, ...]]] | None:
    """İmzadaki alanların HEPSİNİN başlığı geçen ilk satır (ilk BASLIK_ARAMA satırda): (satırın sırası, alan → kolonlar); yoksa None."""
    gerekli = tuple(imza)
    for sira, satir in enumerate(satirlar[:BASLIK_ARAMA]):
        yerler = kolon_yerleri(satir, kolonlar)
        if all(alan in yerler for alan in gerekli):
            return sira, yerler
    return None


def tek_kolonlar(yerler: dict[str, tuple[int, ...]], kolonlar: dict[str, str], zorunlu: Iterable[str]) -> dict[str, int]:
    """Alan → tek kolon. Zorunlu kolon yoksa ya da bir kolon iki kez geçiyorsa OkumaHatasi("baslik") — eksik ya da çift kolon
    tahminle tamamlanmaz (hangi "Amount"un doğru olduğu bilinmez). Hata metninde T-Base'in başlık yazısı (`kolonlar`) geçer."""
    eksik = [kolonlar[alan] for alan in zorunlu if alan not in yerler]
    if eksik:
        raise OkumaHatasi("baslik", "listede şu kolonlar yok: " + ", ".join(eksik))
    cift = [kolonlar[alan] for alan in kolonlar if len(yerler.get(alan, ())) > 1]
    if cift:
        raise OkumaHatasi("baslik", "şu kolonlar birden çok kez geçiyor: " + ", ".join(cift) + " — hangisinin doğru olduğu tahmin edilmez")
    return {alan: yer[0] for alan, yer in yerler.items()}


def govde(satirlar: list[list[object]], baslik_sirasi: int) -> list[tuple[int, list[object]]]:
    """Başlıktan sonraki dolu satırlar, dosyadaki satır numarasıyla (1'den). Tamamen boş satır atlanır (T-Base sona boş satır koyabilir)."""
    return [(sira + 1, s) for sira, s in enumerate(satirlar) if sira > baslik_sirasi and not all(bos_mu(h) for h in s)]


def hucre(satir: list[object], kolon: int) -> object:
    """Satırın o kolondaki hücresi; satır kısa kalmışsa boş (None)."""
    return satir[kolon] if kolon < len(satir) else None


def tarih(deger: object) -> date:
    """T-Base tarihi: "31/07/2026" gün/ay/yıl — yalnız "/" ile, iki haneli gün ve ay ("5/8/2026" ya da "05-08-2026" T-Base yazımı
    değildir, hangi sırayla yazıldığı bilinmez). Excel tarih hücresi, "31.07.2026", "2026-07-31" de okunur. Başka her yazım hata."""
    if bos_mu(deger):
        raise OkumaHatasi("tarih", "tarih boş")
    yazi = metin(deger)
    eslesme = _TBASE_TARIHI.fullmatch(yazi)
    if eslesme:
        try:
            return date(int(eslesme.group(3)), int(eslesme.group(2)), int(eslesme.group(1)))
        except ValueError:
            raise OkumaHatasi("tarih", f"tarih geçersiz: '{yazi}' (T-Base yazımı gg/aa/yyyy)") from None
    try:
        return tarih_hucresi(deger)
    except OkumaHatasi as hata:
        if hata.kod != "tarih":
            raise  # formülün değeri kayıtlı değil: nedeni olduğu gibi kalsın
        raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:30]}' (T-Base yazımı gg/aa/yyyy, ör. 31/07/2026)") from None


def tutar(deger: object, bicim: str) -> Decimal:
    """Zorunlu tutar hücresi: metin (belgenin yazımıyla, `bicim` tr · en · belirsiz) ya da sayı hücresi, kuruşu kuruşuna.
    Boş hücre sıfır SAYILMAZ → OkumaHatasi("tutar"): "Other Tax" boşsa hesap sıfır varsayılarak kurulmaz."""
    okunan = tutar_hucresi(deger, bicim)
    if okunan is None:
        raise OkumaHatasi("tutar", "tutar boş (boş hücre sıfır sayılmaz)")
    return okunan


def hesap(deger: object) -> str:
    """IBAN: boşluksuz büyük harf, sağlaması denetlenmiş (tek hanesi yanlış yazılmış IBAN başka hesaba bağlanmasın)."""
    try:
        return iban.dogrula(metin(deger))
    except iban.IbanHatasi as hata:
        raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None


def para_birimi(deger: object) -> str:
    """Para birimi kodu: "TL" → TRY (para.py, tek kaynak); okunamazsa OkumaHatasi("deger")."""
    try:
        return para.para_birimi_kodu(metin(deger))
    except para.TutarHatasi as hata:
        raise OkumaHatasi("deger", str(hata)) from None


def sayfa_adi(icerik: bytes, bicim: str) -> str:
    """Excel dosyasının ilk sayfasının adı (T-Base dışa aktarım adını yazar); CSV'de ya da açılamazsa ""."""
    if bicim == "xls":
        return _xls_sayfa_adi(icerik)
    if bicim != "xlsx":
        return ""
    try:
        kitap = load_workbook(io.BytesIO(icerik), read_only=True)
    except Exception as hata:  # noqa: BLE001 — açılamayan kitap: sayfa adı yok; dosyanın kendisi tablo.satirlari_oku'da açık hata verir
        _logger.warning("sayfa adı okunamadı (%s); sayfa adı ↔ gün denetimi yapılamadı", type(hata).__name__)
        return ""
    try:
        return str(kitap.sheetnames[0]) if kitap.sheetnames else ""
    finally:
        kitap.close()


def liste_gunu(icerik: bytes, bicim: str, ad: str, gun: date | None) -> date | None:
    """Listenin günü: dosya adı ↔ yüklendiği gün (tbase.baglam_tarihi, aynı kural) ve sayfa adı ↔ bu gün. Uyuşmazsa
    OkumaHatasi("tarih"); üçünden hiçbiri tarih vermiyorsa None (çağıran açık hata verir)."""
    bilinen = baglam_tarihi(ad, gun)
    sayfa = addan_tarih(sayfa_adi(icerik, bicim))
    if sayfa is not None and bilinen is not None and sayfa != bilinen:
        raise OkumaHatasi("tarih", f"sayfa adındaki tarih ({sayfa:%d.%m.%Y}) listenin günüyle ({bilinen:%d.%m.%Y}) uyuşmuyor; dosya "
                                   "başka bir günün dışa aktarımı olabilir, doğru güne yüklenmeli")
    return bilinen or sayfa
