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
from typing import TYPE_CHECKING

from ..okuyucular.tbase_yatirim import YatirimOkumasi
from ..talimat import zarf
from ..para import duz_yaz
from ..talimat.eslestirme import Eslesme, Satirsiz, eslestir, eslestir_doviz
from ..talimat.okuma import Talimat, TalimatHatasi
from ..talimat.okuma import oku as talimat_oku
from ..talimat.okuma import unvan_gecer_mi
from ..talimat.okuma_doviz import DovizTalimati
from . import yatirim
from .kapsam import Uyari
from .karsilastirma import GunSonucu
from .okuma import OkunanDosya

if TYPE_CHECKING:
    from .doviz_adimi import DovizAdimi

DURUMLAR = ("yuklenmedi", "bos", "satirlar", "birden_cok_liste", "okunamadi")  # islem_listesi.durum (göç 0021) ile aynı liste
BIRDEN_COK_LISTE = "birden_cok_islem_listesi"  # uyarı türü (ekran ve rapor sözlüğünde adı var)
TALIMAT_OKUNAMADI, TALIMAT_SATIRSIZ = "talimat_okunamadi", "talimat_satirsiz"  # T-197 uyarı türleri (etiketler.py, gun.tr/en.ts)
TALIMAT_TUTMUYOR, TALIMAT_BIRDEN_COK = "talimat_tutmuyor", "talimat_birden_cok"  # satırın eşleşmesi insana düşer; sütun sağda kalmasın
TALIMAT_UNVAN = "talimat_unvan"  # Tuğçe 01.11 §4/§6: talimatta şirketin unvanı geçmiyorsa (üç şirketin talimatı aynı klasörde karışık)
TALIMAT_PAYLASILAN = "talimat_paylasilan"  # aynı talimat birden çok satırın tek adayı (eslestirme.py 'paylasilan')
TALIMAT_PAYLASILAN = "talimat_paylasilan"  # aynı talimat birden çok satırın tek adayı (eslestirme.py 'paylasilan')
TALIMAT_PAYLASILAN = "talimat_paylasilan"  # aynı talimat birden çok satırın tek adayı (eslestirme.py 'paylasilan')
_TALIMAT_ALAN_ADI = {"anapara": "anapara", "faiz": "brüt faiz", "stopaj": "yasal kesintiler", "net_kazanc": "net faiz",
                     "valor_tarihi": "valör",  # döviz: eslestirme.DOVIZ_ALANLARI
                     "kur": "kur", "karsi_tutar": "TL karşılığı"}  # 01.11 öncesi kuralın kayıtları (eski çalıştırmalar) için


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


@dataclass(frozen=True)
class TalimatAdimi:
    """T-197: günün talimatlarının okunması, vadeli satırlarıyla (ve döviz listesi açıksa döviz satırlarıyla) eşleştirilmesi
    (ayar TALIMAT_KONTROLU; kayıt islem_saklama.py)."""
    okunan: tuple[tuple[int, str, Talimat | DovizTalimati], ...]  # (dosya no, görünen ad, talimat)
    okunamayan: tuple[tuple[int, str, str, str], ...]  # (dosya no, ad, kod, Türkçe neden)
    eslesmeler: tuple[Eslesme, ...]  # vadeli satırı başına
    satirsizlar: tuple[Satirsiz, ...]  # vadeli ve döviz: hiçbir satıra bağlanamayan talimatlar
    uyarilar: tuple[Uyari, ...] = ()
    doviz_eslesmeler: tuple[Eslesme, ...] = ()  # döviz satırı başına (DOVIZ_LISTESI açıkken ve liste okunduysa)

    def sayilar(self) -> dict[str, int]:
        sayac: dict[str, int] = {"talimat": len(self.okunan), "okunamayan": len(self.okunamayan), "satirsiz": len(self.satirsizlar)}
        for e in self.eslesmeler:
            sayac[e.durum] = sayac.get(e.durum, 0) + 1
        for e in self.doviz_eslesmeler:
            sayac[f"doviz_{e.durum}"] = sayac.get(f"doviz_{e.durum}", 0) + 1
        return sayac


def talimat_adimi(dosyalar: Sequence[tuple[int, str, bytes]], vadeli: VadeliAdimi, doviz: DovizAdimi | None = None,
                  unvan: str = "") -> TalimatAdimi:
    """Günün talimat dosyaları (tür "talimat": zarf ya da PDF) okunur; vadeli talimatlar vadeli adımının, döviz talimatları döviz
    adımının satırlarıyla eşleştirilir (talimat/eslestirme.py). Okunamayan talimat günü DURDURMAZ: uyarı olur, kalanlar eşleştirilir.
    Satır yoksa (liste yüklenmedi / okunamadı / döviz listesi kapalı) o türün her talimatı satırsızdır. `unvan` (şirketin adı) verilirse
    metninde geçmeyen talimat `talimat_unvan` uyarısı alır (eşleştirmeden düşmez: hesap zaten IBAN'la bağlanır; uyarı insana).
    Aynı talimat birden çok satırın tek adayıysa satırlar `paylasilan`, dosya başına `talimat_paylasilan` uyarısı (satır numaralarıyla)."""
    okunan: list[tuple[int, str, Talimat | DovizTalimati]] = []
    okunamayan: list[tuple[int, str, str, str]] = []
    uyarilar: list[Uyari] = []
    for dosya_id, ad, icerik in dosyalar:
        try:
            pdf = zarf.belge(icerik)
            if pdf is None:
                raise TalimatHatasi("talimat_zarf", "imza zarfı açılamadı")
            okunan.append((dosya_id, ad, talimat_oku(pdf)))
            if not unvan_gecer_mi(pdf, unvan):
                uyarilar.append(Uyari(TALIMAT_UNVAN, f"{ad}: {unvan}"))  # başlık 'geçmiyor' der; ayrıntı dilden bağımsız (T-96)
        except TalimatHatasi as hata:
            okunamayan.append((dosya_id, ad, hata.kod, str(hata)))
            uyarilar.append(Uyari(TALIMAT_OKUNAMADI, f"{ad}: {hata}"))
    satirlar = [s.satir for s in vadeli.sonuc.sonuclar] if vadeli.sonuc else []
    talimatlar = [(d, t) for d, _, t in okunan]
    eslesmeler, satirsizlar = eslestir(satirlar, talimatlar)  # type: ignore[arg-type]
    doviz_satirlar = list(doviz.satirlar()) if doviz is not None else []
    doviz_eslesmeler, doviz_satirsizlar = eslestir_doviz(doviz_satirlar, talimatlar)  # liste yoksa her döviz talimatı satırsız
    satirsizlar += doviz_satirsizlar
    adlar = {d: ad for d, ad, _ in okunan}
    uyarilar += [Uyari(TALIMAT_SATIRSIZ, f"{adlar[s.dosya_id]} ({_talimat_kimligi(s.talimat)})") for s in satirsizlar]
    for liste, grup in (("", eslesmeler), ("döviz ", doviz_eslesmeler)):
        uyarilar += [Uyari(TALIMAT_TUTMUYOR, f"{adlar[e.dosya_id]}: {', '.join(_TALIMAT_ALAN_ADI.get(a, a) for a in e.tutmayan)}")
                     for e in grup if e.durum == "tutmuyor" and e.dosya_id is not None]
        uyarilar += [Uyari(TALIMAT_BIRDEN_COK, f"{liste}satır {e.satir_no}") for e in grup if e.durum == "birden_cok"]
        paylasilan: dict[int, list[int]] = {}
        for e in grup:
            if e.durum == "paylasilan" and e.dosya_id is not None:
                paylasilan.setdefault(e.dosya_id, []).append(e.satir_no)
        uyarilar += [Uyari(TALIMAT_PAYLASILAN, f"{adlar[d]}: {liste}{', '.join(str(n) for n in nolar)}") for d, nolar in paylasilan.items()]
        paylasilan: dict[int, list[int]] = {}
        for e in grup:
            if e.durum == "paylasilan" and e.dosya_id is not None:
                paylasilan.setdefault(e.dosya_id, []).append(e.satir_no)
        uyarilar += [Uyari(TALIMAT_PAYLASILAN, f"{adlar[d]}: {liste}{', '.join(str(n) for n in nolar)}") for d, nolar in paylasilan.items()]
        paylasilan: dict[int, list[int]] = {}
        for e in grup:
            if e.durum == "paylasilan" and e.dosya_id is not None:
                paylasilan.setdefault(e.dosya_id, []).append(e.satir_no)
        uyarilar += [Uyari(TALIMAT_PAYLASILAN, f"{adlar[d]}: {liste}{', '.join(str(n) for n in nolar)}") for d, nolar in paylasilan.items()]
    return TalimatAdimi(tuple(okunan), tuple(okunamayan), tuple(eslesmeler), tuple(satirsizlar), tuple(uyarilar), tuple(doviz_eslesmeler))


def _talimat_kimligi(t: Talimat | DovizTalimati) -> str:
    """Satırsız talimatın uyarıdaki kimliği: vadelide hesap, dövizde döviz tutarı ve valör (döviz listesinde IBAN yok)."""
    if isinstance(t, DovizTalimati):
        return f"{t.para_birimi} {duz_yaz(t.tutar)}, valör {t.valor:%d.%m.%Y}"
    return t.iban
