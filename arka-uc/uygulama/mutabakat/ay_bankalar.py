"""
Ayın banka × gün görünümü (T-207 parça 11; yeni tasarımın "ay ısı haritası") — GET /api/aylar/{ay}/bankalar

Ay sayfasının takvimi günün BÜTÜNÜNÜ söyler (kaç hesap, kaç OK, kaç incelenecek). Bu uç aynı sayıları BANKA BANKA verir: hangi bankanın
hangi günü tutmuş, hangisinde bakılacak hesap kalmış. Ekran hesap yapmaz: hücrenin durumu (tamam / incele) ve sayıları sunucunundur.

- Kaynak: ayın GEÇERLİ karşılaştırmalarının kayıtlı sonuçları (pano_donem.donem_satirlari — dönem analiziyle aynı satırlar, tek şirket).
  Sayım kuralı gün ekranı, ay sayfası ve panoyla aynı: incelenecek = hesap − OK − payroll (T-147; kayıtları tutmayan payroll payroll
  sayılmaz — T-171 / T-175, sorgular.payroll_mu). Her gün için banka hücrelerinin toplamı ay sayfasının o günkü hesap / ok / payroll /
  incelenecek sayılarına eşittir (test_ay_bankalar ölçer).
- gunler: ayın HER takvim günü, 1'den sona; takvim alanları ay sayfasıyla aynı (isGunu, haftaSonu, tatil, aySonu) + `karsilastirildi`
  (o gün geçerli karşılaştırma var mı).
- bankalar: ayda en az bir sonucu olan her banka, ada göre sıralı (aydan aya yeri değişmesin; Türkçe harfler raporlardaki kuralla —
  rapor/belge_sirasi.sade_anahtar: "Örnek Bank" O'da, "İş Bankası" I'da); `hesap` = ayda sonucu olan hesap sayısı,
  `gunSayisi` = sonucu olan gün, `inceleGun` = bakılacak hesabı olan gün. `gunler`: YALNIZ sonucu olan günlerin hücreleri — karşılaştırılmamış
  günde hücre yoktur (ekran "karşılaştırılmadı" çizer; sıfır yazılmaz, sıfır sanılmasın).
- Hücre: {tarih, hesap, ok, payroll, incelenecek, durum}; durum = "incele" (incelenecek > 0) ya da "tamam".
- Yeni özellik kapalı başlar (AGENTS kural 8): ayar YENI_TASARIM kapalıyken uç {"acik": false} döner (ekran zaten sormaz; hatirlatma_api
  düzeni). Yetki ve doğrulama sırası ay sayfasıyla aynı (ay_api): oturum → şirket → ay. Okuma ucudur; denetim kaydı yazmaz.
"""

from __future__ import annotations

import calendar
from collections import Counter, defaultdict
from datetime import date, timedelta

import psycopg

from .. import takvim
from ..pano_donem import donem_satirlari
from ..rapor.belge_sirasi import sade_anahtar
from ..sirketler import Sirket
from .sorgular import payroll_mu

# donem_satirlari satırındaki yerler (pano_donem._SATIRLAR): tarih 0, hesap 1, banka kodu 5, banka adı 6, sonuç 7, ay sonu istisnası 14,
# T-Base ≠ SAP farkı 18, payroll'da boş taraflar 19
_TARIH, _HESAP, _BANKA_KODU, _BANKA_ADI, _SONUC, _ISTISNA, _TBASE_SAP, _BOS = 0, 1, 5, 6, 7, 14, 18, 19


def _hucre(tarih: date, sayim: Counter) -> dict[str, object]:
    """Bir bankanın bir günü. incelenecek = hesap − OK − payroll (ay sayfası ve gün ekranıyla aynı)."""
    hesap, ok, payroll = sayim["hesap"], sayim["ok"], sayim["payroll"]
    incelenecek = hesap - ok - payroll
    return {"tarih": tarih.isoformat(), "hesap": hesap, "ok": ok, "payroll": payroll, "incelenecek": incelenecek,
            "durum": "incele" if incelenecek > 0 else "tamam"}


def ay_bankalari(bag: psycopg.Connection, sirket: Sirket, yil: int, ay: int) -> dict[str, object]:
    """GET /api/aylar/{ay}/bankalar gövdesi (modül açıklaması); `acik` alanını uç ekler."""
    tatiller = takvim.tatiller(bag)
    bas, son = date(yil, ay, 1), date(yil, ay, calendar.monthrange(yil, ay)[1])
    adlar = dict(bag.execute("SELECT tarih, ad FROM tatil WHERE tarih BETWEEN %s AND %s", (bas, son)).fetchall())
    karsilastirilan = {t for (t,) in bag.execute(
        "SELECT DISTINCT tarih FROM mutabakat_calismasi WHERE durum = 'gecerli' AND sirket_id = %s AND tarih BETWEEN %s AND %s",
        (sirket.id, bas, son)).fetchall()}

    sayimlar: dict[str, dict[date, Counter]] = defaultdict(lambda: defaultdict(Counter))
    banka_adlari: dict[str, str] = {}
    banka_hesaplari: dict[str, set[int]] = defaultdict(set)
    for s in donem_satirlari(bag, [sirket.id], bas, son):
        kod = str(s[_BANKA_KODU])
        banka_adlari[kod] = str(s[_BANKA_ADI])
        banka_hesaplari[kod].add(s[_HESAP])
        sayim = sayimlar[kod][s[_TARIH]]
        sayim["hesap"] += 1
        if s[_SONUC] == "ok":
            sayim["ok"] += 1
        elif payroll_mu(s[_SONUC], s[_ISTISNA], tbase_sap_ayri=s[_TBASE_SAP] is not None, bakiye_bos=s[_BOS] is not None):
            sayim["payroll"] += 1

    bankalar = []
    for kod, ad in sorted(banka_adlari.items(), key=lambda b: (sade_anahtar(b[1]), b[0])):
        hucreler = [_hucre(tarih, sayim) for tarih, sayim in sorted(sayimlar[kod].items())]
        bankalar.append({"kod": kod, "ad": ad, "hesap": len(banka_hesaplari[kod]), "gunSayisi": len(hucreler),
                         "inceleGun": sum(1 for h in hucreler if h["durum"] == "incele"), "gunler": hucreler})
    gunler = []
    for i in range(son.day):
        tarih = bas + timedelta(days=i)
        gunler.append({"tarih": tarih.isoformat(), "isGunu": takvim.mutabakat_gunu_mu(tarih, tatiller), "haftaSonu": takvim.hafta_sonu_mu(tarih),
                       "tatil": adlar.get(tarih), "aySonu": takvim.ay_sonu_mu(tarih), "karsilastirildi": tarih in karsilastirilan})
    return {"ay": f"{yil:04d}-{ay:02d}", "sirket": sirket.kod, "gunler": gunler, "bankalar": bankalar}
