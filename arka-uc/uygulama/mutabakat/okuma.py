"""
Günün okunması — çalıştırma (calistirma.py) ile okuma önizlemesi (okuma_api.py) AYNI yoldan okur: ekranda "bu dosyadan
bunu okudum" denilen ile karşılaştırmaya giren ayrı hesaplanmaz.

- Günün her dosyası içerikten tanınır ve okunur (hazirlik.dosyayi_oku); okunamayan dosya nedeniyle (kod, açıklama) kalır.
- Aynı adlı iki dosya varsa adlarına dosya numarası eklenir (uyarı ve kaynak gösterimi karışmasın).
- Ekstreler o ANDA elde olan geçmişe göre doğrulanır: saklanmış ekstreler (seçimle dışarıda kalanlar hariç) ve günün kendi
  ekstreleri. Veritabanına yazmaz.
- IBAN'sız ekstre (QNB/HSBC MT940 hesap no, maskeli IBAN) hesap listesiyle tek hesaba bağlanır (eslesme.py, T-48); sıfır ya
  da birden çok adaya düşen ekstre `eslesmeyenler`e girer: karşılaştırmaya girmez, çalıştırma `hesap_eslesmedi` uyarısı verir.
- T-Base vadeli listesi (T-42a) yalnız işlem mutabakatı açıkken okunur; ayar verilmezse isteğin bayrağı (islem_ayari.py) geçer.
  Çalıştırma ve önizleme aynı bayrakla okur: ekranda "okudum" denilen liste karşılaştırmaya girenle aynıdır.
- Çok hesaplı belgede okunamayan hesaplar (T-122) dosyanın `kismi`sinde durur: önizleme gösterir, çalıştırma "hesap_okunamadi" uyarısı
  yazar (kapsam_kur); okunabilen hesapları olağan ekstre gibi bağlanır ve doğrulanır.
- Okuma önbelleği (T-58, okuma_onbellegi/): her dosyanın belgeden SAF okuması (biçim, tür, ekstre okuyucusunun sonucu) içerik özeti +
  sürüm damgasıyla saklanır; görüntüden okuma bir kez yapılır. 🔴 Güne, şirkete ve hesap listesine bağlı adımlar önbelleğe girmez, her
  okumada burada yeniden yapılır: hareketsiz bakiye (önceki gün), güne çekme (takvim), hesaba bağlama, doğrulama (o anki geçmiş);
  T-Base raporu ve vadeli listesi de (gün ve dosya adı) her seferinde okunur.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date

import psycopg

from .. import doviz_ayari, eslesme, ilerleme, islem_ayari, takvim
from ..dogrulama import dogrula
from ..dosya_turu import Tespit
from ..okuma_onbellegi import onbellek as okuma_onbellegi
from ..okuyucular.ekstre import Ekstre, KismiHata
from ..okuyucular.tbase import RaporOkumasi
from ..okuyucular.tbase_doviz import DovizOkumasi
from ..okuyucular.tbase_yatirim import YatirimOkumasi
from . import saklama
from .gun import Gun
from .hazirlik import DosyaOkumasi, dosyayi_oku, gune_cek, hareketsiz_bakiye, onceki_kapanis
from .kapsam import GunBelgesi, OkunamayanDosya


@dataclass(frozen=True)
class Eslesmeyen:
    """Hesaba bağlanamayan ekstre (T-48): IBAN'sız belge listede sıfır ya da birden çok hesaba düştü; karşılaştırmaya girmez, uyarı olur."""

    sira: int
    ekstre: Ekstre
    durum: str  # yok · coklu
    adaylar: tuple[str, ...]  # aday IBAN'lar (çoklu ise)


@dataclass(frozen=True)
class OkunanDosya:
    dosya_id: int
    ad: str  # görünen ad (aynı adlı dosyalarda "ad (#no)")
    ozet: str  # içeriğin SHA-256 özeti
    tespit: Tespit
    rapor: RaporOkumasi | None
    belgeler: tuple[tuple[int, GunBelgesi], ...]  # (dosyadaki sıra, doğrulanmış ekstre)
    hata: tuple[str, str] | None  # hiç okunamadıysa (kod, açıklama)
    eslesmeyenler: tuple[Eslesmeyen, ...] = ()  # hesaba bağlanamayan ekstreler (T-48)
    islem: YatirimOkumasi | None = None  # okunmuş T-Base vadeli listesi (işlem mutabakatı açıkken, T-42a)
    kismi: tuple[KismiHata, ...] = ()  # çok hesaplı belgede okunamayan hesaplar (T-122); `belgeler` okunabilenler
    doviz: DovizOkumasi | None = None  # T-42c: okunmus doviz listesi (yalniz DOVIZ_LISTESI acikken)


@dataclass(frozen=True)
class GunOkumasi:
    dosyalar: tuple[OkunanDosya, ...]  # güne eklenme sırasıyla

    def eslesmeyenler(self) -> list[tuple[str, Eslesmeyen]]:
        """(görünen ad, bağlanamayan ekstre)"""
        return [(d.ad, e) for d in self.dosyalar for e in d.eslesmeyenler]

    def raporlar(self) -> list[tuple[str, RaporOkumasi, int]]:
        """(görünen ad, okuma, dosya no)"""
        return [(d.ad, d.rapor, d.dosya_id) for d in self.dosyalar if d.rapor is not None]

    def belgeler(self) -> list[tuple[int, int, GunBelgesi]]:
        """(dosya no, dosyadaki sıra, doğrulanmış ekstre)"""
        return [(d.dosya_id, sira, b) for d in self.dosyalar for sira, b in d.belgeler]

    def okunamayanlar(self) -> list[OkunamayanDosya]:
        """(görünen ad, hata kodu, neden) — kod uyarıya taşınır: Türkçe dışındaki dil ayrıntıyı ondan kurar (T-96)"""
        return [OkunamayanDosya(d.ad, *d.hata) for d in self.dosyalar if d.hata is not None]

    def kismi_hatalar(self) -> list[tuple[str, KismiHata]]:
        """(görünen ad, okunamayan hesap) — çok hesaplı belgenin düşen hesapları (T-122); kapsam_kur "hesap_okunamadi" uyarısı yazar"""
        return [(d.ad, k) for d in self.dosyalar for k in d.kismi]

    def ozetler(self) -> list[str]:
        return [d.ozet for d in self.dosyalar]

    def islem_listeleri(self) -> list[OkunanDosya]:
        """Günün T-Base vadeli listesi dosyaları (tür "investment"), güne eklenme sırasıyla — okunmuş (`islem`) ya da okunamamış
        (`hata`). Kaç tane olduğu ve hangisinin okunduğu çalıştırmanın kararıdır (islem_adimi.py)."""
        return [d for d in self.dosyalar if d.tespit.tur == "investment"]

    def doviz_listeleri(self) -> list[OkunanDosya]:
        """Günün T-Base döviz listesi dosyaları (tür "doviz_listesi", T-42c), güne eklenme sırasıyla — okunmuş (`doviz`) ya da
        okunamamış (`hata`); bayrak kapalıyken okunmamış (ikisi de yok)."""
        return [d for d in self.dosyalar if d.tespit.tur == "doviz_listesi"]


def gunu_oku(bag: psycopg.Connection, gun: Gun, islem_listesi: bool | None = None, doviz_listesi: bool | None = None) -> GunOkumasi:
    """Günün dosyalarını okur ve ekstrelerini doğrular (yazmaz). `islem_listesi`: vadeli listesi okunsun mu (verilmezse isteğin
    işlem mutabakatı bayrağı)."""
    islem = islem_ayari.acik_mi() if islem_listesi is None else islem_listesi
    doviz = doviz_ayari.acik_mi() if doviz_listesi is None else doviz_listesi  # T-42c
    dosyalar = saklama.gun_dosyalari(bag, gun)
    tatil = takvim.tatiller(bag)  # T-38: süreklilikte hafta sonu ve tatil boşluk sayılmaz; T-115: dönem ekstresinin güne çekilmesi
    gecmis_db = saklama.gecmis(bag)  # T-118: hareketsiz bakiyesiz belgenin bakiyesi önceki günden; aşağıda süreklilik için de kullanılır
    ad_sayisi = Counter(ad for _, ad, _, _ in dosyalar)
    onbellek = okuma_onbellegi.hazirla(bag, [icerik for _, _, _, icerik in dosyalar])  # T-58: kayıtlar tek sorguda
    okunanlar: list[tuple[int, str, str, DosyaOkumasi]] = []
    ileri: dict[tuple[int, int], Ekstre] = {}  # T-158: ay sonu gününe ileri yazılan belgenin çekilmeden önceki hâli
    for sira_no, (dosya_id, ad, ozet, icerik) in enumerate(dosyalar, start=1):
        gorunen = ad if ad_sayisi[ad] == 1 else f"{ad} (#{dosya_id})"
        ilerleme.adim(gun, "dosya_okunuyor", dosya=gorunen, sira=sira_no, toplam=len(dosyalar))  # T-59: ekran canlı görür
        # gün: tarihsiz T-Base dışa aktarımı ve vadeli listesi için; belgeden saf okuma önbellekten (T-58), gerisi her seferinde
        okuma = dosyayi_oku(gorunen, icerik, gun.tarih, islem_listesi=islem, doviz_listesi=doviz, saf=onbellek.oku(icerik, gorunen))
        # T-118 önce bakiye (önceki gün / 0), sonra T-115 dönem ekstresinin güne çekilmesi (çözülmüş belge "hareketsiz: açılış = kapanış")
        cozulmus = [hareketsiz_bakiye(e, gecmis_db) for e in okuma.ekstreler]
        cekilmis = [gune_cek(e, gun.tarih, tatil) for e in cozulmus]
        ileri.update({(dosya_id, sira): once for sira, (once, sonra) in enumerate(zip(cozulmus, cekilmis), start=1)
                      if once.tarih < gun.tarih == sonra.tarih})  # T-158 kural 4: ay sonu gününe ileri yazılan
        okuma = replace(okuma, ekstreler=tuple(cekilmis))
        okunanlar.append((dosya_id, gorunen, ozet, okuma))
    # T-48: IBAN'sız ekstre (banka hesap no, maskeli IBAN) hesap listesiyle TEK hesaba bağlanır; bağlanamayan ayrı listeye düşer
    ilerleme.adim(gun, "hesaplar_baglaniyor", dosya_sayisi=len(dosyalar))
    esleme = {(dosya_id, sira): eslesme.esle(bag, e) for dosya_id, _, _, okuma in okunanlar for sira, e in enumerate(okuma.ekstreler, start=1)}
    bagli = {anahtar: es.ekstre for anahtar, es in esleme.items() if es.bagli}
    # T-158: ileri yazılan belge yalnız hesabın o güne düşen BAŞKA belgesi yoksa kullanılır (kendi tarihli ya da kural 1–3 ile çekilmiş);
    # varsa eski gününe döner ("başka gün"): ay sonunun kendi ekstresi dururken Cuma'nınki mükerrer belge çıkarmasın (T-158 incelemesi).
    # Karar hesaba bağlandıktan SONRA: IBAN'sız belge (MT940 hesap no) hesabını burada bulur.
    kendi = {e.iban for anahtar, e in bagli.items() if e.tarih == gun.tarih and anahtar not in ileri}
    for anahtar, once in ileri.items():
        if anahtar in bagli and bagli[anahtar].iban in kendi:
            bagli[anahtar] = replace(bagli[anahtar], tarih=once.tarih, donem_basi=once.donem_basi)
    ilerleme.adim(gun, "dogrulaniyor", ekstre=len(bagli))
    gecmis = [*gecmis_db, *bagli.values()]
    return GunOkumasi(tuple(
        OkunanDosya(dosya_id, gorunen, ozet, okuma.tespit, okuma.rapor,
                    tuple((sira, GunBelgesi(gorunen, bagli[(dosya_id, sira)], dogrula(bagli[(dosya_id, sira)], onceki_kapanis(bagli[(dosya_id, sira)], gecmis), tatil),
                                            ileri[(dosya_id, sira)].tarih if (dosya_id, sira) in ileri and bagli[(dosya_id, sira)].tarih == gun.tarih else None))
                          for sira in range(1, len(okuma.ekstreler) + 1) if (dosya_id, sira) in bagli),
                    okuma.hata,
                    tuple(Eslesmeyen(sira, es.ekstre, es.durum, tuple(a.iban for a in es.adaylar))
                          for sira, e in enumerate(okuma.ekstreler, start=1) if not (es := esleme[(dosya_id, sira)]).bagli),
                    okuma.islem, okuma.kismi, okuma.doviz)
        for dosya_id, gorunen, ozet, okuma in okunanlar))
