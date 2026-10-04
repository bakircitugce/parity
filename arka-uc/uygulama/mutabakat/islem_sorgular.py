"""
İşlem mutabakatının okuma sorguları (T-42a) — ekranın sonuç gövdesindeki "islemler" alanı ile raporun Investment / Loan / FX sayfaları
AYNI işlevden gelir (gun_islemleri): ekranda görülen ile Excel'de yazan iki ayrı hesaptan çıkmasın (sorgular.py'nin kuralı).

Yapı (ortak sözleşme; tutarlar düz ondalık metin "1234.56", boş olan null; tarih ISO; cümleler istenen dilde):
  vadeli: {durum, dosya: {id, ad} | null, hatalar: [{satirNo, neden, kod}], satirlar: [...], toplam: {beklenen, banka} | null}
  kredi / doviz: {durum: yuklenmedi | islem_yok_beyani, beyan: {kullanici, adSoyad, zaman} | null}
- Satırlar T-Base listesinin sırasıyla (satır numarası). Satırdaki `hesap` listedeki hesaptır (adı çalıştırma anındaki); listede olmayan
  hesapta null — IBAN yine `iban` alanında. `banka`, `tur`, `aktif`: T-Base'in Bank, Type, Active yazıları.
- Durum `satirlar` iken `satirlar` boşsa listenin okunan satırlarının HEPSİ başka şirketin hesabındadır (islem_adimi.py; uyarısı
  baska_sirketin_hesabi): "liste boş" (`bos`) değildir, bu şirketin vadeli kontrolü yapılmamıştır.
- `toplam`: beklenen = satırların dönüş tutarı toplamı; banka = BULUNAN girişlerin toplamı (girişi bulunmayan satır sayılmaz; iki toplam
  arasındaki fark bulunamayan ya da farklı girişlerdir). İkisi de iki bağımsız yoldan (para.topla). Satır yoksa null; satırlar birden
  çok para birimindeyse de null — TL ile EUR toplanmaz (anlamsız bir sayı ekranda "toplam" diye görünmesin).
- Satır hatalarının nedeni: Türkçede okuyucunun kendi cümlesi, başka dilde okuma hatası KODUNUN başlığı (aciklama_uyari.OKUMA_HATASI;
  okuyucunun cümlesi Türkçedir, çevrilmez — uyarılardaki kural). `kod` da taşınır (ekran kendi sözlüğünden kurabilsin).
- Bayrağa (ISLEM_MUTABAKATI) BAKMAZ: çağıran bakar (ekran adresleri isteğin bayrağına, rapor kendi parametresine). İşlem mutabakatı
  kapalıyken yapılmış çalıştırmada None: o çalıştırma listeye bakmamıştır — "yüklenmedi" denmez (liste yüklenmiş olabilir).
"""

from __future__ import annotations

from decimal import Decimal

import psycopg

from ..aciklama import dil_sec
from ..aciklama_uyari import okuma_hatasi_basligi
from ..aciklama_yatirim import metin
from ..okuyucular.tbase_yatirim import YatirimOkumasi
from ..para import duz_yaz, topla
from .gun import Gun
from .islem_saklama import BEYAN_LISTELERI, gecerli_beyan

_SATIRLAR = (
    "SELECT m.satir_no, m.banka_metni, m.hesap_id, m.hesap_adi, m.iban, m.para_birimi, m.islem_tarihi, m.valor_tarihi, m.vade_tarihi, "
    "m.anapara, m.faiz_orani, m.faiz, m.stopaj, m.diger_vergi, m.fon, m.net_kazanc, m.beklenen, m.banka, m.fark, m.sonuc, m.sebep, "
    "m.ayrinti, d.ad, h.aciklama, m.okuma_notu, m.tur_metni, m.aktif_metni FROM islem_mutabakati m "
    "LEFT JOIN ekstre e ON e.id = m.ekstre_id LEFT JOIN dosya d ON d.id = e.dosya_id "
    "LEFT JOIN ekstre_hareket h ON h.ekstre_id = m.ekstre_id AND h.sira = m.hareket_sira "
    "WHERE m.calisma_id = %s AND m.liste = 'vadeli' ORDER BY m.satir_no, m.id")


def _tutar(deger: Decimal | None) -> str | None:
    return None if deger is None else duz_yaz(deger)


def satir_hatasi(hata: dict[str, object], dil: str) -> dict[str, object]:
    """Okuyucunun satır hatası (kayıtta ya da okumada {satir_no, kod, neden}) istenen dilde."""
    neden = str(hata["neden"]) if dil == "tr" else okuma_hatasi_basligi(hata["kod"], dil)
    return {"satirNo": hata["satir_no"], "neden": neden, "kod": hata["kod"]}


def _vadeli_satirlari(bag: psycopg.Connection, calisma_id: int, dil: str) -> tuple[list[dict[str, object]], list[Decimal], list[Decimal]]:
    satirlar: list[dict[str, object]] = []
    beklenenler: list[Decimal] = []
    bankalar: list[Decimal] = []
    for (no, banka_metni, hesap_id, hesap_adi, iban, pb, islem, valor, vade, anapara, oran, faiz, stopaj, diger, fon, net, beklenen, banka,
         fark, sonuc, sebep, ayrinti, belge, aciklama, notu, tur, aktif) in bag.execute(_SATIRLAR, (calisma_id,)).fetchall():
        beklenenler.append(beklenen)
        if banka is not None:
            bankalar.append(banka)
        satirlar.append({
            "satirNo": no, "banka": banka_metni, "hesap": {"iban": iban, "ad": hesap_adi or iban} if hesap_id is not None else None,
            "iban": iban, "paraBirimi": pb, "tur": tur, "aktif": aktif, "islemTarihi": islem.isoformat(), "valorTarihi": valor.isoformat(),
            "vadeTarihi": vade.isoformat(), "anapara": duz_yaz(anapara), "faizOrani": duz_yaz(oran), "faiz": duz_yaz(faiz),
            "stopaj": duz_yaz(stopaj), "digerVergi": duz_yaz(diger), "fon": duz_yaz(fon), "netKazanc": duz_yaz(net),
            "donusTutari": duz_yaz(beklenen), "bankaTutari": _tutar(banka), "fark": _tutar(fark), "sonuc": sonuc,
            "sebep": sebep if dil == "tr" or not ayrinti.get("kod") else metin(ayrinti, dil),
            "belge": {"ad": belge} if belge is not None else None, "hareketAciklamasi": aciklama, "okumaNotu": notu,
        })
    return satirlar, beklenenler, bankalar


def vadeli_bolumu(bag: psycopg.Connection, calisma_id: int, dil: str = "tr") -> dict[str, object] | None:
    """Çalıştırmanın vadeli bölümü; çalıştırma işlem mutabakatı kapalıyken yapıldıysa None."""
    dil = dil_sec(dil)
    liste = bag.execute("SELECT l.durum, l.dosya_id, d.ad, l.hatalar FROM islem_listesi l LEFT JOIN dosya d ON d.id = l.dosya_id "
                        "WHERE l.calisma_id = %s AND l.liste = 'vadeli'", (calisma_id,)).fetchone()
    if liste is None:
        return None
    durum, dosya_id, dosya_adi, hatalar = liste
    satirlar, beklenenler, bankalar = _vadeli_satirlari(bag, calisma_id, dil)
    tek_para = len({s["paraBirimi"] for s in satirlar}) == 1  # boş listede de yanlış: toplam yok
    toplam = {"beklenen": duz_yaz(topla(beklenenler)), "banka": duz_yaz(topla(bankalar))} if tek_para else None
    return {"durum": durum, "dosya": {"id": dosya_id, "ad": dosya_adi} if dosya_id is not None else None,
            "hatalar": [satir_hatasi(h, dil) for h in hatalar], "satirlar": satirlar, "toplam": toplam}


def beyan_bolumu(bag: psycopg.Connection, gun: Gun, liste: str) -> dict[str, object]:
    """Kredi ya da döviz: günün geçerli "bugün işlem yok" beyanı varsa kim ve ne zaman; yoksa "yüklenmedi" (kontrol edilmedi)."""
    beyan = gecerli_beyan(bag, gun, liste)
    if beyan is None:
        return {"durum": "yuklenmedi", "beyan": None}
    kullanici_adi, ad_soyad, _, zaman = beyan
    return {"durum": "islem_yok_beyani", "beyan": {"kullanici": kullanici_adi, "adSoyad": ad_soyad, "zaman": zaman.isoformat()}}  # type: ignore[attr-defined]


def gun_islemleri(bag: psycopg.Connection, gun: Gun, calisma_id: int, dil: str = "tr",
                  beyanlar: dict[str, object] | None = None) -> dict[str, object] | None:
    """Çalıştırmanın işlem mutabakatı {vadeli, kredi, doviz} `dil`de (ekranın "islemler"i ve raporun sayfaları); çalıştırma işlem
    mutabakatı kapalıyken yapıldıysa None. Bayrağa bakmaz (dosya başı). `beyanlar` (T-106): kredi / döviz beyanı günündür, çalıştırmanın
    değil; yeniden açılmış günün eski kapanışının raporu beyanları kapanış anındaki hâlinden alır (mutabakat/kapanislar.py), günün
    bugünkü hâlinden değil. Verilmezse günün geçerli beyanı (bugünkü davranış)."""
    dil = dil_sec(dil)
    vadeli = vadeli_bolumu(bag, calisma_id, dil)
    if vadeli is None:
        return None
    if beyanlar is not None:
        return {"vadeli": vadeli, **{liste: beyanlar[liste] for liste in BEYAN_LISTELERI}}
    return {"vadeli": vadeli, **{liste: beyan_bolumu(bag, gun, liste) for liste in BEYAN_LISTELERI}}


def liste_ozeti(okuma: YatirimOkumasi) -> dict[str, object]:
    """Okuma önizlemesinde (okuma_api.py) okunmuş vadeli listesinin özeti: okunan satır sayısı, listenin günü, satır hataları (neden
    okuyucunun Türkçe cümlesi, `kod` ekranın sözlüğü için — rapor satırlarının hatalarıyla aynı biçim)."""
    return {"liste": "vadeli", "satirSayisi": len(okuma.satirlar), "gun": okuma.gun.isoformat(),
            "hatalar": [{"satirNo": h.satir_no, "neden": h.neden, "kod": h.kod} for h in okuma.hatalar]}
