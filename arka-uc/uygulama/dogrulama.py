"""
Ekstre doğrulaması (T-13) — okunan belgenin kendi içinde ve bir önceki belgeyle tutarlı olup olmadığı.

Üç denetim, birbirinden bağımsız kaynaklarla (aynı sayının iki kez okunması doğrulama sayılmaz):
1. hareketler        açılış + hareketler = kapanış (belgenin üç ayrı yerinden). Hareketsiz belgede açılış = kapanış.
2. süreklilik        önceki ekstrenin kapanışı = bu ekstrenin açılışı (iki ayrı belgeden) — YALNIZ önceki ekstre bir önceki İŞ
                     GÜNÜNÜNSE (takvim.aradaki_is_gunleri, T-38): Cuma → Pazartesi arada iş günü yok → denenir. Arada belgesiz iş
                     günü varsa (Perşembe → Pazartesi: Cuma) ZİNCİR KESİK: o günün hareketleri bilinmez, iki rakamın tutmaması belgenin
                     tutarsızlığı değildir → denetim yapılamaz (`sureklilik_zincir_kesik`: önceki tarih, eksik iş günü sayısı, ilk
                     eksik gün). Hafta sonu, tatil (liste) ve hafta sonuna düşen ay sonu günü (T-105) boşluk sayılmaz; listede olmayan
                     tatil zincir kesik görünür (liste düzeltilince düzelir). Tek kural (ürün sahibi onayı 04.10.2026): eski "4 takvim günü"
                     ve "bir belgesiz iş günü hoş görülür" (T-38) kuralları buna girdi, "çok eski" (`sureklilik_cok_eski`) artık
                     üretilmez — eski kayıtlarda cümlesi durur. 🔴 Eylül toplu koşusu (04.10): bir gün ekstre gelmeyince ya da gün
                     yüklenmeyince ertesi günün ekstresi "kendi içinde tutmuyor" diye OKUNAMADI görünüyordu (Akbank, Garanti TL, İş
                     Bankası, QNB, VakıfBank; günlerce).
                     Arada iş günü yok ama takvim günü varsa (hafta sonu, tatil, Cumartesi ay sonundan sonraki Pazar) ve açılış önceki
                     kapanışı TUTMUYORSA denetim yapılamaz (`sureklilik_hafta_sonu`: önceki tarih ve kapanış, bugünkü açılış, aradaki
                     fark — T-172, ürün sahibi onayı 05.10.2026): banka o günlerde de hareket işleyebilir, hareketleri bu belgede yoktur;
                     tutmazlık belgenin tutarsızlığı değildir. Tutuyorsa düz "tuttu" (not yok). Ardışık günlerde (Salı → Çarşamba,
                     Cuma → Cumartesi ay sonu) tutmazlık yine OKUNAMADI. 🔴 Yeni 7 gün denemesi (05.10): İş Bankası TL hafta sonu da
                     hareket görüyor; Cuma'nın son bakiyesi ≠ Pazartesi açılışı (26.06 → 29.06), 02.03'te iki hesap (28.02 Cumartesi ay
                     sonu dökümü → Pazar hareketi) "kendi içinde tutmuyor" diye OKUNAMADI görünüyordu.
                     Önceki ekstre başka para birimindeyse denenemez (sayıların eşitliği kanıt değildir — GPT S4).
3. banka toplamları  bankanın belgeye yazdığı borç/alacak toplamları = hareketlerin toplamları (varsa; zorunlu değil).

Sonuç: herhangi biri TUTMADIYSA belge OKUNAMADI (kendi içinde tutarsız; karşılaştırmaya giremez). Hiçbiri tutmazlık
göstermediyse ve 1 ile 2 tuttuysa DOĞRULANDI. Biri YAPILAMADIYSA (ilk gün, açılış yok…) DOĞRULANAMADI: yanlış
demek değildir; otomatik OK verilmez, insan bakar. Her denetim tutarlarıyla birlikte açıklanır (ekranda gösterilir).
İlk gün istisnası (T-65, ürün sahibi 28.09.2026): belge kendi içinde tuttuysa ve tek yapılamayan denetim süreklilikse — o da
yalnız "önceki ekstre sistemde yok" yüzündense — karşılaştırma motoru tutarları eşit hesabı notlu OK sayar
(`yalniz_ilk_gun`). Önceki günün kapanışı BELİRSİZSE (o gün için farklı kapanışlı birden çok belge, `OncekiBelirsiz`)
bu "ilk gün" değildir: süreklilik yine yapılamaz ama hesap DOĞRULANAMADI kalır; dünkü çatışma çözülünce düzelir.
Zincir kesik de aynı biçimde ayrılır (`yalniz_zincir_kesik`, 04.10.2026): belge kendi içinde tuttu ve tek eksik zincirin kesik olması —
motor tutarları eşit hesabı notlu OK sayar (not: zincir kesik …), değilse olağan FARK. Hafta sonu / tatil arası da öyle (`yalniz_hafta_sonu`,
T-172): not iki tutarı ve aradaki farkı söyler — hareketsiz gün kuralının (T-118) yer tutucu bakiyesinde değil (o bakiyenin tek denetimi
süreklilik; tutmazlık OKUNAMADI kalır). Kalan risk (bilerek): açılışı ilk hareketten türeten okuyucuda (İş Bankası, Garanti,
Denizbank, VakıfBank …) ilk hareketin yanlış okunması yalnız süreklilikle yakalanıyordu; böyle bir hata Pazartesi ya da bayram ertesi
not olur — kapanış düzeyinde sonuç yine doğrudur (üç kapanış eşitse OK, değilse FARK), not iki tutarı açıkça yazar. Vadeli
eşleştirme de (yatirim._belge_denetimi) böyle bir belgeye artık güvenir (T-172'den önce OKUNAMADI → "ekstre güvenilmez" idi).
Toplamlar iki bağımsız yoldan hesaplanır (para.topla).
Açıklama kod ve değerle tutulur; cümle aciklama.py'de iki dilde kurulur (Türkçesi `aciklama` alanında da durur).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .okuyucular.ekstre import Ekstre
from .aciklama import yaz
from .para import duz_yaz, topla
from .takvim import aradaki_is_gunleri


@dataclass(frozen=True)
class OncekiBelirsiz:
    """Aynı hesabın önceki en yeni gününde farklı kapanışlı birden çok belge var (mükerrer): hangisinin doğru olduğu tahmin edilmez.
    None'dan ("önceki ekstre hiç yok", ilk gün) ayrı tutulur: ilk gün istisnası (T-65) buna uygulanmaz."""

    tarih: date


# Önceki ekstre: (tarih, kapanış) ya da (tarih, kapanış, para birimi); para birimi verilmezse bugünküyle aynı sayılır (saf sınama).
# None: önceki ekstre sistemde yok (ilk gün). OncekiBelirsiz: önceki gün var ama kapanışı belirsiz.
OncekiEkstre = tuple[date, Decimal] | tuple[date, Decimal, str] | OncekiBelirsiz


@dataclass(frozen=True)
class Denetim:
    ad: str  # hareketler · sureklilik · banka_toplamlari
    durum: str  # tuttu · tutmadi · yapilamadi
    aciklama: str  # Türkçe cümle (aciklama.yaz ile kurulur)
    kod: str = ""  # açıklamanın kodu (aciklama.py); boşsa cümle olduğu gibi kullanılır (yalnız elle kurulan sınamada)
    degerler: dict[str, object] = field(default_factory=dict, hash=False)

    def metin(self, dil: str = "tr") -> str:
        return yaz(self.kod, self.degerler, dil) if self.kod else self.aciklama


@dataclass(frozen=True)
class Dogrulama:
    sonuc: str  # dogrulandi · dogrulanamadi · okunamadi
    denetimler: tuple[Denetim, ...]

    def sorunlular(self) -> list[Denetim]:
        """Tutmayan ya da yapılamayan denetimler. Bankanın toplamları zorunlu değildir: yalnız TUTMADIYSA sayılır."""
        return [d for d in self.denetimler if d.durum == "tutmadi" or (d.durum == "yapilamadi" and d.ad != "banka_toplamlari")]

    def ozet(self, dil: str = "tr") -> str:
        """Ekranda gösterilecek tek satır: sorunlu denetimlerin açıklamaları."""
        return "; ".join(d.metin(dil) for d in self.sorunlular())

    def ayrinti(self) -> list[dict[str, object]]:
        """Sorunlu denetimler kod ve değerleriyle (sonucun nedenine girer; her dilde yeniden kurulur)."""
        return [{"kod": d.kod, "degerler": d.degerler} for d in self.sorunlular() if d.kod]

    def _yalniz_sureklilik(self, kod: str) -> bool:
        """DOĞRULANAMADI'nın tek nedeni sürekliliğin `kod` yüzünden yapılamaması mı (belge kendi içinde tuttu)?"""
        sorunlular = self.sorunlular()
        return self.sonuc == "dogrulanamadi" and len(sorunlular) == 1 and sorunlular[0].ad == "sureklilik" and sorunlular[0].kod == kod

    def yalniz_ilk_gun(self) -> bool:
        """DOĞRULANAMADI'nın tek nedeni "önceki ekstre sistemde yok" mu? (belge kendi içinde tuttu; ilk gün istisnası, T-65).
        Açılışı olmayan belge, zinciri kesik ya da başka para birimindeki önceki ekstre, belirsiz önceki gün: hayır."""
        return self._yalniz_sureklilik("sureklilik_ilk_gun")

    def yalniz_zincir_kesik(self) -> bool:
        """DOĞRULANAMADI'nın tek nedeni zincirin kesik olması mı (önceki ekstre bir önceki iş gününün değil; belge kendi içinde tuttu —
        04.10.2026)? İlk gün, açılışı olmayan belge, başka para birimi, belirsiz önceki gün ya da ikinci bir sorun: hayır."""
        return self._yalniz_sureklilik("sureklilik_zincir_kesik")

    def yalniz_hafta_sonu(self) -> bool:
        """DOĞRULANAMADI'nın tek nedeni hafta sonu / tatil arasında açılışın önceki kapanışı tutmaması mı (arada iş günü yok, takvim günü
        var; belge kendi içinde tuttu — T-172, 05.10.2026)? Ardışık gün, zincir kesik, ilk gün ya da ikinci bir sorun: hayır."""
        return self._yalniz_sureklilik("sureklilik_hafta_sonu")


def _d(ad: str, durum: str, kod: str, **degerler: object) -> Denetim:
    return Denetim(ad, durum, yaz(kod, degerler, "tr"), kod, degerler)


def _hareketler(e: Ekstre) -> Denetim:
    if e.acilis is None:
        return _d("hareketler", "yapilamadi", "hareketler_acilis_yok")
    hesaplanan = topla([e.acilis, *(h.tutar for h in e.hareketler)])
    if hesaplanan == e.kapanis:
        kod = "hareketler_tuttu" if e.hareketler else "hareketler_tuttu_hareketsiz"
        return _d("hareketler", "tuttu", kod, acilis=duz_yaz(e.acilis), kapanis=duz_yaz(e.kapanis))
    return _d("hareketler", "tutmadi", "hareketler_tutmadi", hesaplanan=duz_yaz(hesaplanan), kapanis=duz_yaz(e.kapanis))


def _sureklilik(e: Ekstre, onceki: OncekiEkstre | None, tatiller: Iterable[date] = ()) -> Denetim:
    basi = e.donem_basi or e.tarih  # dönem ekstresi (ay sonu, T-115): açılış dönemin başındaki bakiye; boşluk dönem başına kadar sayılır
    if onceki is None:
        return _d("sureklilik", "yapilamadi", "sureklilik_ilk_gun")
    if isinstance(onceki, OncekiBelirsiz):  # dünün kapanışı belirsiz (mükerrer belge): ilk gün değil, tahmin de yok
        if not onceki.tarih < basi:
            raise ValueError("önceki ekstre bu ekstreden önceki bir güne ait olmalı")
        return _d("sureklilik", "yapilamadi", "sureklilik_onceki_belirsiz", onceki_tarih=onceki.tarih.isoformat())
    onceki_tarih, onceki_kapanis = onceki[0], onceki[1]
    onceki_para_birimi = onceki[2] if len(onceki) > 2 else e.para_birimi  # type: ignore[misc]
    if not onceki_tarih < basi:
        raise ValueError("önceki ekstre bu ekstreden önceki bir güne ait olmalı")
    eksikler = aradaki_is_gunleri(onceki_tarih, basi, tatiller)  # T-38: iş günü sayılır (hafta sonu, tatil, ay sonu Cumartesi değil)
    if eksikler:  # zincir kesik (04.10.2026): aradaki günün hareketleri bilinmez; açılış ≠ önceki kapanış belgenin tutarsızlığı değildir
        return _d("sureklilik", "yapilamadi", "sureklilik_zincir_kesik", onceki_tarih=onceki_tarih.isoformat(),
                  eksik_gun_sayisi=len(eksikler), ilk_eksik_gun=eksikler[0].isoformat())
    if onceki_para_birimi != e.para_birimi:  # GPT S4: USD 100 ile TRY 100 "sürekli" değildir
        return _d("sureklilik", "yapilamadi", "sureklilik_para_birimi", onceki_tarih=onceki_tarih.isoformat(),
                  onceki_para_birimi=onceki_para_birimi, para_birimi=e.para_birimi)
    if e.acilis is None:
        return _d("sureklilik", "yapilamadi", "sureklilik_acilis_yok")
    degerler = {"onceki_tarih": onceki_tarih.isoformat(), "onceki_kapanis": duz_yaz(onceki_kapanis)}
    if e.acilis == onceki_kapanis:
        return _d("sureklilik", "tuttu", "sureklilik_tuttu", **degerler)
    # T-172: arada takvim günü var, iş günü yok (yukarıda zincir kesik değil) — o günlerin hareketi olabilir. Hareketsiz gün kuralının
    # (T-118) yer tutucu bakiyesinde değil: o bakiyeyi yalnız süreklilik denetler (kural önceki kapanışı veritabanından, süreklilik
    # günün dosyalarından da alır; ikisi ayrışıyorsa belge tutarsızdır — T-172 ikinci tur incelemesi).
    if (basi - onceki_tarih).days > 1 and e.bakiye_kaynagi not in ("onceki_gun", "sifir"):
        return _d("sureklilik", "yapilamadi", "sureklilik_hafta_sonu", **degerler, acilis_tarihi=basi.isoformat(),
                  acilis=duz_yaz(e.acilis), aradaki_fark=duz_yaz(e.acilis - onceki_kapanis))
    return _d("sureklilik", "tutmadi", "sureklilik_tutmadi", **degerler, acilis=duz_yaz(e.acilis))


def _banka_toplamlari(e: Ekstre) -> Denetim:
    if e.banka_borc_toplami is None and e.banka_alacak_toplami is None:
        return _d("banka_toplamlari", "yapilamadi", "banka_toplamlari_yok")
    borc = topla([-h.tutar for h in e.hareketler if h.tutar < 0])
    alacak = topla([h.tutar for h in e.hareketler if h.tutar > 0])
    tutmayan = [{"taraf": taraf, "banka": duz_yaz(banka), "hareketler": duz_yaz(bizim)}
                for taraf, banka, bizim in (("borc", e.banka_borc_toplami, borc), ("alacak", e.banka_alacak_toplami, alacak))
                if banka is not None and banka != bizim]
    if tutmayan:
        return _d("banka_toplamlari", "tutmadi", "banka_toplamlari_tutmadi", tutmayanlar=tutmayan)
    return _d("banka_toplamlari", "tuttu", "banka_toplamlari_tuttu")


def dogrula(e: Ekstre, onceki: OncekiEkstre | None, tatiller: Iterable[date] = ()) -> Dogrulama:
    """Ekstreyi üç denetimden geçirir. `onceki`: aynı IBAN'ın bundan önceki en yeni ekstresinin (tarih, kapanış[, para birimi]);
    `tatiller`: resmî tatil günleri (süreklilikte boşluk sayılmaz)."""
    if e.bakiye_kaynagi == "hareketsiz_belge":  # T-118: yer tutucu bakiye çözülmedi — gerçek bakiye sanılmasın, belge insana düşer
        return Dogrulama("okunamadi", (_d("hareketler", "tutmadi", "hareketsiz_bakiye_cozulmedi"),))
    denetimler = (_hareketler(e), _sureklilik(e, onceki, tatiller), _banka_toplamlari(e))
    durum = {d.ad: d.durum for d in denetimler}
    if "tutmadi" in durum.values():
        sonuc = "okunamadi"
    elif durum["hareketler"] == "tuttu" and durum["sureklilik"] == "tuttu":
        sonuc = "dogrulandi"
    else:
        sonuc = "dogrulanamadi"
    return Dogrulama(sonuc, denetimler)
