"""
Kanıt paketi (ZIP) — denetçiye "bu sonuç hangi dosyalardan, hangi ayarlarla, kimlerin onayıyla çıktı?" sorusunun cevabı.

İçerik (tanımlı liste, test edilir):
  OKUBENI.txt           paketin anlatımı ve özetlerin nasıl denetleneceği
  icindekiler.json      gün, çalıştırma, ayarlar, onaylar, hazine ve muhasebe teyidi ("teyit": nereden · kim · ne zaman; ekip
                        ekip ham kayıtları "oklar"da — T-120), dosyalar ve pakette her parçanın SHA-256 özeti
  rapor.xlsx            günün mutabakat raporu (işlem mutabakatı açıkken Investment / Loan / FX sayfalarıyla; OKUBENI onları da sayar)
  sonuclar.csv          sonuç tablosu (UTF-8, noktalı virgül, tutarlar 1234.56)
  denetim_kaydi.csv     o güne ait denetim kaydı (kim, ne zaman, ne yaptı)
  kaynak/<no>_<ad>      T-Base raporu, vadeli listesi ve yalnız raporun hesaplarına ait ekstreler, yüklendiği gibi (T-184,
                        rapor/veri.kaynak_dosyalar); T-217'den beri çalıştırmanın T-Base satırlarına bağladığı hazine talimatları da
                        (e-imza zarfıyla; OKUBENI o zaman bunu da söyler — TALIMAT_SATIRI); günün öteki dosyaları raporun Dosyalar
                        sayfasında ve icindekiler.json'da kalır.
                        <no> banka → IBAN → dosya numarası sırasının sıra numarasıdır (T-189, rapor/belge_sirasi.py; eskiden dosya
                        numarasıydı), iki haneye (dosya 100'ü aşarsa üç) sıfırla doldurulur ki klasör listesi de bu sırada görünsün.
                        <ad> ekstrenin GÖRÜNEN adıdır (T-188, rapor/ekstre_adi.py: "GGAAYYYY BANKA SON4 PB" + uzantı; ekstresiz ya da
                        bankası bilinmeyen dosyada yüklendiği ad). Hangi parçanın hangi yüklenen dosya olduğu icindekiler.json
                        "kaynaklar"da (parça, dosya numarası, yüklenen ad)
Bütün zaman damgaları çalıştırmanın zamanıdır; aynı çalıştırma için paket bayt bayt aynıdır. icindekiler.json kişiyi kimliğiyle
(kullanıcı adı, değişmez) yazar; ad soyad rapor.xlsx'te, işlem anında kayda yazılmış hâliyle (T-89, rapor/veri.kisi).
🔴 T-57 denetimi (29.09): onaylayanın ad soyadı (profilden her an değişebilir) içindekiler.json'a canlı giriyordu; kişi adını
değiştirince kapanmış günün paketi başka baytlarla iniyordu. T-89'un kayıttaki ad soyad alanları da (onaylayanAdSoyad, kaydedenAdSoyad)
içindekilere girmez: eski çalıştırmaların paketi bu sürümle de bayt bayt aynı kalsın. Bilinen açık (T-57 keşfi, ayrı iş): şirket ve banka
adı hâlâ canlı tablodan gelir; ana liste yeniden yüklenip bu adlar değişirse paket de değişir.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from dataclasses import dataclass

from .. import __version__
from ..mutabakat.teyit import teyit_ozeti
from .excel import excel_olustur
from .islem_etiketleri import ISLEM_SAYFALARI
from .stil import Marka
from .veri import RaporVerisi

OKUBENI = """Parity — kanıt paketi

Bu paket bir günün banka mutabakatının kanıtıdır.
- rapor.xlsx: günün mutabakat raporu ({sayfalar}).
- sonuclar.csv: aynı sonuç tablosu, makinece okunur biçimde.
- denetim_kaydi.csv: o güne ait bütün işlemler (kim, ne zaman, ne yaptı).
- kaynak/: sonuçların çıktığı dosyalar, yüklendiği gibi: T-Base raporu, vadeli listesi ve yalnız
  bu şirketin rapordaki hesaplarına ait ekstreler. Günün öteki dosyaları (başka şirketin ekstresi,
  listede olmayan hesap, tanınmayan dosya) raporun Dosyalar sayfasında adıyla durur, pakete konmaz.
  Dosyalar banka adı, sonra IBAN sırasında numaralıdır (bankasız dosya — T-Base raporu — önde).
  Ekstrenin adı "GGAAYYYY BANKA SON4 PB" (tarih, banka, IBAN'ın son 4 hanesi, para birimi; çok
  hesaplı belgede "N HESAP"); hangi numaranın hangi yüklenen dosya olduğu, yüklendiği adıyla,
  icindekiler.json "kaynaklar" listesinde.
{talimat}- icindekiler.json: her parçanın SHA-256 özeti. Bir dosyanın değişmediğini denetlemek için:
    Windows:  certutil -hashfile <dosya> SHA256
    Linux:    sha256sum <dosya>
  Çıkan değer icindekiler.json'daki değerle aynı olmalı.
"""


# T-217: kaynak/'ta hazine talimatı varsa OKUBENI bunu da söyler; yoksa metin bugünküyle bayt bayt aynı (eski paketler değişmesin)
TALIMAT_SATIRI = """- kaynak/'ta ayrıca bu çalıştırmanın T-Base satırlarına bağladığı hazine talimatları var, yüklendiği gibi
  (e-imza zarfıyla). Satıra bağlanmayan ya da okunamayan talimat raporun Dosyalar sayfasında durur,
  pakete konmaz.
"""
_SAYFALAR = "Özet, Sonuçlar, Dosyalar, Daily Transactions"
# İçindekilere girmeyen ad alanları: profilin bugünkü adı (değişebilir) ve T-89'un kayıttaki adı (eski paketler aynı kalsın; bkz. dosya başı)
_AD_ALANLARI = frozenset({"adSoyad", "onaylayanAdSoyad", "kaydedenAdSoyad"})


@dataclass(frozen=True)
class KaynakDosya:
    """Paketin kaynak/ parçası: sıra numarası (T-189 banka sırasında, 1'den), yüklenen ad (icindekiler.json'a), görünen ad (T-188;
    parçanın adı — rapor/ekstre_adi.py), yüklenen dosyanın numarası, içerik."""

    no: int
    ad: str
    gorunen_ad: str
    dosya_id: int
    icerik: bytes


def kaynak_parcasi(kaynak: KaynakDosya, hane: int) -> str:
    """kaynak/<no>_<görünen ad>: numara `hane` haneye sıfırla doldurulur (02 → 01_, 02_ …; sıralı listede 10 2'den sonra gelsin)."""
    return f"kaynak/{kaynak.no:0{hane}d}_{_guvenli_ad(kaynak.gorunen_ad)}"


def okubeni(veri: RaporVerisi, talimat: bool = False) -> str:
    """Paketin anlatımı; rapordaki sayfaları olduğu gibi sayar. İşlem mutabakatı (T-42) açıkken raporda Investment / Loan / FX
    sayfaları da var; kapalıyken metin bugünküyle aynı (paket bayt bayt aynı kalsın). `talimat` (T-217): kaynak/'ta hazine talimatı var."""
    sayfalar = ", ".join((_SAYFALAR, *ISLEM_SAYFALARI)) if veri.islemler is not None else _SAYFALAR
    return OKUBENI.format(sayfalar=sayfalar, talimat=TALIMAT_SATIRI if talimat else "")


def _csv(satirlar: list[list[object]]) -> bytes:
    akis = io.StringIO()
    csv.writer(akis, delimiter=";", lineterminator="\r\n").writerows(satirlar)
    return akis.getvalue().encode("utf-8-sig")


def _sonuclar_csv(veri: RaporVerisi) -> bytes:
    baslik = ["hesap", "iban", "para_birimi", "sap", "tbase", "banka", "fark_banka_sap", "fark_banka_tbase", "fark_tbase_sap",
              "sonuc", "tutmayan", "neden", "rapor_satiri", "ekstre_dosyasi", "kapanis_hucresi"]
    govde = [[s["hesap"]["ad"], s["hesap"]["iban"], s["hesap"]["paraBirimi"], s["sap"] or "", s["tbase"] or "", s["banka"] or "",  # type: ignore[index]
              s["farklar"]["bankaSap"] or "", s["farklar"]["bankaTbase"] or "", s["farklar"]["tbaseSap"] or "", s["sonuc"],  # type: ignore[index]
              s["tutmayan"], s["sebep"], s["kaynak"]["raporSatiri"] or "", s["kaynak"]["ekstreDosyasi"] or "",  # type: ignore[index]
              s["kaynak"]["kapanisHucresi"] or ""] for s in veri.sonuclar]  # type: ignore[index]
    return _csv([baslik, *govde])


def _denetim_csv(satirlar: list[tuple[object, ...]]) -> bytes:
    govde = [[z.isoformat(), k, e, n, json.dumps(a, ensure_ascii=False, sort_keys=True), adres]  # type: ignore[union-attr]
             for z, k, e, n, a, adres in satirlar]
    return _csv([["zaman", "kullanici", "eylem", "nesne", "ayrinti", "adres"], *govde])


def _guvenli_ad(ad: str) -> str:
    return "".join("_" if ch in '\\/:*?"<>|' else ch for ch in ad)


def paket_olustur(veri: RaporVerisi, kaynaklar: list[KaynakDosya], denetim: list[tuple[object, ...]],
                  logo: bytes | None = None, marka: Marka | None = None) -> bytes:
    """Kanıt paketinin baytları. `kaynaklar` veri.kaynak_dosyalar'ın sırasıyla (T-189). `logo`: raporun kurum logosu (T-41); `marka`:
    raporun renkleri (T-57). İkisi de indirilen Türkçe raporla aynı verilir: paketteki rapor.xlsx indirilen raporla bayt bayt aynıdır."""
    hane = max(2, len(str(len(kaynaklar))))
    talimatlar = {int(d["id"]) for d in veri.dosyalar if d.get("tur") == "talimat"}  # type: ignore[call-overload]
    parcalar: dict[str, bytes] = {
        "OKUBENI.txt": okubeni(veri, any(k.dosya_id in talimatlar for k in kaynaklar)).encode("utf-8"),
        "rapor.xlsx": excel_olustur(veri, "tr", logo, marka),
        "sonuclar.csv": _sonuclar_csv(veri),
        "denetim_kaydi.csv": _denetim_csv(denetim),
        **{kaynak_parcasi(k, hane): k.icerik for k in kaynaklar},
    }
    icindekiler = {
        "urun": "Parity", "surum": __version__, "tarih": veri.tarih.isoformat(),
        "sirket": {"kod": veri.sirket_kodu, "ad": veri.sirket_adi},
        "calisma": {k: veri.calisma[k] for k in ("id", "baslatildi", "baslatan", "raporDosyasi", "ayarlar", "sayilar")},
        "durum": "kapandi" if veri.kapali else "onay_bekliyor", "teyit": teyit_ozeti(veri.oklar),
        "oklar": {ekip: {k: v for k, v in ok.items() if k not in _AD_ALANLARI} for ekip, ok in veri.oklar.items()},
        "onaylar": [{k: v for k, v in o.items() if k not in _AD_ALANLARI} for o in veri.onay["verilen"]],  # type: ignore[union-attr]
        "secimler": veri.secimler,
        "dosyalar": [{k: d[k] for k in ("id", "ad", "tur", "bicim", "boyut", "ozet")} for d in veri.dosyalar],
        "kaynaklar": [{"parca": kaynak_parcasi(k, hane), "dosyaId": k.dosya_id, "ad": k.ad} for k in kaynaklar],  # T-189/T-188: parça → yüklenen dosya
        "icerik": [{"ad": ad, "sha256": hashlib.sha256(icerik).hexdigest(), "boyut": len(icerik)} for ad, icerik in sorted(parcalar.items())],
    }
    parcalar["icindekiler.json"] = json.dumps(icindekiler, ensure_ascii=False, indent=2, sort_keys=True, default=str).encode("utf-8")
    cikti = io.BytesIO()
    with zipfile.ZipFile(cikti, "w", zipfile.ZIP_DEFLATED) as arsiv:
        for ad in sorted(parcalar):
            bilgi = zipfile.ZipInfo(ad, date_time=veri.zaman.timetuple()[:6])
            bilgi.compress_type, bilgi.create_system, bilgi.external_attr = zipfile.ZIP_DEFLATED, 3, 0o644 << 16
            arsiv.writestr(bilgi, parcalar[ad])
    return cikti.getvalue()
