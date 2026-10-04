"""
Görüntüden okuma (OCR) altyapısı (T-53) — metin katmanı olmayan ya da anlamsız olan PDF'ler (Ziraat: tarama; Akbank: kodlu bitmap
yazı tipi) için. Sayfa görüntüye çevrilir (pypdfium2, 300 dpi), Tesseract (bilgisayarın içinde, internetsiz; Türkçe model) sözcük
kutularıyla okur; sözcükler satırlara gruplanır. Sayı hücreleri için ikinci geçiş: sütunun kırpıntısı rakam beyaz listesiyle
yeniden okunur (`hucre_oku`) — OCR'nin "/" ya da boşluk gibi hataları çoğunlukla böyle düzelir; düzelmeyen hücre açık hata olur.
OCR hiçbir zaman tek başına güvenilmez: okuyucular bakiye zincirini ve belgenin kendi toplamlarını denetler, tutmayan belge
insana düşer (dogrulama). Kaynak: satır = sayfadaki OCR satırı, sütun = sayfa.

Araç: `TESSERACT_KOMUTU` (yoksa PATH'teki `tesseract`, Windows'ta Program Files); dil dosyaları `TESSDATA_PREFIX` (yoksa geliştirici
klasörü arka-uc/.tessdata, yoksa sistemdeki). Kutu imajı Tesseract'ı apt ile taşır. Araç yoksa okuma "okuyucu_yok" der (sessiz değil).
Sayfa sayfa okunur ve okunan sayfa süreç içinde paylaşılır (ocr_sayfa.py, T-58): tespit belgenin yalnız başını okur (`tanima_satirlari`),
asıl okuma aynı sayfaları yeniden okumaz; aracın her hatası sayılır (ocr_araci.py).

Yön (T-117, ocr_yon.py): gerçek VakıfBank taramaları 180° ters geliyor; düz okumanın sözcük güveni düşükse yön Tesseract OSD ile bulunur,
görüntü döndürülür, sayfa yeniden okunur; okuyucular döndürülmüş görüntüyü alır (hücre yeniden okumaları aynı koordinatlarda).
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

from .. import para
from . import ocr_araci, ocr_sayfa
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi
from .teknik_hata import teknik_hata

DPI = 300
DIL = "tur"
_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
_GELISTIRICI_TESSDATA = Path(__file__).resolve().parents[2] / ".tessdata"


@dataclass(frozen=True)
class Sozcuk:
    metin: str
    sol: int
    ust: int
    gen: int
    yuk: int
    guven: float

    @property
    def sag(self) -> int:
        return self.sol + self.gen


@dataclass(frozen=True)
class OcrSatir:
    sayfa: int
    no: int
    sozcukler: tuple[Sozcuk, ...]

    @property
    def metin(self) -> str:
        return " ".join(s.metin for s in self.sozcukler)


def tesseract_komutu() -> str | None:
    aday = os.environ.get("TESSERACT_KOMUTU", "").strip()
    if aday:
        return aday if Path(aday).exists() or shutil.which(aday) else None
    yol = shutil.which("tesseract")
    if yol:
        return yol
    return str(_WINDOWS_TESSERACT) if _WINDOWS_TESSERACT.exists() else None


def kullanilabilir() -> bool:
    return tesseract_komutu() is not None


def _ortam() -> dict[str, str]:
    ortam = dict(os.environ)
    if not ortam.get("TESSDATA_PREFIX") and (_GELISTIRICI_TESSDATA / f"{DIL}.traineddata").exists():
        ortam["TESSDATA_PREFIX"] = str(_GELISTIRICI_TESSDATA)
    return ortam


@ocr_araci.izlenir  # T-58: hata yutulsa da sayılır (geçici hatayla çıkmış sonuç saklanmasın)
def _tesseract(png: bytes, ek_args: list[str]) -> str:
    komut = tesseract_komutu()
    if komut is None:
        raise OkumaHatasi("okuyucu_yok", "görüntüden okuma aracı (Tesseract) kurulu değil; görüntü PDF okunamaz")
    try:  # T-102: istisnanın adı ve aracın (İngilizce) hata çıktısı günlükte (teknik_hata), cümlede değil
        sonuc = subprocess.run([komut, "stdin", "stdout", *ek_args], input=png, capture_output=True, env=_ortam(), timeout=180)
    except (OSError, subprocess.TimeoutExpired) as hata:
        raise teknik_hata("ocr_calismadi", hata) from None
    if sonuc.returncode != 0:
        raise teknik_hata("ocr_hata_verdi", ayrinti=f"çıkış {sonuc.returncode}: {sonuc.stderr.decode('utf-8', 'replace').strip()}")
    return sonuc.stdout.decode("utf-8", "replace")


def _png(resim) -> bytes:  # type: ignore[no-untyped-def]
    tampon = io.BytesIO()
    resim.save(tampon, format="PNG")
    return tampon.getvalue()


@ocr_araci.izlenir  # T-58: çizim hatası da sayılır (bellek gibi geçici bir neden olabilir)
def sayfa_goruntuleri(icerik: bytes, dpi: int = DPI, sayfa_no: int | None = None) -> list:  # type: ignore[type-arg]
    """PDF sayfaları gri görüntü olarak (PIL); `sayfa_no` verilirse yalnız o sayfa (1'den; yoksa []). Açılamazsa OkumaHatasi("dosya")."""
    try:
        import pypdfium2 as pdfium  # noqa: PLC0415 — ağır bağımlılık yalnız gerektiğinde

        pdf = pdfium.PdfDocument(icerik)
        sayfalar = range(len(pdf)) if sayfa_no is None else range(sayfa_no - 1, min(sayfa_no, len(pdf)))
        return [pdf[i].render(scale=dpi / 72).to_pil().convert("L") for i in sayfalar]
    except OkumaHatasi:
        raise
    except Exception as hata:  # bozuk PDF ya da çizim hatası
        raise teknik_hata("pdf_goruntulenemedi", hata) from None  # T-102: istisnanın adı günlükte, cümlede değil


def _satirlar(resim, sayfa_no: int) -> list[OcrSatir]:  # type: ignore[no-untyped-def]
    """Tesseract TSV → satırlar (blok/paragraf/satır anahtarıyla gruplu, üstten alta, soldan sağa)."""
    tsv = _tesseract(_png(resim), ["-l", DIL, "--psm", "6", "tsv"])
    gruplar: dict[tuple[int, int, int], list[Sozcuk]] = {}
    for satir in tsv.splitlines()[1:]:
        p = satir.split("\t")
        if len(p) < 12 or not p[11].strip():
            continue
        try:
            gruplar.setdefault((int(p[2]), int(p[3]), int(p[4])), []).append(
                Sozcuk(p[11], int(p[6]), int(p[7]), int(p[8]), int(p[9]), float(p[10])))
        except ValueError:
            continue
    sirali = sorted(gruplar.values(), key=lambda s: (min(w.ust for w in s), min(w.sol for w in s)))
    return [OcrSatir(sayfa_no, no, tuple(sorted(s, key=lambda w: w.sol))) for no, s in enumerate(sirali, start=1)]


def _osd(resim) -> str:  # type: ignore[no-untyped-def]
    """Tesseract yön tespiti (OSD, psm 0) çıktısı; yalnız şüpheli sayfada çağrılır (ocr_yon.yonu_duzelt)."""
    return _tesseract(_png(resim), ["--psm", "0"])


def _sayfa_ciz(icerik: bytes, sayfa_no: int) -> list:  # type: ignore[type-arg]
    return sayfa_goruntuleri(icerik, sayfa_no=sayfa_no)


def oku(icerik: bytes) -> tuple[list, list[OcrSatir]]:  # type: ignore[type-arg]
    """(yönü düzeltilmiş sayfa görüntüleri — okuyucu hücreyi bunlardan yeniden okur, OCR satırları); bütün sayfalar. Okunmuş sayfa
    süreç içinde yeniden okunmaz (ocr_sayfa.py; yön: ocr_yon.py, T-117)."""
    return ocr_sayfa.sayfalari_oku(icerik, _sayfa_ciz, _satirlar, _osd)


def tanima_satirlari(icerik: bytes) -> list[OcrSatir]:
    """Tür tespiti için belgenin başı: ilk ocr_sayfa.TANIMA_SATIRI OCR satırı tamamlanana kadarki sayfalar (bütün belge okunmaz)."""
    return ocr_sayfa.sayfalari_oku(icerik, _sayfa_ciz, _satirlar, _osd, satir_esigi=ocr_sayfa.TANIMA_SATIRI)[1]


def hucre_oku(resim, sol: int, ust: int, sag: int, alt: int, karakterler: str = "0123456789.,-") -> str:  # type: ignore[no-untyped-def]
    """Sayfanın bir hücresini (sütun ayracından ayracına, satır yüksekliğince) rakam beyaz listesiyle tek satır olarak yeniden okur.
    Rakamlar dilden bağımsızdır; beyaz liste İngilizce modelde güvenilir çalışır (Türkçe modelde boş dönebiliyor)."""
    pay = 6
    kirp = resim.crop((max(0, sol), max(0, ust - pay), max(sol + 1, sag), alt + pay))
    kirp = kirp.resize((kirp.width * 2, kirp.height * 2))
    return _tesseract(_png(kirp), ["-l", "eng", "--psm", "7", "-c", f"tessedit_char_whitelist={karakterler}"]).strip().replace(" ", "")


_KARISAN = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8", "Z": "2"})


def rakamlastir(yazi: str) -> str:
    """Sayı/tarih/IBAN hücresinde OCR'nin harfe benzettiği rakamlar geri çevrilir (O→0, l→1, S→5, B→8, Z→2); boşluk atılır."""
    return yazi.translate(_KARISAN).replace(" ", "")


def tutari_bakiyeden_duzelt(hareketler: list, acilis) -> list:  # type: ignore[no-untyped-def]
    """Görüntüden okunan tutar bakiye zinciriyle tutmuyorsa: bankanın bakiye sütunu ardışık iki satırda tutarlıysa (bir SONRAKİ satır
    bu bakiyeden zincirlenebiliyorsa) tutar bakiyeden türetilir ve açıklamaya okunan değerle birlikte not düşülür — iki bağımsız
    bakiye okuması + aritmetik, tek bir tutar okumasından güçlüdür. Son satırda ya da sonraki satır da tutmuyorsa düzeltme yapılmaz
    (bakiye zinciri denetimi belgeyi OKUNAMADI yapar). Sessiz düzeltme yok: not açıklamada görünür."""
    sonuc = list(hareketler)
    onceki = acilis
    for i, h in enumerate(sonuc):
        if onceki is not None and h.bakiye is not None and onceki + h.tutar != h.bakiye:
            turetilen: Decimal = h.bakiye - onceki
            sonraki = sonuc[i + 1] if i + 1 < len(sonuc) else None
            if sonraki is not None and sonraki.bakiye is not None and h.bakiye + sonraki.tutar == sonraki.bakiye:
                sonuc[i] = replace(h, tutar=turetilen, aciklama=f"{h.aciklama} [görüntü okuma: tutar bakiye sütunundan düzeltildi; okunan {para.tutar_yaz(h.tutar, 'tr')}]".strip())
        onceki = h.bakiye
    return sonuc


def bakiyeyi_turet(hareketler: list, acilis) -> list:  # type: ignore[no-untyped-def]
    """Görüntüden okunamayan bakiye (None) önceki bakiye + tutardan türetilir — yalnız bir SONRAKİ satır bu türetilen bakiyeden
    zincirleniyorsa (tanık): tutar da yanlış okunmuşsa tanık tutmaz, türetme yapılmaz. Son satırda tanık yoktur → OKUNAMADI (kapanış
    tahmin edilmez). 🔴 Gerçek Akbank 11.05 (T-117): bakiye hücresinde '/' ('##,###,##/#.##'), iki okuma da tutmadı, 7 hesap düşüyordu.
    Not açıklamada görünür; sessiz düzeltme yok."""
    sonuc = list(hareketler)
    onceki = acilis
    for i, h in enumerate(sonuc):
        if h.bakiye is None:
            if onceki is None:
                raise OkumaHatasi("tutar", f"satır {h.kaynak.satir}: bakiye okunamadı, önceki bakiye de bilinmiyor")
            turetilen = onceki + h.tutar
            sonraki = sonuc[i + 1] if i + 1 < len(sonuc) else None
            if sonraki is None or sonraki.bakiye is None or turetilen + sonraki.tutar != sonraki.bakiye:
                raise OkumaHatasi("tutar", f"sayfa {h.kaynak.sutun} satır {h.kaynak.satir}: bakiye hücresi okunamadı ve tanık satır yok (son satır ya da sonraki satır zincirlenmiyor)")
            sonuc[i] = replace(h, bakiye=turetilen, aciklama=f"{h.aciklama} [görüntü okuma: bakiye hücresi okunamadı, önceki bakiye + tutardan türetildi; sonraki satır doğruladı]".strip())
        onceki = sonuc[i].bakiye
    return sonuc


def tutar_dene(metin: str, desen: re.Pattern[str], bicim: str) -> Decimal | None:
    """Yazım desene uyuyor VE para kuralıyla çözülüyorsa tutar, değilse None. OCR şekli tutan ama bozuk yazım üretebilir
    ('01,098,765,432.10' gibi — sayı uydurma: başa fazladan sıfır) — böyle bir değer para.tutar_coz'da hata verir; çağıran hücreyi
    yeniden okur ya da OKUNAMADI der, hata sunucuya sıçramaz (gerçek Akbank belgesi, T-52)."""
    if not desen.match(metin):
        return None
    try:
        return para.tutar_coz(metin, bicim)  # type: ignore[arg-type]
    except para.TutarHatasi:
        return None


def para_birimi_oku(resim, sozcukler: list[Sozcuk]) -> str | None:  # type: ignore[no-untyped-def]
    """Etiketin değer sözcüklerinden bilinen bir para birimi; yoksa değer alanı büyük harf beyaz listesiyle yeniden okunur.
    Bilinen listede olmayan yazım (OCR 'TRY' → 'ARE' karışması) kabul edilmez → None (çağıran OKUNAMADI der)."""
    for w in sozcukler:
        try:
            return para.bilinen_para_birimi(w.metin)
        except para.TutarHatasi:
            continue
    if not sozcukler:
        return None
    yeniden = hucre_oku(resim, sozcukler[0].sol - 4, min(w.ust for w in sozcukler), sozcukler[-1].sag + 4,
                        max(w.ust + w.yuk for w in sozcukler), "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    for aday in (yeniden, yeniden[-3:], yeniden[:3]):
        try:
            return para.bilinen_para_birimi(aday)
        except para.TutarHatasi:
            continue
    return None


SUTUN_PAYI = 40  # piksel (300 dpi): sağa hizalı sayının sağ kenarı başlığın sağ kenarından en çok bu kadar sapar


def sutun_sozcukleri(satir: OcrSatir, hedef_sag: int, pay: int = SUTUN_PAYI) -> list[Sozcuk]:
    """Sağa hizalı sayı sütununun hücresi: sağ kenarı başlığın sağ kenarına `pay` piksel içinde olan sözcükler. Sütunlar arasındaki
    gürültü ('oo' gibi küçük lekeler) ve başlığın soluna taşan geniş sayı (1,098,765,432.10) böylece hücreye karışmaz — eski kural
    (başlığın sol kenarından aralık) gerçek Akbank belgesinde 'oo' + sayıyı '001,234,…' diye birleştiriyordu (T-52).
    OCR sayıyı böldüyse hemen soldaki parça da hücreye alınır: sol parça ayraçla ya da işaretle bitiyorsa ('-1,' / '-') ya da sağ parça
    ayraçla başlıyorsa (',400,000.00' — gerçek Akbank belgesi 04.08) ve sol parça işaret+rakam ya da binlik gruplu rakamsa ('-5,000' +
    ',000,000.00' — 🔴 gerçek Akbank 07.05 ve 14.07, T-117: sol parça virgün içerdiği için alınmıyor, 7 hesap OKUNAMADI oluyordu)."""
    sozcukler = sorted(satir.sozcukler, key=lambda w: w.sol)
    secilen = [w for w in sozcukler if abs(w.sag - hedef_sag) <= pay]
    if not secilen:
        return []
    ilk = sozcukler.index(secilen[0])
    while ilk > 0:
        komsu = sozcukler[ilk - 1]
        metin = rakamlastir(komsu.metin)
        sag_parca = rakamlastir(secilen[0].metin)
        bolunmus = metin.endswith((",", ".")) or metin in ("-", "+") or (sag_parca.startswith((",", ".")) and re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})*", metin) is not None)
        if secilen[0].sol - komsu.sag <= 12 and bolunmus:
            secilen.insert(0, komsu)
            ilk -= 1
        else:
            break
    return secilen


def sutun_metni(satir: OcrSatir, hedef_sag: int, pay: int = SUTUN_PAYI) -> tuple[str, list[Sozcuk]]:
    """Hücrenin sözcükleri (sutun_sozcukleri) boşluksuz birleştirilir."""
    parcalar = sutun_sozcukleri(satir, hedef_sag, pay)
    return "".join(w.metin for w in parcalar), parcalar


def hucre_yeniden_oku(resim, parcalar: list[Sozcuk], karakterler: str = "0123456789.,-") -> str:  # type: ignore[no-untyped-def]
    """Hücrenin kendi sözcüklerinin kapladığı alan (biraz payla) rakam beyaz listesiyle yeniden okunur."""
    return hucre_oku(resim, min(w.sol for w in parcalar) - 6, min(w.ust for w in parcalar), max(w.sag for w in parcalar) + 6,
                     max(w.ust + w.yuk for w in parcalar), karakterler)


def etiket_degeri(s: OcrSatir, etiket: str) -> list[Sozcuk]:
    """"Etiket : değer…" satırında iki noktadan sonraki sözcükler (etiket bir ya da birkaç sözcük; düz yazımla karşılaştırılır). OCR'nin
    iki nokta yerine gördüğü işaretler ('»', '—', '.') ve tek harflik gürültü ('Oo') atlanır (gerçek taramalar, T-52). Etiket yoksa []."""
    sozcukler = list(s.sozcukler)
    for i in range(len(sozcukler)):
        j = next((k for k in range(i + 1, min(i + 4, len(sozcukler)) + 1) if duz_yazi(" ".join(w.metin for w in sozcukler[i:k])).rstrip(":") == etiket), None)
        if j is not None:
            kalan = sozcukler[j:]
            while kalan and (kalan[0].metin in (":", "-:", "—:", "—", "-", "e", "o", "Oo", "O") or not any(ch.isalnum() for ch in kalan[0].metin)):
                kalan = kalan[1:]
            if kalan and kalan[0].metin.startswith(":"):
                kalan[0] = Sozcuk(kalan[0].metin.lstrip(":").strip(), kalan[0].sol, kalan[0].ust, kalan[0].gen, kalan[0].yuk, kalan[0].guven)
                if not kalan[0].metin:
                    kalan = kalan[1:]
            return kalan
    return []
