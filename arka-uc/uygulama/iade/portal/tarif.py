"""
Portal formunun tarifi (T-220) — hazırlanan iade faturası değerlerinden (form.py) "hangi alana ne yazılacak, alan nasıl bulunacak,
yazılan nasıl doğrulanacak" adım listesi. Saf: tarayıcı, veritabanı, saat yok (bugünün tarihi dışarıdan verilir).

Kaynak: Tuğçe'nin iş aktarım belgesindeki sıra ve kendi aracının kaydı (01.12.2026; kod okunarak, çalıştırılmadan). Sıra onunkiyle
aynıdır: tasarım kodu → VKN (portal firma bilgisini getirir; beklenir) → adres → şehir → fatura tipi → fatura tarihi → senaryo → seri
→ döviz → iade edilen fatura (bölüm açılır, tarih ve no yazılır, "Ekle") → her kalem için satır.

Alanı bulma kuralı (yardimci.js `coz`): seçenekler sırayla denenir, TAM BİR alan veren ilk seçenek kazanır.
- Kalıcı kimliği bilinen alan kimliğiyle bulunur (txtVKN, nmbDOVIZKURU … — Tuğçe'nin kaydından; portalın kendi verdiği adlar).
- Kimliği bilinmeyen liste alanı önce etiketiyle, sonra listesinin İÇERİĞİYLE bulunur ("İade" ve "Satış" seçeneklerini sunan liste
  fatura tipidir). Sayfanın o an ürettiği numaralar (ext-gen591 …) KULLANILMAZ: her açılışta kayabilir.
- `zayif` / `kacinci` ile bulunan alan zayıf kanıttır: yazılır ama "kontrol edin" diye işaretlenir (doldurucu.py).
Desenler küçük harf ve aksansızdır (yardimci.js `kat` ile aynı katlama — aşağıdaki `kat`).

Kuruma özel değer burada YOK: tasarım kodu ve seri hazırlanan formdan (ayardan) gelir; boşsa o adım "ayarlı değil" diye atlanır.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

FORM_KIMLIGI = "txtVKN"  # fatura formunun çerçevesi bu alanla tanınır
ANA_DUGME = r"^fatura olustur$"  # ana sayfada yeni formu açan düğmenin yazısı (katlanmış)
BOS_OLMALI = ("txtVKN", "txtiadeFaturaid")  # doldurmaya başlarken dolu olmamalı: dolu form ikinci kez doldurulmaz
IZGARA = [{"basliklar": ["miktar", "birim fiyat"]}, {"basliklar": ["miktar"]}, {"enAz": 25}]
SATIR_DUGMESI = [{"tur": "dugme", "etiket": "^(satir ekle|yeni satir)$", "icinde": True}, {"tur": "dugme", "etiket": "satir ekle"},
                 {"tur": "dugme", "etiket": "^(ekle|yeni)$", "icinde": True},
                 {"tur": "dugme", "simge": "add|ekle|plus|new", "icinde": True, "zayif": True}]
_PARA_ADLARI = {"USD": "abd dolari|amerikan dolari|dolar", "EUR": "euro|avro", "GBP": "ingiliz sterlini|sterlin", "CHF": "isvicre frangi",
                "TRY": "turk lirasi.*"}
_HARF = str.maketrans({"İ": "i", "I": "i", "ı": "i", "Ş": "s", "ş": "s", "Ğ": "g", "ğ": "g", "Ü": "u", "ü": "u", "Ö": "o", "ö": "o",
                       "Ç": "c", "ç": "c"})


def kat(metin: object) -> str:
    """Türkçe harf ve büyük-küçük ayrımı gözetmeyen karşılaştırma biçimi (yardimci.js `kat` ile aynı sonuç)."""
    return re.sub(r"\s+", " ", str(metin if metin is not None else "").translate(_HARF).lower()).strip(" *:")


def _kacis(metin: str) -> str:
    return re.sub(r"([.^$*+?()\[\]{}|\\/])", r"\\\1", metin)


def tam(metin: str) -> str:
    """Katlanmış metnin tam eşleşme deseni."""
    return "^" + _kacis(kat(metin)) + "$"


@dataclass(frozen=True)
class Adim:
    """Bir adım. `kod` ekrandaki adıdır (sözlük anahtarı); `olcut` geri okunan değerin nasıl karşılaştırılacağını söyler:
    metin · sayi · tarih · gorunen (seçilen seçeneğin yazısı) · onek · kod (kodla seçildi mi) · bos · bir (listede tam bir kez) · try · yok."""

    kod: str
    komut: str
    arg: dict[str, Any] = field(default_factory=dict)
    beklenen: str = ""
    olcut: str = "yok"
    grup: str = "fatura"
    satir: int = 0  # 0: başlık; n: n'inci mal / hizmet satırı
    sakin: bool = False  # adımdan sonra portalın işi (sunucuya sorması) bitene kadar beklenir
    atla: str = ""  # doluysa adım çalıştırılmaz; neden kodu: ayar_yok · asilda_yok


def _yaz(kod: str, kimlikler: tuple[str, ...], deger: str, grup: str, tur: str = "metin", **ek: Any) -> Adim:
    return Adim(kod, "yaz", {"bul": [{"id": k} for k in kimlikler], "tur": tur, "deger": deger}, beklenen=deger,
                olcut="metin" if tur == "metin" else tur, grup=grup, atla="" if deger else "asilda_yok", **ek)


def _sec(kod: str, bul: list[dict[str, Any]], ara: list[dict[str, Any]], beklenen: str, grup: str, olcut: str = "gorunen",
         sorgular: tuple[str, ...] = (), **ek: Any) -> Adim:
    return Adim(kod, "sec", {"bul": bul, "ara": ara, "sorgular": list(sorgular)}, beklenen=beklenen, olcut=olcut, grup=grup, **ek)


def _para_birimi(kod: str) -> list[dict[str, Any]]:
    """Para birimi listede KODLA aranır (USD); kod hiçbir alanda yoksa adıyla — ad eşleşmesi zayıf kanıttır."""
    k = _kacis(kod.lower())
    ara: list[dict[str, Any]] = [{"nerede": "deger", "duzen": f"^{k}$"}, {"nerede": "herhangi", "duzen": f"^{k}$"},
                                 {"nerede": "gorunen", "duzen": f"(^|[^a-z]){k}([^a-z]|$)"}]
    if kod in _PARA_ADLARI:
        ara.append({"nerede": "gorunen", "duzen": f"^({_PARA_ADLARI[kod]})$", "zayif": True})
    return ara


def _baslik(form: dict[str, Any], bugun: date) -> list[Adim]:
    alici = form["alici"]
    adimlar = [
        _sec("tasarimKodu", [{"tur": "combo", "etiket": "^tasarim kodu"}, {"tur": "combo", "icerik": [tam(form["tasarimKodu"])]}],
             [{"nerede": "gorunen", "duzen": tam(form["tasarimKodu"])}, {"nerede": "deger", "duzen": tam(form["tasarimKodu"])}],
             form["tasarimKodu"], "alici", sakin=True, atla="" if form["tasarimKodu"] else "ayar_yok"),
        _yaz("vkn", ("txtVKN",), alici["kimlik"], "alici", sakin=True),
        _yaz("sokak", ("txtStreet",), alici["sokak"], "alici"),
        _yaz("binaNo", ("txtBuildingNo", "txtBuilding"), alici["binaNo"], "alici"),
        _yaz("postaKodu", ("txtPostalCode",), alici["postaKodu"], "alici"),
        _yaz("ilce", ("txtDistinct",), alici["ilce"], "alici"),
        _yaz("vergiDairesi", ("txtTaxOffice",), alici["vergiDairesi"], "alici"),
        _sec("sehir", [{"tur": "combo", "etiket": "^(sehir|il)$"}, {"tur": "combo", "icerik": ["^adana$", "^ankara$", "^izmir$"]}],
             [{"nerede": "gorunen", "duzen": tam(alici["sehir"])}, {"nerede": "deger", "duzen": tam(alici["sehir"])}],
             alici["sehir"], "alici", atla="" if alici["sehir"] else "asilda_yok"),
        _sec("faturaTipi", [{"tur": "combo", "etiket": "^fatura tip"}, {"tur": "combo", "icerik": ["^iade$", "^satis$"]}],
             [{"nerede": "gorunen", "duzen": "^iade$"}, {"nerede": "deger", "duzen": "^iade$"}], "İade", "fatura", sakin=True),
        Adim("faturaTarihi", "yaz", {"bul": [{"id": "dfIssueDate"}, {"id": "dfFaturaTarihi"}, {"tur": "tarih", "etiket": "^fatura tarihi$"},
                                            {"tur": "tarih", "etiket": "^(duzenleme tarihi|tarih)$"}],
                                    "tur": "tarih", "deger": bugun.isoformat()}, beklenen=bugun.isoformat(), olcut="tarih"),
        _sec("senaryo", [{"tur": "combo", "etiket": "^senaryo"}, {"tur": "combo", "icerik": ["temel ?fatura", "ticari ?fatura"]}],
             [{"nerede": "gorunen", "duzen": "^temel ?fatura$"}, {"nerede": "deger", "duzen": "^temel ?fatura$"}], "Temel Fatura", "fatura",
             sakin=True),
    ]
    seri = _kacis(kat(form["seri"]))
    adimlar.append(_sec(
        "seri", [{"tur": "combo", "etiket": "^(seri|fatura seri|seri no|on ek)"}, {"tur": "combo", "icerik": [f"^{seri} ?-"]}],
        [{"nerede": "gorunen", "duzen": f"^{seri} ?- ?{bugun.year}( |-|$)"}, {"nerede": "gorunen", "duzen": f"^{seri} ?-"},
         {"nerede": "gorunen", "duzen": f"^{seri}$"}, {"nerede": "deger", "duzen": f"^{seri}$"}],
        form["seri"], "fatura", olcut="onek", sorgular=(form["seri"],), atla="" if form["seri"] else "ayar_yok"))
    return adimlar + _doviz(form) + _iade(form)


def _doviz(form: dict[str, Any]) -> list[Adim]:
    belge = [{"tur": "combo", "etiket": "^doviz$"},
             {"tur": "combo", "etiket": "^(doviz cinsi|doviz turu|doviz tipi|para birimi|belge para birimi)$"},
             {"tur": "combo", "icerik": ["dolar", "euro"], "kacinci": 0}]
    if form["paraBirimi"] == form["ulusalParaBirimi"]:  # TL fatura: döviz alanlarına yazılmaz; belge para birimi TL mi diye yalnız bakılır
        return [Adim("paraBirimiUlusal", "oku", {"bul": belge}, beklenen=form["ulusalParaBirimi"], olcut="try", grup="doviz")]
    karsilik = [{"tur": "combo", "etiket": "^(doviz karsiligi|karsilik)"}, {"tur": "combo", "etiket": "ulusal"},
                {"tur": "combo", "icerik": ["dolar", "euro"], "kacinci": 1}]
    return [
        _sec("paraBirimi", belge, _para_birimi(form["paraBirimi"]), form["paraBirimi"], "doviz", olcut="kod", sakin=True),
        _sec("ulusalParaBirimi", karsilik, _para_birimi(form["ulusalParaBirimi"]), form["ulusalParaBirimi"], "doviz", olcut="kod"),
        _yaz("kur", ("nmbDOVIZKURU",), sayi_yaz(form["kur"]), "doviz", tur="sayi"),
        _yaz("dovizTarihi", ("dfDovizTarihi",), form["dovizTarihi"], "doviz", tur="tarih"),
    ]


def _iade(form: dict[str, Any]) -> list[Adim]:
    return [
        Adim("iadeBolumu", "ac", {"bul": [{"id": "dfIadeFaturaIssueDate"}]}, grup="iade"),
        _yaz("asilFaturaTarihi", ("dfIadeFaturaIssueDate",), form["asilFaturaTarihi"], "iade", tur="tarih"),
        _yaz("asilFaturaNo", ("txtiadeFaturaid",), form["asilFaturaNo"], "iade"),
        Adim("iadeEkle", "tikla", {"bul": [{"tur": "dugme", "etiket": "^ekle$", "yakin": "txtiadeFaturaid"}]}, grup="iade", sakin=True),
        Adim("iadeListesi", "depoda_ara", {"deger": form["asilFaturaNo"]}, beklenen=form["asilFaturaNo"], olcut="bir", grup="iade"),
    ]


def _hucre(kod: str, satir: int, kolon: list[dict[str, Any]], tur: str, deger: str, olcut: str, **ek: Any) -> Adim:
    return Adim(kod, "hucre", {"izgara": IZGARA, "kolon": kolon, "tur": tur, "deger": deger, **ek}, beklenen=deger, olcut=olcut,
                grup="satir", satir=satir)


def _kolon(baslik: str, kesin: str, **yer: int) -> list[dict[str, Any]]:
    """Sütun önce başlığı VE kayıttaki yeriyle, sonra yalnız (daha kesin) başlığıyla, en son yalnız yeriyle (zayıf) aranır."""
    return [{"baslik": baslik, **yer}, {"baslik": kesin}, {**yer, "zayif": True}]


def _satir(no: int, satir: dict[str, Any]) -> list[Adim]:
    oran = sayi_yaz(satir["kdvOrani"])
    oran_deseni = _kacis(oran) + r"([.,]0+)?"
    adimlar = [
        Adim("satirEkle", "satir_ekle", {"izgara": IZGARA, "dugme": SATIR_DUGMESI}, grup="satir", satir=no),
        _hucre("kod", no, _kolon("kod", "^(mal.?hizmet )?kod", duzenlenebilir=0), "metin", satir["kod"], "metin"),
        _hucre("aciklama", no, _kolon("aciklama|adi|mal.?hizmet", "aciklama", duzenlenebilir=1), "metin", satir["aciklama"], "metin"),
        _hucre("miktar", no, _kolon("miktar", "^miktar", duzenlenebilir=2), "sayi", satir["miktar"], "sayi"),
        _hucre("birim", no, _kolon("birim", "^(birim|olcu birimi)$", sira=5), "secim", satir["birim"], "gorunen",
               ara=[{"nerede": "gorunen", "duzen": tam(satir["birim"])}, {"nerede": "deger", "duzen": tam(satir["birim"])}],
               sorgular=[satir["birim"][:3], ""]),
        _hucre("birimFiyat", no, _kolon("birim fiyat", "^birim fiyat", sira=6), "sayi", satir["birimFiyat"], "sayi"),
        _hucre("kdvOrani", no, _kolon("kdv", "kdv.*oran|kdv ?%|^kdv$", sira=21), "oran", oran, "sayi",
               ara=[{"nerede": "deger", "duzen": f"^{oran_deseni}$"}, {"nerede": "gorunen", "duzen": f"^%? ?{oran_deseni} ?%?$"}]),
    ]
    muafiyet = _kolon("muaf|istisna", "muafiyet|istisna", sira=24)
    if satir["muafiyetKodu"]:
        k = _kacis(str(satir["muafiyetKodu"]))
        adimlar.append(_hucre("muafiyet", no, muafiyet, "secim", str(satir["muafiyetKodu"]), "kod", sorgular=[str(satir["muafiyetKodu"]), ""],
                              ara=[{"nerede": "deger", "duzen": f"^{k}$"}, {"nerede": "herhangi", "duzen": f"^{k}$"},
                                   {"nerede": "gorunen", "duzen": f"(^|[^0-9]){k}([^0-9]|$)"},
                                   {"nerede": "gorunen", "duzen": "istisna olmayan diger", "zayif": True}]))
    else:
        adimlar.append(Adim("muafiyetBos", "hucre", {"izgara": IZGARA, "kolon": muafiyet, "yalnizOku": True}, olcut="bos", grup="satir",
                            satir=no))
    return adimlar


def sayi_yaz(metin: object) -> str:
    """Sayının yalın, noktalı yazımı ("40.2500" → "40.25", "1" → "1"); sayı değilse olduğu gibi (karşılaştırma bunu yakalar)."""
    try:
        sayi = Decimal(str(metin).replace(",", "."))
    except InvalidOperation:
        return str(metin)
    return format(sayi.normalize(), "f") if sayi == sayi.to_integral() else format(sayi, "f").rstrip("0")


def adimlar(form: dict[str, Any], bugun: date) -> list[Adim]:
    """Formun bütün adımları, sırasıyla: başlık, döviz, iade edilen fatura, sonra her kalem için satır."""
    liste = _baslik(form, bugun)
    for no, satir in enumerate(form["satirlar"], start=1):
        liste += _satir(no, satir)
    return liste
