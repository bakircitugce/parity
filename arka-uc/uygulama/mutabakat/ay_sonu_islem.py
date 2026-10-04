"""
Ay sonunda işlem mutabakatı denkliği (T-107) — Tuğçe (30.09): ay sonunda yatırım / kredi / döviz de denk olmalı: "her zaman, talimat
ve T-Base tutmalı". Ay sonu gününde yalnız günlük bakiyeler değil, işlem mutabakatı da denk olmadan son onay verilmez.

Kural (zincirin SON onayından önce, onaylar.onayla; bakiye kuralından — ay_sonu.ay_sonu_kapanisini_denetle — SONRA, tek 409 döner):
  (a) vadeli listesinde sonucu 'ok' olmayan satır var (fark, tbase_tutmuyor, hareket_yok, birden_cok_hareket, ekstre_yok,
      ekstre_guvenilmez, listede_olmayan_hesap, incelenmeli) → 409 ay_sonu_acik_islem {acikIslem, kalemler, aySonuGunu}
  (b) vadeli, kredi ya da döviz kontrol edilmedi → 409 ay_sonu_islem_kontrol_edilmedi {liste, aySonuGunu} (ilk kontrol edilmemiş liste).
İşlem mutabakatı (ayar ISLEM_MUTABAKATI, islem_ayari.py) kapalıyken kural devre dışı: bugünkü davranış aynen; gün gövdesi ve kart da
yeni alan taşımaz (bayrak kapalıyken gövdeler birebir aynı — islem_api.py'nin kuralı).

"Kontrol edilmedi" fail-closed okunur (AGENTS kural 9: belirsiz durum insana düşer, "yaklaşık" OK yok; ekranın islemOzeti.ts kuralıyla aynı):
- vadeli: liste yüklenmedi · birden çok liste · okunamadı · okunan satırların hepsi başka şirketin (durum 'satirlar', satır yok) ·
  okunamayan satır var (hatalar: o satırlarda vade dolan mevduat saklı olabilir) · çalıştırma işlem mutabakatı kapalıyken yapılmış
  (vadeli None: listeye hiç bakılmadı; yeniden çalıştırılınca gelir). "bos" (liste okundu, satır yok) ve satır hatasız "satirlar" kontrol
  edilmiştir.
- kredi / döviz: bu sürümde liste okunmaz; kontrol = günün geçerli "bu gün işlem yok" beyanı (durum islem_yok_beyani VE beyan dolu).
  Kredi / döviz listesi okunmaya başlayınca (T-42b/c) "liste" durumu buraya vadelideki kurallarla girer.
Talimat mektubu (e-imzalı PDF) okuyucusu bu pakette YOK (Tuğçe'nin cevapları bekleniyor); yalnız kural.

Aynı sayım üç yerde kullanılır, ekran saymaz: 409 gövdesi · gün gövdesinin aySonuAcikIslem / aySonuIslemKontrol alanları (GET
/api/gunler/{tarih}, api.py) · ay sonu kartının "islem" bölümü (ay_karti.py). Kapanışta bakılan günler ay_sonu.kapanista_bakilan_gunler'den
gelir (T-106 ile değişirse kural onu izler); kart ise bakiye kuralındaki gibi yalnız ay sonu gününün çalıştırmasına bakar — ikisi bugün
aynı günü sayar (test_ay_sonu_islem_kurali: tuzak iddiası).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date

import psycopg

from .. import islem_ayari, takvim
from ..hatalar import UygulamaHatasi
from .ay_sonu import kapanista_bakilan_gunler
from .gun import Gun
from .gun_durumu import gecerli_calisma
from .islem_saklama import BEYAN_LISTELERI
from .islem_sorgular import beyan_bolumu, gun_islemleri

LISTELER = ("vadeli", *BEYAN_LISTELERI)  # kontrol sırası: vadeli, kredi, döviz
KONTROL_EDILMIS_VADELI_DURUMLARI = ("bos", "satirlar")  # islem_adimi.DURUMLAR'dan listeye gerçekten bakılmış olanlar
_LISTE_NEDENI = {  # 409 mesajı (TR): hangi liste, neden kontrol edilmiş sayılmıyor
    "vadeli": "vadeli mevduat kontrol edilmedi (liste yüklenmedi, okunamadı ya da bu karşılaştırmada bakılmadı)",
    "kredi": "kredi kontrol edilmedi (liste ya da 'bu gün işlem yok' beyanı yok)",
    "doviz": "döviz kontrol edilmedi (liste ya da 'bu gün işlem yok' beyanı yok)",
}


def _vadeli_kontrol_edildi_mi(vadeli: Mapping[str, object] | None) -> bool:
    """Vadeli bölümü gerçekten kontrol edilmiş mi (dosya başı): liste okunmuş, satırları bu şirketin, okunamayan satır yok."""
    if vadeli is None or vadeli.get("durum") not in KONTROL_EDILMIS_VADELI_DURUMLARI:
        return False
    satirlar, hatalar = vadeli.get("satirlar") or [], vadeli.get("hatalar") or []
    if vadeli.get("durum") == "satirlar" and not satirlar:
        return False  # okunan mevduatların hepsi başka şirketin: bu şirketin kontrolü yapılmadı (islem_adimi.py)
    return not hatalar


def _beyan_var_mi(bolum: Mapping[str, object] | None) -> bool:
    return bolum is not None and bolum.get("durum") == "islem_yok_beyani" and bolum.get("beyan") is not None


def islem_denkligi(tarih: date, islemler: Mapping[str, object] | None) -> dict[str, object]:
    """Saf: günün işlem mutabakatından (islem_sorgular.gun_islemleri sözlüğü; `vadeli` None = bu çalıştırma listeye bakmadı;
    sözlüğün kendisi None = hiçbir şey bilinmiyor) ay sonu denkliği: {acik: OK olmayan vadeli satır sayısı, kalemler: [{tarih, satirNo,
    hesap, iban, sonuc}], kontrolEdilmedi: ['vadeli' | 'kredi' | 'doviz', ...] (LISTELER sırasıyla; boş = hepsi kontrol edildi)}.
    Denk = kalem yok VE kontrol edilmemiş liste yok. Bilinmeyen sonuç kodu da OK sayılmaz (sessizce denk olmaz)."""
    vadeli = islemler.get("vadeli") if islemler else None  # type: ignore[union-attr]
    kalemler: list[dict[str, object]] = []
    kontrol_edilmedi: list[str] = []
    if vadeli is not None and vadeli.get("durum") in KONTROL_EDILMIS_VADELI_DURUMLARI:  # type: ignore[union-attr]
        for s in vadeli.get("satirlar") or []:  # type: ignore[union-attr]
            if s["sonuc"] != "ok":
                hesap = s.get("hesap")
                kalemler.append({"tarih": tarih.isoformat(), "satirNo": s["satirNo"], "hesap": hesap["ad"] if hesap else None,
                                 "iban": s.get("iban"), "sonuc": s["sonuc"]})
    if not _vadeli_kontrol_edildi_mi(vadeli):  # type: ignore[arg-type]
        kontrol_edilmedi.append("vadeli")
    for liste in BEYAN_LISTELERI:
        if not _beyan_var_mi(islemler.get(liste) if islemler else None):  # type: ignore[union-attr, arg-type]
            kontrol_edilmedi.append(liste)
    return {"acik": len(kalemler), "kalemler": kalemler, "kontrolEdilmedi": kontrol_edilmedi}


def islem_engeli(tarih: date, denklik: Mapping[str, object]) -> UygulamaHatasi | None:
    """Saf: denkliğin kapanışa engeli — önce açık kalem (a), sonra kontrol edilmemiş liste (b); denkse None. Mesajlar Türkçe
    (bakiye kuralının 409'u gibi); ekran kodu kendi sözlüğüyle karşılar (hata.ay_sonu_acik_islem, hata.ay_sonu_islem_kontrol_edilmedi)."""
    acik, kontrol_edilmedi = int(denklik["acik"]), list(denklik["kontrolEdilmedi"])  # type: ignore[call-overload]
    if acik > 0:
        return UygulamaHatasi(409, "ay_sonu_acik_islem",
                              f"{tarih:%d.%m.%Y} ay sonu günü: işlem mutabakatında {acik} açık kalem (vadeli); "
                              "ay sonu günü işlem mutabakatı denk olmadan kapanamaz",
                              acikIslem=acik, kalemler=denklik["kalemler"], aySonuGunu=tarih.isoformat())
    if kontrol_edilmedi:
        liste = kontrol_edilmedi[0]
        return UygulamaHatasi(409, "ay_sonu_islem_kontrol_edilmedi",
                              f"{tarih:%d.%m.%Y} ay sonu günü: {_LISTE_NEDENI[liste]}; ay sonu günü işlem mutabakatı kontrol edilmeden kapanamaz",
                              liste=liste, aySonuGunu=tarih.isoformat())
    return None


def gunun_islem_denkligi(bag: psycopg.Connection, gun: Gun, calisma: int) -> dict[str, object]:
    """Bir günün geçerli çalıştırmasının işlem denkliği. Çalıştırma işlem mutabakatı kapalıyken yapıldıysa (gun_islemleri None) vadeli
    bilinmez (None → kontrol edilmedi), kredi / döviz beyanı günündür ve yine okunur."""
    islemler = gun_islemleri(bag, gun, calisma, "tr")
    if islemler is None:
        islemler = {"vadeli": None, **{liste: beyan_bolumu(bag, gun, liste) for liste in BEYAN_LISTELERI}}
    return islem_denkligi(gun.tarih, islemler)


def ay_sonu_islem_denkligi(bag: psycopg.Connection, gun: Gun, tatiller: Iterable[date]) -> dict[str, object] | None:
    """Kapanışta bakılan günlerin (ay_sonu.kapanista_bakilan_gunler) toplam işlem denkliği; bir günün geçerli çalıştırması yoksa None
    (bilinmiyor; çağıran fail-closed davranır). Kalemler gün gün art arda; kontrol edilmemiş listeler birleşir (LISTELER sırasıyla)."""
    kalemler: list[dict[str, object]] = []
    kontrol_edilmedi: set[str] = set()
    for bakilan in kapanista_bakilan_gunler(gun, tatiller):
        calisma = gecerli_calisma(bag, bakilan)
        if calisma is None:
            return None
        denklik = gunun_islem_denkligi(bag, bakilan, calisma)
        kalemler.extend(denklik["kalemler"])  # type: ignore[arg-type]
        kontrol_edilmedi |= set(denklik["kontrolEdilmedi"])  # type: ignore[arg-type]
    return {"acik": len(kalemler), "kalemler": kalemler, "kontrolEdilmedi": [l for l in LISTELER if l in kontrol_edilmedi]}


def ay_sonu_islem_alanlari(bag: psycopg.Connection, gun: Gun) -> dict[str, object]:
    """Gün gövdesinin iki alanı (GET /api/gunler/{tarih}; api.py): aySonuAcikIslem (ay sonu gününde OK olmayan vadeli satır sayısı) ve
    aySonuIslemKontrol (kontrol edilmemiş listeler; boş liste = hepsi kontrol edildi). Gün ay sonu değilse ya da geçerli çalıştırma yoksa
    ikisi de None. İşlem mutabakatı kapalıyken alanlar HİÇ yok. Ekran onay adımında bunlarla uyarır; karar sunucuda."""
    if not islem_ayari.acik_mi():
        return {}
    tatiller = takvim.tatiller(bag)
    denklik = ay_sonu_islem_denkligi(bag, gun, tatiller) if takvim.ay_sonu_mu(gun.tarih, tatiller) else None
    if denklik is None:
        return {"aySonuAcikIslem": None, "aySonuIslemKontrol": None}
    return {"aySonuAcikIslem": denklik["acik"], "aySonuIslemKontrol": denklik["kontrolEdilmedi"]}


def ay_sonu_islem_karti(bag: psycopg.Connection, gun: Gun, calisma: int | None) -> dict[str, object]:
    """Ay sonu kartının "islem" bölümü (ay_karti.ay_sonu_karti): ay sonu gününün geçerli çalıştırmasının denkliği {acik, kalemler,
    kontrolEdilmedi}; çalıştırma yoksa None. İşlem mutabakatı kapalıyken bölüm HİÇ yok (kart bugünküyle birebir aynı)."""
    if not islem_ayari.acik_mi():
        return {}
    return {"islem": gunun_islem_denkligi(bag, gun, calisma) if calisma is not None else None}


def ay_sonu_islem_kapanisini_denetle(bag: psycopg.Connection, gun: Gun) -> None:
    """Zincirin son onayından önce, bakiye kuralından (ay_sonu.ay_sonu_kapanisini_denetle) SONRA: işlem mutabakatı açıkken ve gün ay
    sonuyken işlem denk değilse 409 (islem_engeli). Kapanışta bakılan bir günün çalıştırması yoksa sayı bilinmiyor: yine 409
    (ay_sonu_islem_kontrol_edilmedi, vadeli) — bakiye kuralı bu durumda zaten durdurur; sıra değişse de burası sessizce geçmez."""
    if not islem_ayari.acik_mi():
        return
    tatiller = takvim.tatiller(bag)
    if not takvim.ay_sonu_mu(gun.tarih, tatiller):
        return
    denklik = ay_sonu_islem_denkligi(bag, gun, tatiller)
    if denklik is None:
        raise UygulamaHatasi(409, "ay_sonu_islem_kontrol_edilmedi",
                             f"{gun.tarih:%d.%m.%Y} ay sonu günü: karşılaştırması olmayan gün var; işlem mutabakatı kontrol edilmedi, ay sonu günü kapanamaz",
                             liste="vadeli", aySonuGunu=gun.tarih.isoformat())
    hata = islem_engeli(gun.tarih, denklik)
    if hata is not None:
        raise hata
