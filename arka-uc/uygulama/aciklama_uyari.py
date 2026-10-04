"""
Uyarı ayrıntılarının cümleleri — iki dilde (tr / en) (T-96). Uyarılar: ekranda Sonuç → Uyarılar kutusu, raporda Özet → Uyarılar.

aciklama.py'nin deseni: motor (mutabakat/kapsam.py, calistirma.py) uyarının ayrıntısını cümle olarak değil KALIP + DEĞER olarak
kurar. Türkçe cümle buradan çıkar ve kayda (`ayrinti`) yazılır; kalıbın adı ve değerleri yanına (`kalip`, `degerler`). İngilizce
rapor (rapor/gun_ozet.py) aynı değerlerden kendi cümlesini burada kurar; ekran aynı kalıpları sözlükten alır
(arayuz/src/i18n/gun.tr.ts + gun.en.ts `gun.sonuc.uyariAyrinti`, arayuz/src/gun/uyariAyrintisi.ts). Kalıpların ve başlıkların iki
yerde aynı kaldığını testler/test_sozluk_esligi.py, ekranın bu dosyayla aynı cümleyi kurduğunu testler/test_uyari_ayrintisi.py ölçer.
🔴 T-96 denetimi (30.09): üç uyarı ("… şirketinin N satırı", "… listede yok / birden çok hesap", "… satır N: <okuyucunun nedeni>")
motorda Türkçe cümle olarak yazılıyordu; İngilizce ekranın Uyarılar kutusunda ve İngilizce raporun Summary → Warnings bölümünde
Türkçe parça kalıyordu. Okunamayan dosya da (aynı gün, ilk tur) bu kalıba geçti.

- Okuma uyarılarında (okunamayan dosya, raporun okunamayan satırı, belgede okunamayan hesap — T-122) `{neden}`: Türkçede okuyucunun kendi cümlesi (kaydedilirken
  verilir), başka dilde okuma hatası KODUNUN başlığı (OKUMA_HATASI; ekranın Oku adımındaki başlıklarla aynı) — okuyucunun cümlesi
  Türkçedir, çevrilmez. Bilinmeyen kod genel başlığa düşer (ham kod yazılmaz).
- Türkçede kayıttaki cümle olduğu gibi yazılır (kanıt: o gün kaydedilen cümle). Kalıbı olmayan kayıt — dilden bağımsız uyarılar (IBAN,
  dosya adı) — her dilde olduğu gibi. Kalıbı bilinmeyen ya da değeri eksik kayıt da olduğu gibi (rapor düşmez; günlüğe yazılır).
- T-96'dan önceki çalıştırmaların kalıpsız kayıtları (T-88, `eski_kaydi_coz`): Türkçe kalıplar o günkü cümlelerin birebir aynısı
  olduğundan kayıttaki cümle kalıbına geri çözülür; Türkçe dışındaki ekran (sorgular.calisma_ozeti çözülmüş kaydı gönderir) ve rapor
  eski günü de kendi dilinde yazar. Kayıt değişmez: Türkçe ekran, Türkçe rapor ve kanıt paketi bugünkü gibi kayıttaki cümleyi yazar.
  🔴 T-88 (T-57 denetimi): İngilizce raporda eski günlerin uyarıları Türkçe kalıyordu ("… şirketinin 4 satırı", "… listede yok",
  "… satır 58: tutar okunamadı").
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping

from .aciklama import dil_sec

_logger = logging.getLogger("parity.rapor")

# Okuma hatasının kodu → başlık. Kodlar okuyucudan (okuyucular/tablo.py OkumaHatasi.kod) ve mutabakat/hazirlik.py'den (tur_taninmadi,
# okuyucu_hatasi). 🔴 T-96 denetimi (30.09): İngilizcede dosyanın tek açıklaması başlık olunca kaba başlıklar yanlış söylüyordu —
# ekstrenin tablo başlığı yokken "rapor başlığı", dönemi birden çok günü kapsayan ekstrede "tarih okunamadı", görüntüden okuma aracı
# çalışmayınca "dosya açılamadı"; başlıklar her durumu doğru anlatacak kadar geniş yazıldı.
# T-42a (30.09): T-Base vadeli listesinde başka güne ait satırın kodu `vade_gunu` (okuyucular/tbase_yatirim.py); başlığı olmasa İngilizce
# ekranda ve raporda genel "Dosya okunamadı" yazılırdı.
# 🔴 T-96 kalanı (30.09): Garanti döviz ekstresi dönemde hareketsizken bakiye yazmıyor; kodu genel "deger"di, İngilizce ekranda en sık
# görülen uyarı "A required value could not be read" oldu (gerçek neden kayboluyordu) → kendi kodu `bakiye_yok`.
OKUMA_HATASI = {
    "tr": {"dosya": "Dosya açılamadı ya da okunamadı", "baslik": "Tablo başlığı bulunamadı", "tutar": "Bir tutar okunamadı",
           "tarih": "Tarih okunamadı ya da belirsiz", "formul": "Formülün değeri dosyada kayıtlı değil",
           "deger": "Gerekli bir değer okunamadı", "bakiye_yok": "Ekstrede kapanış bakiyesi yok (dönemde hareket yok)",
           "vade_gunu": "Vade günü listenin günü değil (başka güne ait satır)",
           "okuyucu_yok": "Belge düzeni tanınmadı", "tur_taninmadi": "Belge türü tanınmadı",
           "okuyucu_hatasi": "Okuyucu beklenmedik bir hata verdi", "bilinmeyen": "Dosya okunamadı"},
    "en": {"dosya": "The file could not be opened or read", "baslik": "Table header not found", "tutar": "An amount could not be read",
           "tarih": "The date could not be read or is ambiguous", "formul": "A formula's value is not saved in the file",
           "deger": "A required value could not be read",
           "bakiye_yok": "No closing balance on the statement (no transactions in the period)",
           "vade_gunu": "The maturity date is not the list's day (row for another day)", "okuyucu_yok": "Document layout not recognised",
           "tur_taninmadi": "Document type not recognised", "okuyucu_hatasi": "The reader failed unexpectedly",
           "bilinmeyen": "The file could not be read"},
}

# Kalıp → cümle. Türkçe kalıplar T-96'dan önceki cümlelerin birebir aynısı (kayıt, kabul beklentileri ve eski günler aynı kalsın).
# Değer adları ekrana giden kayıttaki adlarla aynı (camelCase: arayüz doğrudan okur); iki dilde aynı yer tutucular.
KALIP = {
    "tr": {
        "okunamayan_dosya": "{dosya} — {neden}",
        "rapor_satiri_okunamadi": "{dosya} satır {satir}: {neden}",
        "baska_sirketin_satirlari": "{dosya}: {sirket} şirketinin {sayi} satırı",
        "hesap_listede_yok": "{dosya}: {hesapNo} ({banka}, {paraBirimi}) listede yok",
        "hesap_birden_cok": "{dosya}: {hesapNo} ({banka}, {paraBirimi}) birden çok hesap: {adaylar}",
        # T-122: çok hesaplı belgede okunamayan hesap (öteki hesaplar okundu); satırı bilinmiyorsa satırsız kalıp
        "hesap_okunamadi": "{dosya}: {hesap} okunamadı (satır {satir}) — {neden}",
        "hesap_okunamadi_satirsiz": "{dosya}: {hesap} okunamadı — {neden}",
    },
    "en": {
        "okunamayan_dosya": "{dosya} — {neden}",
        "rapor_satiri_okunamadi": "{dosya} row {satir}: {neden}",
        "baska_sirketin_satirlari": "{dosya}: {sayi} row(s) of company {sirket}",
        "hesap_listede_yok": "{dosya}: {hesapNo} ({banka}, {paraBirimi}) is not in the account list",
        "hesap_birden_cok": "{dosya}: {hesapNo} ({banka}, {paraBirimi}) matches more than one account: {adaylar}",
        "hesap_okunamadi": "{dosya}: {hesap} could not be read (row {satir}) — {neden}",
        "hesap_okunamadi_satirsiz": "{dosya}: {hesap} could not be read — {neden}",
    },
}


# T-88: eski (kalıpsız) kaydın türü → denenecek kalıplar ve cümlede olmayan değerler. Okuma uyarısının eski kaydı okuma hatasının kodunu
# taşımaz: öteki dil genel başlığı yazar (satır: "deger" — gerekli bir değer okunamadı; dosya: "bilinmeyen" — dosya okunamadı). Okuyucunun
# Türkçe cümlesi çevrilmez, kod da uydurulmaz. Listede olmayan tür (IBAN, dosya adı taşıyan) dilden bağımsızdır, çözülmez.
_ESKI_KAYIT: dict[str, tuple[tuple[str, dict[str, str]], ...]] = {
    "okunamayan_dosya": (("okunamayan_dosya", {"kod": "bilinmeyen"}),),
    "rapor_satiri_okunamadi": (("rapor_satiri_okunamadi", {"kod": "deger"}),),
    "baska_sirketin_hesabi": (("baska_sirketin_satirlari", {}),),  # "dosya (IBAN → KOD)" biçimi dilden bağımsız: eşleşmez, olduğu gibi kalır
    "hesap_eslesmedi": (("hesap_listede_yok", {}), ("hesap_birden_cok", {})),
}


def _cozucu(kalip: str) -> re.Pattern[str]:
    """Türkçe kalıbın tersi: sabit parçalar olduğu gibi, her {ad} bir değer — boş olabilir (T-96'dan önce IBAN'lı belgede hesap no ve para
    birimi boş yazılıyordu: "…:  (Türkiye İş Bankası, ) listede yok")."""
    parcalar = re.split(r"\{(\w+)\}", KALIP["tr"][kalip])
    return re.compile("".join(re.escape(p) if i % 2 == 0 else f"(?P<{p}>.*?)" for i, p in enumerate(parcalar)), re.DOTALL)


_COZUCU = {kalip: _cozucu(kalip) for kaliplar in _ESKI_KAYIT.values() for kalip, _ in kaliplar}


def eski_kaydi_coz(uyari: Mapping[str, object]) -> Mapping[str, object]:
    """T-96'dan önceki kalıpsız kaydı kalıbı ve değerleriyle tamamlar (T-88): kayıttaki Türkçe cümle kalıbın Türkçesine birebir uyuyorsa
    değerler cümleden alınır (okuyucunun nedeni değer olmaz; öteki dil kodun başlığını yazar). Kalıplı, dilden bağımsız ya da uymayan
    kayıt olduğu gibi döner. `ayrinti` değişmez — kanıt odur."""
    ayrinti = uyari.get("ayrinti")
    if "kalip" in uyari or not isinstance(ayrinti, str):
        return uyari
    for kalip, ek in _ESKI_KAYIT.get(str(uyari.get("tur")), ()):
        eslesme = _COZUCU[kalip].fullmatch(ayrinti)
        if eslesme:
            return {**uyari, "kalip": kalip, "degerler": {ad: d for ad, d in eslesme.groupdict().items() if ad != "neden"} | ek}
    return uyari


def okuma_hatasi_basligi(kod: object, dil: str) -> str:
    """Okuma hatası kodunun başlığı `dil`de; bilinmeyen kod genel başlık."""
    basliklar = OKUMA_HATASI[dil_sec(dil)]
    return basliklar.get(str(kod), basliklar["bilinmeyen"])


def _yer_tutucular(degerler: Mapping[str, object], dil: str, neden: str | None = None) -> dict[str, str]:
    """Kalıba giden değerler: liste (aday IBAN'lar) ", " ile; okuma hatasının kodu varsa `neden` (verilmediyse kodun başlığı)."""
    yer = {ad: ", ".join(map(str, deger)) if isinstance(deger, list | tuple) else str(deger) for ad, deger in degerler.items()}
    if neden is not None:
        yer["neden"] = neden
    elif "kod" in degerler:
        yer["neden"] = okuma_hatasi_basligi(degerler["kod"], dil)
    return yer


def turkce_ayrinti(kalip: str, degerler: Mapping[str, object], neden: str | None = None) -> str:
    """Kayda giden Türkçe cümle. Okuma uyarısında `neden` okuyucunun cümlesi; okunamayan dosyada boşsa yalnız dosyanın adı (sonda boş
    ayraç kalmaz). Bilinmeyen kalıp ya da eksik değer açık hatadır (KeyError): kayda yarım cümle yazılmaz."""
    if kalip == "okunamayan_dosya" and neden is not None and not neden:
        return str(degerler["dosya"])
    return KALIP["tr"][kalip].format(**_yer_tutucular(degerler, "tr", neden))


def uyari_ayrintisi(uyari: Mapping[str, object], dil: str) -> str:
    """Kayıttaki uyarının (mutabakat_calismasi.uyarilar) ayrıntısı `dil`de. Türkçede kayıttaki cümle; başka dilde kalıbından ve
    değerlerinden kurulan cümle (T-96'dan önceki kalıpsız kayıt önce kalıbına çözülür — T-88); kalıbı olmayan, kalıbı bilinmeyen ya da
    değeri eksik kayıtta kayıttaki cümle (eksik değer günlüğe)."""
    uyari = eski_kaydi_coz(uyari)
    ayrinti, dil = str(uyari.get("ayrinti", "")), dil_sec(dil)
    kalip, degerler = uyari.get("kalip"), uyari.get("degerler")
    if dil == "tr" or not isinstance(kalip, str) or kalip not in KALIP[dil] or not isinstance(degerler, Mapping):
        return ayrinti
    try:
        return KALIP[dil][kalip].format(**_yer_tutucular(degerler, dil))
    except KeyError as eksik:
        _logger.warning("uyarı ayrıntısı %s dilinde kurulamadı (%s kalıbında %s değeri yok); kayıttaki cümle yazıldı", dil, kalip, eksik)
        return ayrinti
