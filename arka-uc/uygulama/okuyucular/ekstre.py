"""
Ekstre okuyucu düzeni (T-12) — bütün banka okuyucularının ortak dili ve hangi dosyayı hangi okuyucunun okuyacağı.

- Her okuyucu tek bir belge düzenini bilir: `uygun_mu` o düzeni tanır, `oku` belgeden ekstreleri çıkarır (bir dosyada
  birden çok hesap ya da gün olabilir). Okuyucunun adı ve sürümü sonuçla birlikte saklanır ("hangi kural okudu?").
- Her değerin belgedeki yeri (`Kaynak`: satır, sütun) tutulur: ekranda "bu kapanış nereden geldi?" gösterilebilsin.
- Okuma zorunlu alanlardan birini (IBAN, tarih, para birimi, kapanış) çıkaramazsa ya da bir hareketin tutarı okunamazsa
  belge OKUNAMADI olur (OkumaHatasi); hiçbir değer tahminle doldurulmaz, hareket sessizce atlanmaz.
- Belgenin kendi içinde tutarlı olup olmadığı (açılış + hareketler = kapanış…) burada değil, doğrulamada (T-13) bakılır.
- Hiçbir okuyucu tanımazsa `okuyucu_yok`: bilinmeyen biçim de OKUNAMADI'dır, insana düşer.
- Çok hesaplı belgede hesap başına kısmi sonuç (T-122): bir hesabın satırı okunamayınca belgenin tamamı düşmez; okuyucu
  `OkumaSonucu(ekstreler, kismi)` döndürür — okunabilen hesaplar ekstre olur, okunamayan hesap `KismiHata` ile (hangi hesap, hangi
  satır, neden) günün uyarısına gider (mutabakat/kapsam.py "hesap_okunamadi"). Liste döndüren okuyucular değişmez; `sonuclastir` iki
  biçimi tek biçime getirir. Hiç ekstre okunamadıysa eskisi gibi OkumaHatasi (belge OKUNAMADI, nedenler birleşik). 🔴 Gerçek Akbank
  belgesi (T-53, T-117): 7 hesaplık PDF'te bir hücre okunamayınca 7 hesap birden OKUNAMADI oluyordu.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from collections.abc import Sequence
from typing import Protocol

from ..para import duz_yaz
from ..takvim import hafta_sonu_mu
from .tablo import OkumaHatasi


@dataclass(frozen=True)
class Kaynak:
    """Değerin belgedeki yeri; satır ve sütun 1'den başlar."""

    satir: int
    sutun: int

    def yazi(self) -> str:
        return f"satır {self.satir}, sütun {self.sutun}"


@dataclass(frozen=True)
class Hareket:
    sira: int
    islem_tarihi: date | None
    valor_tarihi: date | None
    aciklama: str
    referans: str
    tutar: Decimal  # işaretli: + giriş (alacak), − çıkış (borç)
    bakiye: Decimal | None
    kaynak: Kaynak


@dataclass(frozen=True)
class Ekstre:
    okuyucu: str  # "ad/sürüm"
    banka: str
    iban: str
    tarih: date
    para_birimi: str
    acilis: Decimal | None  # belgede yoksa None (süreklilik doğrulanamaz)
    kapanis: Decimal
    hareketler: tuple[Hareket, ...]
    banka_borc_toplami: Decimal | None  # bankanın belgeye kendi yazdığı toplamlar (varsa)
    banka_alacak_toplami: Decimal | None
    kaynaklar: dict[str, Kaynak] = field(default_factory=dict)  # iban, tarih, para_birimi, acilis, kapanis, …
    # Belge hesabı IBAN'la değil bankanın kendi kimliğiyle yazıyorsa (QNB/HSBC MT940 ":25:9999-99999/81518844", maskeli IBAN):
    # `iban` boş kalır, kimlik burada durur; hesaba bağlama eslesme.py'de (T-48). IBAN'lı belgede boştur.
    hesap_no: str = ""
    # Okuyucu belgenin bankasını biliyorsa (Citi: IBAN'ın yalnız son 2 hanesi görünür) hesap adayları bu bankayla daraltılır:
    # hesap listesindeki banka kodu ya da adında geçen ipucu ("CITI"). Boşsa bütün bankalar aday.
    banka_kodu: str = ""
    # Dönem ekstresi (ay sonu: "01.06.2026 - 30.06.2026", T-115): `tarih` dönemin son (iş) günü, burada dönemin başı — süreklilik
    # dönem başından önceki güne göre denetlenir (dogrulama.py, hazirlik.onceki_kapanis). Tek günlük ekstrede None.
    donem_basi: date | None = None
    # Hareketsiz, bakiyesiz belge (T-118; Garanti döviz "hareket olmadığından bakiye yazmıyor"): okuyucu bakiyeyi bilmez — "hareketsiz_belge"
    # ile yer tutucu 0 döner; günün okuması (hazirlik.hareketsiz_bakiye) önceki günün kapanışını ("onceki_gun", tarihi yanında) ya da 0'ı
    # ("sifir") koyar (Tuğçe 02.10: "ilgili gün için mutlaka bakiye var: ya geçmiş günün aynısı ya da 0"). Çözülmemiş belge doğrulamada
    # OKUNAMADI: yer tutucu asla gerçek bakiye sanılmaz. "belge": bakiye belgeden okundu (olağan).
    bakiye_kaynagi: str = "belge"
    bakiye_kaynagi_tarihi: date | None = None
    # Bakiyenin anı — anlık günlük belgede (Yapı Kredi günlük cetveli, "22/09/2026 tarih 08:00 itibari ile"; 04.10.2026) bakiye belgenin ANINA
    # ait, hareketler bir önceki günlük gönderimden beri. "gun_basi": an, belgenin gününde iş başlamadan önce (sabah gönderimi); "gun_ici":
    # günün içinde (13:45, 16:46); "": anlık belge değil (gün / dönem ekstresi) ya da anı bilinmiyor. Yüklendiği önceki güne çekilmesi:
    # hazirlik.gune_cek kural 3. (Kapanış görüntüsünün `anlik`ı — mutabakat/kapanislar.py — başka şeydir.)
    bakiye_ani: str = ""
    # Anın zamanı (gün ve saat; bakiye_ani doluysa dolu): karşılaştırmada "bakiye saat 16:46 itibarıyla" notu için (P1, 01.11.2026).
    # Güne çekme (hazirlik.gune_cek) tarihi değiştirir, bu alanı değiştirmez: anın günü ile ekstrenin günü karşılaştırılarak "kendi gününde
    # karşılaştırılan gün içi cetveli" (not gerekir) ile "hafta sonu cetveli önceki iş gününe çekildi" (not gerekmez) ayrılır.
    bakiye_ani_zamani: datetime | None = None


def gun_ici_saati(e: Ekstre) -> str | None:
    """Ekstre, gününün SONUNDAN ÖNCEKİ bir anın bakiyesini taşıyorsa o saat ("16:46"); yoksa None. P1 (inceleme 31.10, Mehmet 01.11.2026):
    Yapı Kredi'nin gün içi cetveli kendi gününün klasöründeyse karşılaştırılır (Tuğçe 01.11: gelen ekstre yeter) ama OK sessiz olmaz —
    sonraki hareketler ekstrede değildir. Anı belgenin gününden başka bir güne çekilmiş cetvel (Pazar 16:46 → Cuma) günün sonundan
    sonradır: None. Sabah cetveli (gun_basi) buraya gelmez: kendi gününde kapanış sayılmaz (hazirlik.gune_cek kural 5)."""
    if e.bakiye_ani != "gun_ici" or e.bakiye_ani_zamani is None or e.bakiye_ani_zamani.date() != e.tarih:
        return None
    return e.bakiye_ani_zamani.strftime("%H:%M")


@dataclass(frozen=True)
class KismiHata:
    """Çok hesaplı belgede okunamayan BİR hesap (T-122): ötekiler ekstre olarak girer, bu hesap dosya uyarısıyla insana düşer.
    `hesap`: IBAN ya da bankanın hesap no'su (ikisi de okunamadıysa "#sıra"); ekranda ve raporda kısaltılır (kapsam.hesap_kisalt).
    `satir`: hatanın belgedeki satırı (OCR satırı), bilinmiyorsa None. `kod`: okuma hatasının kodu (OkumaHatasi.kod, iki dilde başlığı
    aciklama_uyari.OKUMA_HATASI'nda); `neden`: okuyucunun Türkçe cümlesi."""

    hesap: str
    satir: int | None
    kod: str
    neden: str


@dataclass(frozen=True)
class OkumaSonucu:
    """Bir okuyucunun dönüşü (T-122): okunan ekstreler + okunamayan hesaplar. Liste döndüren okuyucunun dönüşünü `sonuclastir` bu
    biçime getirir; günün okuması (mutabakat/hazirlik.dosyayi_oku) yalnız bu biçimi görür."""

    ekstreler: tuple[Ekstre, ...]
    kismi: tuple[KismiHata, ...] = ()


def sonuclastir(okuyucu_adi: str, donus: Sequence[Ekstre] | OkumaSonucu) -> OkumaSonucu:
    """Okuyucunun dönüşünü tek biçime getirir. Hiç ekstre yoksa OkumaHatasi: kısmi hatalar varsa belgenin hepsi okunamamıştır —
    tek hesapta onun kodu ve cümlesi olduğu gibi (tek hesaplı belgede T-122 öncesiyle aynı hata), birden çok hesapta nedenler
    birleşik, kod hepsinde aynıysa o, değilse "deger". Ekstresiz ve hatasız dönüş de açık hatadır (boş liste sessizce geçmez)."""
    sonuc = donus if isinstance(donus, OkumaSonucu) else OkumaSonucu(tuple(donus))
    if sonuc.ekstreler:
        return sonuc
    if not sonuc.kismi:
        raise OkumaHatasi("deger", f"{okuyucu_adi} belgede ekstre bulamadı")
    if len(sonuc.kismi) == 1:
        [tek] = sonuc.kismi
        raise OkumaHatasi(tek.kod, tek.neden, tek.satir)
    kodlar = {k.kod for k in sonuc.kismi}
    nedenler = "; ".join(f"{k.hesap}: {k.neden}" for k in sonuc.kismi)
    raise OkumaHatasi(kodlar.pop() if len(kodlar) == 1 else "deger", f"belgedeki {len(sonuc.kismi)} hesabın hiçbiri okunamadı — {nedenler}")


def yalniz_ekstreler(sonuc: OkumaSonucu) -> list[Ekstre]:
    """Katı biçim: kısmi okunan belge de OKUNAMADI. Bu yolu kullanan yer (eski `oku` çağrıları) okunamayan hesabı sessizce kaybetmez."""
    if sonuc.kismi:
        nedenler = "; ".join(f"{k.hesap}: {k.neden}" for k in sonuc.kismi)
        toplam = len(sonuc.ekstreler) + len(sonuc.kismi)
        raise OkumaHatasi(sonuc.kismi[0].kod, f"belgedeki {toplam} hesabın {len(sonuc.kismi)} tanesi okunamadı — {nedenler}")
    return list(sonuc.ekstreler)


def donem_gunu(bas: date, son: date) -> date | None:
    """Dönemli ekstrenin ait olduğu gün: aynı gün → o gün; ertesi güne uzanan → başladığı gün (bankanın günü sabah bitiyor); hafta
    sonuna uzanan dönem (Cuma 07.08 - Pazar 09.08: Ziraat, T-52) → başladığı gün, çünkü aradaki günler iş günü değildir. Başka çok
    günlü dönem → None (hangi güne ait olduğu tahmin edilmez; resmî tatil köprüsü de bilinmez, insana düşer)."""
    if son < bas:
        return None
    if son == bas or son == bas + timedelta(days=1):
        return bas
    if all(hafta_sonu_mu(bas + timedelta(days=k)) for k in range(1, (son - bas).days + 1)):
        return bas
    return None


def donem_cozumu(bas: date, son: date) -> tuple[date, date | None]:
    """Dönemli ekstrenin (günü, dönem başı) çifti. Tek günlük, ertesi sabaha ya da hafta sonuna uzanan dönem → (başladığı gün, None)
    (donem_gunu). Başka çok günlü dönem → ay sonu ekstresi sayılır (🔴 T-115, 02.10.2026: Tuğçe'nin ay sonu klasörlerinde Ziraat, QNB,
    Garanti ve İş Bankası bütün ayı kapsayan ekstre gönderiyor; eskiden hepsi "hangi güne ait olduğu tahmin edilmez" diye OKUNAMADI
    oluyordu): kapanış dönemin son günündeki bakiyedir, ekstre dönemin SON gününe yazılır — hafta sonuna denk gelse de (31.05.2026
    Pazar: Tuğçe'nin ay sonu kuralı "ay sonum o gündür", T-105) — ve dönem başı döner: süreklilik dönem başından önceki güne göre.
    Geriye giden dönem OKUNAMADI."""
    if son < bas:
        raise OkumaHatasi("tarih", f"dönem sonu başından önce ({bas.isoformat()} - {son.isoformat()})")
    gun = donem_gunu(bas, son)
    if gun is not None:
        return gun, None
    return son, bas


def bakiye_zincirini_denetle(hareketler: list[Hareket], acilis: Decimal | None = None) -> None:
    """İşlem sonrası bakiye sütunu olan tablolarda (İş Bankası, Garanti, Yapı Kredi) her satırın bakiyesi = bir öncekinin bakiyesi +
    tutarı olmalı; tutmazsa OKUNAMADI (satır söylenir): sırası bozuk ya da satırı eksik tablo tahminle okunmaz. Açılış bu sütundan
    türetiliyorsa zincir kopuksa açılış da güvenilmezdir; belge açılışı yazıyorsa (`acilis`) zincir ondan başlar."""
    onceki = acilis
    for h in hareketler:
        if h.bakiye is None:
            raise OkumaHatasi("tutar", f"{h.kaynak.satir}. satırdaki hareketin bakiyesi boş", h.kaynak.satir)
        if onceki is not None and onceki + h.tutar != h.bakiye:
            raise OkumaHatasi("deger", f"{h.kaynak.satir}. satırda bakiye zinciri tutmuyor: {duz_yaz(onceki)} + {duz_yaz(h.tutar)} ≠ "
                                       f"{duz_yaz(h.bakiye)} (tablo sırası bozuk ya da satır eksik)", h.kaynak.satir)
        onceki = h.bakiye


def donem_sonrasi_kapanis(anlik: Decimal, hareketler: Sequence[Hareket], belge_ani: datetime | None,
                          donem_bitisi: datetime | None) -> Hareket | None:
    """Belgenin yazdığı bakiye belgenin DÜZENLENDİĞİ anın bakiyesiyse (İş Bankası "Mevcut Bakiye") ve belge dönem bittikten SONRA
    düzenlendiyse, dönemden sonraki hareketler de o bakiyeye girmiştir: dönemin kapanışı en yeni hareketin bakiyesidir — o hareket
    döner (çağıran kapanışı ve yerini ondan alır). Öteki durumlarda None, kapanış belgenin yazdığı bakiyedir: dönem içinde
    düzenlenmiş belgede ayrışma açıklanamaz, doğrulama "açılış + hareketler = kapanış" tutmaz, belge insana düşer.
    🔴 Gerçek İş Bankası özeti (04.03.2026, dönem 04.03 08:00 – 05.03 07:59, belge 05.03'te dönemden sonra düzenlenmiş): Mevcut Bakiye
    son hareketin bakiyesinden farklıydı, belge "kendi içinde tutmuyor" diye OKUNAMADI oluyor, ertesi gün de süreklilik düşüyordu; ertesi
    günün açılışı son hareketin bakiyesine eşitti (45 gerçek özetin 1'i)."""
    if not hareketler or belge_ani is None or donem_bitisi is None or belge_ani <= donem_bitisi:
        return None
    son = hareketler[-1]
    return son if son.bakiye is not None and son.bakiye != anlik else None


class EkstreOkuyucu(Protocol):
    """Tablo okuyucusu. `oku` ekstre listesi döndürür; çok hesaplı okuyucu hesap başına kısmi sonuç verebilir (OkumaSonucu, T-122) —
    `sonuclastir` ikisini de kabul eder."""

    ad: str
    surum: int

    def uygun_mu(self, satirlar: list[list[object]]) -> bool: ...

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre] | OkumaSonucu: ...


def okuyucular() -> tuple[EkstreOkuyucu, ...]:
    """Bilinen ekstre okuyucuları (tanıma ve okuma aynı listeyi kullanır)."""
    from .denizbank_cevap import DENIZBANK_CEVAP  # döngüsel içe aktarma olmasın diye burada
    from .etiketli import ETIKETLI
    from .garanti import GARANTI
    from .isbankasi import ISBANKASI
    from .isbankasi_metin import ISBANKASI_METIN
    from .ziraat_excel import ZIRAAT_EXCEL

    # bankaya özel okuyucular önce; ortak etiketli düzen sonra. E-posta cevabı belgesi (eposta_cevabi.py) en önde: yalnız kendi işaretli
    # belgesini tanır, o belgeyi de başka okuyucu sahiplenmez
    return (DENIZBANK_CEVAP, ISBANKASI, ISBANKASI_METIN, GARANTI, ZIRAAT_EXCEL, ETIKETLI)


def okuma_sonucu(icerik: bytes, bicim: str) -> OkumaSonucu:
    """Dosyadaki ekstreler ve (çok hesaplı belgede) okunamayan hesaplar (T-122). Hiçbir okuyucu tanımazsa ya da hiçbir hesap
    okunamazsa OkumaHatasi (belge OKUNAMADI). Günün okuması bu yoldan geçer (mutabakat/hazirlik.dosyayi_oku)."""
    from .tablo import satirlari_oku, sayfalari_oku

    if bicim == "mt940":  # düz metin SWIFT biçimi: tablo değil, kendi okuyucusu (T-22)
        from .mt940 import oku as mt940_oku

        return sonuclastir("mt940", mt940_oku(icerik))
    if bicim == "pdf":  # metinli ya da görüntü PDF: kendi okuyucu listeleri (T-34e, T-53)
        from .pdf import okuma_sonucu as pdf_okuma_sonucu

        return pdf_okuma_sonucu(icerik)
    if bicim not in ("xlsx", "xls", "csv", "txt"):  # xls: İş Bankası hesap özeti (T-34c)
        raise OkumaHatasi("okuyucu_yok", f"{bicim} biçimi için ekstre okuyucusu henüz yok")
    satirlar = satirlari_oku(icerik, bicim)
    for okuyucu in okuyucular():
        if okuyucu.uygun_mu(satirlar):
            if getattr(okuyucu, "cok_sayfali", False) and bicim == "xlsx":
                return _sayfa_sayfa_oku(okuyucu, [satirlar, *sayfalari_oku(icerik, bicim)[1:]])
            return sonuclastir(okuyucu.ad, okuyucu.oku(satirlar))
    raise OkumaHatasi("okuyucu_yok", "belge düzeni tanınmadı (bilinen bir banka ekstresi değil)")


def _sayfa_sayfa_oku(okuyucu: EkstreOkuyucu, sayfalar: list[list[list[object]]]) -> OkumaSonucu:
    """T-151 — her sayfası bir hesap olan Excel (İş Bankası "HESAP ÖZETİ", 28.02.2026: iki sayfa, iki hesap): okuyucunun tanıdığı
    her sayfa okunur; okuyucunun kendi sayfası gibi görünmeyen sayfa (not, özet; `sayfa_benziyor_mu`, yoksa `uygun_mu`) atlanır.
    Kendi sayfası gibi görünüp okunamayan sayfa öteki sayfaları düşürmez: o hesap "#sayfa" adıyla okunamayan hesaplara yazılır
    (T-122 kısmi sonuç; dosya uyarısıyla insana düşer) — sessizce atlanmaz. Hiçbir sayfa okunamazsa belge OKUNAMADI."""
    ekstreler: list[Ekstre] = []
    kismi: list[KismiHata] = []
    benziyor_mu = getattr(okuyucu, "sayfa_benziyor_mu", okuyucu.uygun_mu)
    for sira, sayfa in enumerate(sayfalar, start=1):
        if sira > 1 and not benziyor_mu(sayfa):
            continue
        try:
            sonuc = sonuclastir(okuyucu.ad, okuyucu.oku(sayfa))
        except OkumaHatasi as hata:
            kismi.append(KismiHata(f"#{sira}", hata.satir, hata.kod, f"{sira}. sayfa: {hata}"))
            continue
        ekstreler += sonuc.ekstreler
        kismi += sonuc.kismi
    return sonuclastir(okuyucu.ad, OkumaSonucu(tuple(ekstreler), tuple(kismi)))


def oku(icerik: bytes, bicim: str) -> list[Ekstre]:
    """Dosyadaki ekstreler, katı biçimde: bir hesabı bile okunamayan belge OKUNAMADI (T-122 öncesi sözleşme; okunamayan hesap bu yolda
    sessizce kaybolmaz). Günün okuması kısmi sonucu taşıyan `okuma_sonucu`yu kullanır."""
    return yalniz_ekstreler(okuma_sonucu(icerik, bicim))
