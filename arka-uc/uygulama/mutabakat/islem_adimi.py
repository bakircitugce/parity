"""
Günün işlem mutabakatı adımı (T-42a) — çalıştırmanın T-Base vadeli listesiyle yaptığı iş: günde kaç liste var, hangisi okundu, sonuç.

Çalıştırma (calistirma.py) günlük karşılaştırmadan SONRA, AYNI çalıştırmanın GunSonucu'yla çağırır: her hesabın banka belgesi günlük
motorun seçtiğidir (mükerrer, seçim, okunamadı, yanlış gün kuralları yeniden yazılmaz — yatirim.py). Saf modüldür: veritabanına
dokunmaz; kayıt islem_saklama.py'de. Yalnız işlem mutabakatı açıkken çağrılır (ayar ISLEM_MUTABAKATI).

Listenin durumu (satır sonuçlarından ayrı; ekran ve rapor bunu gösterir, islem_listesi tablosuna yazılır):
- yuklenmedi        günün dosyalarında vadeli listesi yok. "Bugün işlem yok" DEĞİLDİR: kontrol edilmedi. Uyarı üretmez (ekran ve rapor
                    bölümün kendisinde "yüklenmedi — kontrol edilmedi" der).
- birden_cok_liste  içeriği farklı birden çok liste (ya da biri okunamadı): hangisinin esas olduğu TAHMİN EDİLMEZ; sonuç üretilmez,
                    `birden_cok_islem_listesi` uyarısı olur (ayrıntı: dosya adları). Gün DURMAZ: günlük bakiye mutabakatı yürür.
                    Aynı içerikli kopyalar (aynı dışa aktarımın xls'i ve xlsx'i, iki kez indirilmiş dosya) TEK liste sayılır —
                    T-52'deki "aynı kapanışlı kopya çatışma değil" kuralının eşi; karşılaştırmada hücre yazıları değil okunmuş değerler.
- okunamadi         tek liste, okunamadı (başlık, gün, dosya): nedeni günün uyarılarında zaten var (okunamayan_dosya, hazirlik.py).
- bos               liste okundu, okuyucu HİÇ satır okumadı. 🔴 Satır hatası varsa (hepsi okunamadı) bu "bugün vadesi gelen mevduat
                    yok" DEĞİLDİR: hatalar gövdede taşınır; ekran ve rapor "okunabilen satır yok, N satır okunamadı" der.
- satirlar          en az bir okunabilen satır: vadeli motorun sonuçları. Başka şirketin hesabındaki satır sonuca girmez, IBAN başına
                    `baska_sirketin_hesabi` uyarısı olur (yatirim.py kural 1 — sonuçtan satır düşüren TEK yol budur).
                    🔴 T-42a denetimi (30.09): okunan satırların HEPSİ başka şirketin olunca sonuç satırı sıfır kalır. Bu "bugün vadesi
                    dolan mevduat yok" DEĞİLDİR (bu şirketin listesi hiç kontrol edilmedi) ve `bos`a çevrilmez: ekran ve rapor
                    "satirlar + satırsız" gövdeden "kontrol edilmedi (başka şirketin satırları)" kurar, nedeni uyarıdadır
                    (arayuz gun/islemOzeti.ts, rapor/vadeli_sayfasi.py). Bayrak açıkken böyle bir liste zaten yüklenemez (409
                    dosya_baska_sirketin, sirketler.py); bu duruma iki yol düşer: liste bayrak kapalıyken güne girmiştir (okunmadığı
                    için şirketi bilinmedi) ya da hesap sonradan öteki şirketin listesine geçmiş ve gün yeniden hesaplanmıştır.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from ..okuyucular.tbase_yatirim import YatirimOkumasi
from . import yatirim
from .kapsam import Uyari
from .karsilastirma import GunSonucu
from .okuma import OkunanDosya

DURUMLAR = ("yuklenmedi", "bos", "satirlar", "birden_cok_liste", "okunamadi")  # islem_listesi.durum (göç 0021) ile aynı liste
BIRDEN_COK_LISTE = "birden_cok_islem_listesi"  # uyarı türü (ekran ve rapor sözlüğünde adı var)


@dataclass(frozen=True)
class VadeliAdimi:
    durum: str  # DURUMLAR'dan biri
    dosya_id: int | None  # okunan ya da okunamayan TEK liste (bos, satirlar, okunamadi)
    dosya_adi: str  # günün okumasındaki görünen adı (aynı adlı iki dosyada "ad (#no)")
    dosyalar: tuple[int, ...]  # günün bütün vadeli listesi dosyaları, güne eklenme sırasıyla
    okuma: YatirimOkumasi | None  # okunmuş liste (bos, satirlar)
    hata: tuple[str, str] | None  # okunamadı: (kod, okuyucunun Türkçe cümlesi)
    sonuc: yatirim.VadeliGunSonucu | None  # satirlar
    uyarilar: tuple[Uyari, ...] = ()

    def sayilar(self) -> dict[str, object]:
        """Denetim kaydının ayrıntısı: listenin durumu ve sonuç sayıları."""
        return {"durum": self.durum, **(self.sonuc.sayilar() if self.sonuc else {})}


def ayni_liste(a: YatirimOkumasi, b: YatirimOkumasi) -> bool:
    """İki okuma aynı dışa aktarımın kopyası mı? Günü, okunmuş satırları (hücre yazıları hariç: xls ile xlsx aynı sayıyı farklı yazabilir)
    ve satır hataları (satır, kod) aynıysa evet."""
    def ozu(o: YatirimOkumasi) -> tuple[object, ...]:
        return o.gun, tuple(replace(s, alanlar=()) for s in o.satirlar), tuple((h.satir_no, h.kod) for h in o.hatalar)
    return ozu(a) == ozu(b)


def vadeli_adimi(listeler: Sequence[OkunanDosya], gunluk: GunSonucu, baska_sirketin: Mapping[str, str]) -> VadeliAdimi:
    """Günün vadeli listesi dosyalarından (okuma.GunOkumasi.islem_listeleri, vadeli listesi OKUNARAK) liste durumu ve sonuçlar.
    `gunluk`: aynı çalıştırmanın günlük karşılaştırması; `baska_sirketin`: öteki şirketlerin hesapları (IBAN → şirket kodu)."""
    dosyalar = tuple(d.dosya_id for d in listeler)
    if not listeler:
        return VadeliAdimi("yuklenmedi", None, "", (), None, None, None)
    ilk = listeler[0]
    for d in listeler:
        if d.islem is None and d.hata is None:  # okunmadan gelmiş liste: çağıran bayrağı okumaya vermemiş (sessiz "yüklenmedi" olmasın)
            raise ValueError(f"vadeli listesi okunmamış: {d.ad} (günün okuması işlem listesiyle yapılmalı)")
    kopya = all(d.islem is not None and ilk.islem is not None and ayni_liste(ilk.islem, d.islem) for d in listeler[1:])
    if not kopya:
        return VadeliAdimi("birden_cok_liste", None, "", dosyalar, None, None, None,
                           (Uyari(BIRDEN_COK_LISTE, ", ".join(d.ad for d in listeler)),))
    if ilk.islem is None:
        return VadeliAdimi("okunamadi", ilk.dosya_id, ilk.ad, dosyalar, None, ilk.hata, None)
    if not ilk.islem.satirlar:
        return VadeliAdimi("bos", ilk.dosya_id, ilk.ad, dosyalar, ilk.islem, None, None)
    sonuc = yatirim.karsilastir(ilk.islem.satirlar, gunluk, baska_sirketin, ilk.ad)
    return VadeliAdimi("satirlar", ilk.dosya_id, ilk.ad, dosyalar, ilk.islem, None, sonuc, sonuc.uyarilar)
