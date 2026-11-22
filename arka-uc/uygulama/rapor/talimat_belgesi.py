"""
Hazine talimatı rapora girer (T-217) — Tuğçe 22.11.2026: "Aslında talimatları buldu ama standart excele eklemedi". İlk istek 10.10 (Word 2
§Hazine: "talimat PDF'leri … Excel'in FX/Investment/Loan sayfalarına iliştirilsin"); T-197'de "Excel'e gömme bekliyor" diye kalmış, sonra
unutulmuştu. Ürün sahibi 22.11: "resim olsun, asılları da paketine girsin".

- Hangi talimatlar — KULLANILAN talimatlar: çalıştırmanın bir T-Base satırına (vadeli ya da döviz) bağladığı talimat dosyası
  (talimat_eslesme: eşleşti / tutmuyor / paylaşılan). Satırsız ve okunamayan talimat girmez: T-176 / T-184'ün kuralı — standart Excel'e ve
  kanıt paketine yalnız çalıştırmanın kullandığı belge girer; ötekiler raporun Dosyalar sayfasında ve ekranın uyarılarında durur. Kural
  tek yerde (KULLANILAN_TALIMAT): kanıt paketinin seçimi (veri._PAKETE_GIRER) ve standart Excel'in resimleri aynı kuraldan çıkar.
- Standart Excel: vadeli satırlarına bağlanan talimatların SAYFA RESMİ "Investment (Vadeli)" sayfasında, döviz işlemlerine bağlananlarınki
  "FX (Döviz)" sayfasında — Tuğçe'nin elle yaptığı gibi (85 gerçek dosyasında Investment'ta gömülü nesne 0, resim 242: T-Base listesinin
  ekran görüntüsü ve her vadeli için talimatın sayfa resmi; FX'te de döviz alım talimatının sayfa resmi). Resim: e-imza zarfı açılır
  (talimat/zarf.belge), sayfalar PDFium ile 96 DPI çizilir (okuyucular/pdfium_kilidi — süreçteki tek kilit), boş kenarlar PAY payla
  kırpılır, çok sayfalıysa sayfalar alt alta tek resim. Aynı dosya → aynı baytlar (standart Excel aynı çalıştırma için her indirmede aynı).
  Yer: sayfanın T-Base Parity görünümünün altında (Investment: listenin görünümü; FX: F6'daki durum satırı) BOSLUK_SATIR boş satırla,
  F'den başlayarak yan yana (SIRADA tanesi bir sırada; Tuğçe'nin 17.07 dosyasındaki gibi üçlü), sonraki sıra en uzun resmin altından. Her
  resmin üst satırında dosyanın adı ve T-Base listesindeki satırı (resim belgenin kendisidir, Parity görünümü değil; yazı hangi dosya
  olduğunu söyler). Sıra listedeki satır sırası; paylaşılan talimat bir kez, ilk satırında. Yatay yer sütun genişliklerinden Tuğçe'nin
  ekran ölçüsüyle (simge_dizilisi._Sutunlar); dikey yer satır yüksekliklerinden (punto, ekrandan bağımsız).
- Çizilemeyen talimat (bozuk PDF) sessizce düşmez: resmin yerinde "Talimatın resmi çizilemedi" yazar, günlüğe uyarı düşer; rapor yine iner.
- Kanıt paketi: kullanılan talimatların ASILLARI yüklendiği gibi (e-imza zarfıyla) kaynak/'a girer (veri.kaynak_dosyalar).
- Talimat kontrolü (TALIMAT_KONTROLU) kapalıyken yapılmış çalıştırmada eşleşme kaydı yoktur: Excel de paket de bugünküyle birebir.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from typing import Sequence

import psycopg
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from PIL import Image, ImageChops

from ..okuyucular.pdfium_kilidi import sayfa_resimleri
from ..talimat.zarf import belge
from .simge_dizilisi import _Sutunlar  # noqa: PLC2701 — sütunların Tuğçe'nin ekran ölçüsü tek kaynaktan (simge dizilişiyle aynı)
from .standart_ortak import resim_ekle

gunluk = logging.getLogger("parity.rapor")

KULLANILAN = "('eslesti', 'tutmuyor', 'paylasilan')"  # talimat_eslesme durumları: talimat bir satıra bağlandı
# Çalıştırmanın kullandığı talimat dosyaları (%s = çalıştırma) — kanıt paketinin seçimi bunu alt sorgu olarak alır (veri._PAKETE_GIRER)
KULLANILAN_TALIMAT = (f"SELECT t.dosya_id FROM talimat_eslesme t WHERE t.calisma_id = %s AND t.dosya_id IS NOT NULL AND t.durum IN {KULLANILAN} "
                      "AND (t.islem_mutabakati_id IS NOT NULL OR t.islem_doviz_id IS NOT NULL)")
OLCEK = 96 / 72  # PDF noktası başına piksel: 96 DPI (Excel resmi bu ölçüyle yerleştirir: %100'de sayfanın gerçek boyu)
PAY = 24  # kırpılan kenarlarda bırakılan beyaz (px)
BOSLUK_SATIR = 2  # Parity görünümünün altı ile ilk sıranın yazısı arasında; sıralar arasında da
SIRADA = 3  # bir sıradaki en çok resim
ARALIK_EMU = 30 * 9525  # yan yana resimler arasında 30 px (96 DPI)
EMU_PX, EMU_PT, VARSAYILAN_PT = 9525, 12700, 15.0  # resim pikseli (openpyxl, 96 DPI), punto; yüksekliği tanımsız satır 15 pt
F_SUTUNU = 5  # 0 tabanlı: Parity görünümü ve Tuğçe'nin ekran görüntüsü F'den başlar
# liste → (satır tablosu, talimat_eslesme'deki bağ kolonu, resmin yazısındaki liste adı, raporun Dosyalar sayfasındaki GOMME kodu)
LISTELER = {"vadeli": ("islem_mutabakati", "islem_mutabakati_id", "T-Base listesinde", "talimat_resmi"),
            "doviz": ("islem_doviz", "islem_doviz_id", "T-Base FX listesinde", "talimat_resmi_doviz")}


@dataclass(frozen=True)
class GomulecekTalimat:
    ad: str  # yüklenen ad (resmin üstündeki yazıda)
    satirlar: tuple[int, ...]  # bağlandığı satırların T-Base listesindeki numaraları
    icerik: bytes  # dosyanın kendisi (e-imza zarfı ya da PDF)
    liste: str = "vadeli"  # "vadeli" → Investment sayfası, "doviz" → FX sayfası


def gomulecek_talimatlar(bag: psycopg.Connection, calisma: int, liste: str = "vadeli") -> list[GomulecekTalimat]:
    """Standart Excel'e sayfa resmi konacak talimatlar: çalıştırmanın `liste` satırlarına (vadeli ya da döviz) bağlananlar, listedeki ilk
    satırlarının sırasıyla (aynı satırda dosya numarası). Paylaşılan talimat bir kez, bütün satırlarıyla."""
    tablo, kolon = LISTELER[liste][:2]
    return [GomulecekTalimat(str(ad), tuple(int(n) for n in nolar), bytes(icerik), liste) for _, ad, icerik, nolar in bag.execute(
        "SELECT d.id, d.ad, d.icerik, array_agg(DISTINCT m.satir_no ORDER BY m.satir_no) FROM talimat_eslesme t "
        f"JOIN {tablo} m ON m.id = t.{kolon} JOIN dosya d ON d.id = t.dosya_id "
        f"WHERE t.calisma_id = %s AND t.durum IN {KULLANILAN} GROUP BY d.id ORDER BY min(m.satir_no), d.id", (calisma,)).fetchall()]


def resmi_konan_talimatlar(bag: psycopg.Connection, calisma: int) -> dict[int, str]:
    """Sayfa resmi konan talimat dosyası → raporun Dosyalar sayfasındaki GOMME kodu (vadeli: Investment, döviz: FX); içerik okunmaz."""
    return {int(k): LISTELER["doviz" if doviz else "vadeli"][3] for k, doviz in bag.execute(
        f"SELECT DISTINCT t.dosya_id, t.islem_doviz_id IS NOT NULL FROM talimat_eslesme t WHERE t.calisma_id = %s AND t.dosya_id IS NOT NULL "
        f"AND t.durum IN {KULLANILAN} AND (t.islem_mutabakati_id IS NOT NULL OR t.islem_doviz_id IS NOT NULL) ORDER BY 1", (calisma,)).fetchall()}


def _kirp(sayfa: Image.Image) -> Image.Image:
    """Boş (beyaz) kenarları PAY bırakarak kırpar; bütünüyle boş sayfa olduğu gibi kalır."""
    kutu = ImageChops.difference(sayfa, Image.new(sayfa.mode, sayfa.size, "white")).getbbox()
    if kutu is None:
        return sayfa
    sol, ust, sag, alt = kutu
    return sayfa.crop((max(0, sol - PAY), max(0, ust - PAY), min(sayfa.width, sag + PAY), min(sayfa.height, alt + PAY)))


def _alt_alta(sayfalar: list[Image.Image]) -> Image.Image:
    """Sayfalar tek resimde alt alta, aralarında PAY boşluk (çok sayfalı talimatın ikinci sayfası sessizce düşmesin)."""
    if len(sayfalar) == 1:
        return sayfalar[0]
    tuval = Image.new("RGB", (max(s.width for s in sayfalar), sum(s.height for s in sayfalar) + PAY * (len(sayfalar) - 1)), "white")
    ust = 0
    for s in sayfalar:
        tuval.paste(s, (0, ust))
        ust += s.height + PAY
    return tuval


def talimat_png(icerik: bytes) -> bytes | None:
    """Talimat dosyasının (zarf ya da PDF) sayfa resmi, PNG. Açılamaz ya da çizilemezse None ve günlüğe uyarı (çağıran yerine not yazar)."""
    pdf = belge(icerik)
    if pdf is None:
        gunluk.warning("talimat resmi: dosya e-imza zarfı ya da PDF değil (%d bayt)", len(icerik))
        return None
    try:
        sayfalar = sayfa_resimleri(pdf, OLCEK, "RGB")
    except Exception as hata:  # noqa: BLE001 — pypdfium2'nin her hatası; resim yerine sayfada açık not, rapor yine iner
        gunluk.warning("talimat resmi: sayfa çizilemedi: %s", hata)
        return None
    if not sayfalar:
        gunluk.warning("talimat resmi: PDF'te sayfa yok")
        return None
    tampon = io.BytesIO()
    _alt_alta([_kirp(s) for s in sayfalar]).save(tampon, format="PNG")
    return tampon.getvalue()


def _satir_emu(ws: Worksheet, satir: int) -> int:
    yukseklik = ws.row_dimensions[satir].height if satir in ws.row_dimensions else None
    return round((yukseklik or ws.sheet_format.defaultRowHeight or VARSAYILAN_PT) * EMU_PT)


def _son_satir(ws: Worksheet, ilk: int, yukseklik_px: int) -> int:
    """`ilk` satırın başına çapalanan `yukseklik_px` boyundaki resmin bittiği satır (1 tabanlı)."""
    kalan, satir = yukseklik_px * EMU_PX, ilk
    while kalan > _satir_emu(ws, satir):
        kalan -= _satir_emu(ws, satir)
        satir += 1
    return satir


def _yazi(talimat: GomulecekTalimat) -> str:
    nolar = ", ".join(str(n) for n in talimat.satirlar)
    return f"Talimat: {talimat.ad} — {LISTELER[talimat.liste][2]} satır {nolar}"


def _sutun_basi(sutunlar: _Sutunlar, x: int) -> int:
    """`x`te ya da ondan sonra başlayan ilk sütun (0 tabanlı): resim sütunun sol kenarına çapalanır, yazısı aynı sütunda başlar."""
    sutun, ofset = sutunlar.capa(x)
    return sutun if ofset == 0 else sutun + 1


def talimat_resimlerini_ekle(ws: Worksheet, talimatlar: Sequence[GomulecekTalimat], gorunum_satiri: int, gorunum_px: int) -> None:
    """Talimatların sayfa resimlerini Parity görünümünün (`gorunum_satiri`na çapalı, `gorunum_px` boyunda) altına dizer; her resmin üst
    satırında yazısı. Çizilemeyen talimatın yerinde yalnız not (resim yok)."""
    if not talimatlar:
        return
    sutunlar = _Sutunlar(ws)
    yazi_satiri = _son_satir(ws, gorunum_satiri, gorunum_px) + BOSLUK_SATIR + 1
    for bas in range(0, len(talimatlar), SIRADA):
        x, en_alt = sutunlar.sol(F_SUTUNU), yazi_satiri
        for talimat in talimatlar[bas:bas + SIRADA]:
            sutun = _sutun_basi(sutunlar, x)
            png = talimat_png(talimat.icerik)
            hucre = ws.cell(row=yazi_satiri, column=sutun + 1)
            if png is None:
                hucre.value = f"Talimatın resmi çizilemedi: {talimat.ad} — dosya kanıt paketinde"
                x = sutunlar.sol(sutun) + 645 * EMU_PX + ARALIK_EMU  # gerçek talimatın kırpılmış eni kadar yer: sıradaki kaymasın
                continue
            hucre.value = _yazi(talimat)
            resim = Image.open(io.BytesIO(png))
            resim_ekle(ws, png, f"{get_column_letter(sutun + 1)}{yazi_satiri + 1}")
            en_alt = max(en_alt, _son_satir(ws, yazi_satiri + 1, resim.height))
            x = sutunlar.sol(sutun) + resim.width * EMU_PX + ARALIK_EMU
        yazi_satiri = en_alt + BOSLUK_SATIR + 1
