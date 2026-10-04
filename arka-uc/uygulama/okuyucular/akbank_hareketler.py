"""
Akbank "HESAP HAREKETLERİ" dökümü PDF okuyucusu (T-121) — hesap başına METİNLİ dönem dökümü (AkbankMevduatEkstre.pdf; gerçek örnek
26.05.2026 klasöründe, dönem 01.05 - 01.06.2026; depoda değil). Akbank'ın günlük "Ticari Mevduat Hesap Özeti" PDF'i (akbank.py) kodlu
yazı tipiyle görüntüden okunur; bu belge metinlidir ve başka düzendedir: satır başına YÜRÜYEN BAKİYE, borç/alacak yönü B/A sütununda.
🔴 T-117 envanteri (02.10.2026): okuyucusu yoktu, 26.05 klasöründeki belge "bilinmiyor" kalıyordu; dönem sonu bakiyesi 01.06'nın
olduğu için güne çekme kuralı (hazirlik.gune_cek kural 1) hareketleri düşerek 26.05 kapanışını çıkarır — bunun için hareketlerin
tarihli ve eksiksiz okunması şart. Bu okuyucu yalnız doğru Ekstre üretir; güne çekme ayrı katmandadır.

Satırlar (pdf_metin duzen=True; düz akışta sütunlar birbirine yapışıyor):
  "HESAP HAREKETLERİ" · "Düzenleyen Şube : ### - … IBAN : TR…" · "Hesap Şube : … Ad Soyad : <şirket>" · "Hesap No : ##### Tarih Aralığı :
  01.05.2026 - 01.06.2026" (🔴 yazı tipi yüzünden "Aralõğõ" çıkabilir — ı yerine õ; õ burada ı sayılır) · "Döviz : ### - TL" · başlık
  "TARİH SAAT VALÖR FİŞ NO MEBLAĞ BAKİYE B/A AÇIKLAMA" (AÇIKLAMA sayfa kenarında "AÇI" diye kesilebilir) · hareket satırları · altbilgi
  "AKBANK T.A.Ş. / Sabancı Center … / MERSİS No … / www.akbank.com". Çok sayfalı belgede üst bilgi ve başlık her sayfada yinelenir, atlanır.
- Hareket satırı: "gg.aa.yyyy SS:DD gg.aa.yyyy <fiş no> <MEBLAĞ> <BAKİYE> <B|A> <açıklama>". MEBLAĞ işaretsiz Türkçe yazım (1.234,56); yön
  B/A'dan: B = borç (çıkış, −), A = alacak (giriş, +). BAKİYE o hareketten SONRAKİ yürüyen bakiye, eksi olabilir. İşaretli MEBLAĞ, İngilizce
  yazım ya da B/A'sız satır tanınmaz → OKUNAMADI (tahmin yok). Fiş no referansa yazılır.
- Açıklama devam satırları (yalnız AÇIKLAMA sütununda yazı: tarihle başlamaz, tutar çifti taşımaz) bir önceki hareketin açıklamasına eklenir.
  Tarihle başlayan ama hareket olmayan satır ve tutar çifti taşıyan tarihsiz satır (toplam gibi) OKUNAMADI.
- Satırlar belgede EN YENİDEN ESKİYE gelebilir (gerçek belge: 25.05 14:11 üstte, 25.05 11:45 altta): tarih + saatle eskiden yeniye
  sıralanır; aynı dakikadaki satırların sırası yürüyen bakiyeyle çözülür (belge sırası ya da tersi; ikisi de zinciri tutturmazsa OKUNAMADI).
  İç tutarlılık: her satırda önceki bakiye ± tutar = bakiye (ekstre.bakiye_zincirini_denetle); tutmazsa OkumaHatasi("deger").
- Kapanış = en geç hareketin bakiyesi; açılış = en erken hareketin bakiyesi − tutarı (yürüyen bakiyeden türetme). Hareket yoksa belge bakiye
  yazmaz → T-118 yer tutucusu (bakiye_kaynagi "hareketsiz_belge", kapanış 0,00, açılış yok): bakiye günün okumasında aynı hesabın önceki
  kapanışından, o da yoksa 0 (hazirlik.hareketsiz_bakiye); çözülemezse doğrulamada OKUNAMADI, 0 asla gerçek bakiye sanılmaz.
  🔴 Tuğçe 03.10: "hareket yoksa geçmiş günün bakiyesi gelmeli zaten, mutlaka rakam geliyor" — eskiden OkumaHatasi("bakiye_yok") idi,
  hareketsiz ayda hesap "ekstre yok" görünürdü.
- Para birimi "Döviz : ### - TL" (TL → TRY). Hesap kimliği IBAN (açık, sağlamalı). Birden çok farklı IBAN ya da döviz → OKUNAMADI (çok hesaplı
  döküm görülmedi; görülürse ayrı iş). Tarih: dönem ortak kuralı (ekstre.donem_cozumu): ay boyu dönem son güne, dönem başı ekstrede. Hareket
  tarihi dönem dışındaysa OKUNAMADI. Kaynak: satır = sayfadaki satır, sütun = sayfa. Banka ipucu AKBANK. Bankanın toplamları belgede yok.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date
from decimal import Decimal

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu
from .pdf_metin import Satir, duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "akbank_hareketler_pdf", 1
BANKA, BANKA_KODU = "Akbank", "AKBANK"  # BANKA görüntüden okunan günlük özetle (akbank.py) aynı: iki belge aynı bankanın
_BASLIK = "hesap hareketleri"
_TARIH_YAZIMI = r"\d{2}\.\d{2}\.\d{4}"
_TUTAR_YAZIMI = r"\d+(?:\.\d{3})*,\d{2}"  # Türkçe yazım; gruplamayı para.tutar_coz("tr") denetler
# Düz yazı (_duz) üzerinde aranan etiketler
_TABLO_BASLIGI = re.compile(r"^tarih\s+saat\s+valor\s+fis\s*no\s+meblag\s+bakiye\s+b/a\b")
_PARA_BIRIMI = re.compile(r"^doviz\s*:\s*(?:\d+\s*-\s*)?([a-z]{2,3})\b")
_DONEM = re.compile(rf"\btarih aral\S*\s*:\s*({_TARIH_YAZIMI})\s*-\s*({_TARIH_YAZIMI})")
# Tablo bölgesinde hareket olmayan bilinen satırlar: her sayfada yinelenen üst bilgi, tablo başlığı, sayfa numarası, altbilgi
_GURULTU = re.compile(r"^(?:hesap hareketleri$|duzenleyen sube\s*:|hesap sube\s*:|hesap no\s*:|doviz\s*:|tarih\s+saat\s+valor\b|sayfa\b"
                      r"|\d+\s*/\s*\d+$|akbank t\.a\.s|sabanci center|mersis no|www\.akbank)")
# Ham metin üzerinde: tarih saat valör fiş-no meblağ bakiye B/A [açıklama]
_IBAN = re.compile(r"\bIBAN\s*:\s*([A-Z]{2}\d{2}[\d ]*\d)")
_HAREKET = re.compile(rf"^({_TARIH_YAZIMI})\s+(\d{{2}}):(\d{{2}})(?::(\d{{2}}))?\s+({_TARIH_YAZIMI})\s+(\S+)\s+({_TUTAR_YAZIMI})\s+(-?{_TUTAR_YAZIMI})"
                      r"\s+([BA])(?:\s+(.*))?$")
_TARIH_BASI = re.compile(_TARIH_YAZIMI)
_TUTAR_CIFTI = re.compile(rf"-?{_TUTAR_YAZIMI}\s+-?{_TUTAR_YAZIMI}(?:\s|$)")
_HAREKET_BEKLENTISI = "hareket satırı 'gg.aa.yyyy SS:DD gg.aa.yyyy fiş no meblağ bakiye B/A açıklama' beklenir (tutar Türkçe yazımla, MEBLAĞ işaretsiz)"


def _duz(yazi: str) -> str:
    """Etiket karşılaştırma yazımı: õ → ı (yazı tipi bozulması, bkz. dosya başı), sonra ortak düzleştirme (ı → i)."""
    return duz_yazi(yazi.replace("õ", "ı").replace("Õ", "I"))


def _tarih(yazi: str) -> date:
    g, a, y = yazi.split(".")
    try:
        return date(int(y), int(a), int(g))
    except ValueError:
        raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 25.05.2026)") from None


def _tutar(yazi: str) -> Decimal:
    try:
        return para.tutar_coz(yazi, "tr")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}' (Türkçe yazım beklenir: 1.234,56)") from None


def _kaynak(s: Satir) -> Kaynak:
    return Kaynak(s.no, s.sayfa)


def _tek_deger(adaylar: list[tuple[Satir, str]], ad: str) -> tuple[Satir, str]:
    """Üst bilgi her sayfada yinelenir: aynı değer kaç kez geçse de birdir; farklı değerler çok hesaplı döküm demektir → OKUNAMADI."""
    farkli = {deger for _, deger in adaylar}
    if len(farkli) > 1:
        raise OkumaHatasi("deger", f"belgede birden çok {ad} var ({len(farkli)} farklı); çok hesaplı döküm bu okuyucuda okunmaz")
    return adaylar[0]


def _hareket(e: re.Match[str], s: Satir, bas: date, son: date) -> tuple[Hareket, tuple[int, int, int]]:
    """Eşleşen hareket satırı → (hareket, saat). Sıra numarası sonra (eskiden yeniye) verilir; tutar B/A ile işaretlenir."""
    try:
        islem, valor, meblag, bakiye = _tarih(e.group(1)), _tarih(e.group(5)), _tutar(e.group(7)), _tutar(e.group(8))
    except OkumaHatasi as hata:
        raise OkumaHatasi(hata.kod, f"sayfa {s.sayfa} satır {s.no}: {hata}") from None
    if not bas <= islem <= son:
        raise OkumaHatasi("tarih", f"sayfa {s.sayfa} satır {s.no}: hareketin tarihi {e.group(1)} belgenin dönemi "
                                   f"({bas:%d.%m.%Y} - {son:%d.%m.%Y}) dışında")
    tutar = -meblag if e.group(9) == "B" and meblag != 0 else meblag  # B = borç (çıkış); sıfırda "-0,00" üretilmez
    saat = (int(e.group(2)), int(e.group(3)), int(e.group(4) or 0))
    return Hareket(0, islem, valor, (e.group(10) or "").strip(), e.group(6), tutar, bakiye, _kaynak(s)), saat


def _eskiden_yeniye(belge: list[tuple[Hareket, tuple[int, int, int]]]) -> list[Hareket]:
    """Belge en yeniden eskiye olabilir: tarih + saatle eskiden yeniye sıralanır (kararlı). Aynı dakikadaki satırlar belge sırasıyla da
    tersiyle de denenir; yürüyen bakiye zincirini tutturan sıra alınır — ikisi de tutmazsa ilk denemenin hatası (OKUNAMADI). Zinciri tutturan iki
    farklı sıra aynı açılış ve kapanışı verir (bakiyeler satıra bağlı), sonuç belirsiz değildir. Sıra numarası yeni sıraya göre."""
    if not belge:
        return []

    def anahtar(k: int) -> tuple[date, tuple[int, int, int]]:
        return belge[k][0].islem_tarihi, belge[k][1]  # type: ignore[return-value]  # işlem tarihi hareket satırında zorunlu

    ilk_hata: OkumaHatasi | None = None
    for dizin in (sorted(range(len(belge)), key=anahtar), sorted(reversed(range(len(belge))), key=anahtar)):
        sirali = [replace(belge[k][0], sira=n) for n, k in enumerate(dizin, start=1)]
        try:
            bakiye_zincirini_denetle(sirali)
            return sirali
        except OkumaHatasi as hata:
            ilk_hata = ilk_hata or hata
    assert ilk_hata is not None
    raise ilk_hata


class AkbankHareketlerPdf:
    ad = AD
    surum = SURUM
    duzen = True  # sütunlar aynı satırda kalsın (düz akışta etiketler ve değerler ayrı satırlara düşüyor)

    def uygun_mu(self, satirlar: list[Satir]) -> bool:
        duzler = [_duz(s.metin) for s in satirlar[:40]]
        # Başlık + B/A'lı tablo başlığı: VakıfBank ve QNB'nin "Hesap Hareketleri" PDF'lerinde B/A sütunu yok; IBAN / dönem / döviz eksikse
        # oku() eksiği açıkça söyler ("belge türü tanınmadı" demez)
        return any(d.startswith(_BASLIK) for d in duzler) and any(_TABLO_BASLIGI.match(d) for d in duzler)

    def oku(self, satirlar: list[Satir]) -> list[Ekstre]:
        duzler = [_duz(s.metin) for s in satirlar]
        iban_yeri, hesap = self._iban(satirlar)
        pb_yeri, para_birimi = self._para_birimi(satirlar, duzler)
        donem_yeri, bas, son = self._donem(satirlar, duzler)
        tarih, donem_basi = donem_cozumu(bas, son)
        hareketler = self._hareketler(satirlar, duzler, bas, son)
        kaynaklar = {"iban": _kaynak(iban_yeri), "tarih": _kaynak(donem_yeri), "para_birimi": _kaynak(pb_yeri)}
        if not hareketler:
            # Bu düzen bakiyeyi yalnız hareket satırında yazar: yer tutucu (garanti_doviz ile aynı yol, T-118); bakiye günün okumasında konur
            return [Ekstre(okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=None,
                           kapanis=Decimal("0.00"), hareketler=(), banka_borc_toplami=None, banka_alacak_toplami=None, kaynaklar=kaynaklar,
                           banka_kodu=BANKA_KODU, donem_basi=donem_basi, bakiye_kaynagi="hareketsiz_belge")]
        ilk, son_hareket = hareketler[0], hareketler[-1]
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi,
            acilis=ilk.bakiye - ilk.tutar, kapanis=son_hareket.bakiye, hareketler=tuple(hareketler),  # type: ignore[operator, arg-type]
            banka_borc_toplami=None, banka_alacak_toplami=None,
            kaynaklar={**kaynaklar, "acilis": ilk.kaynak, "kapanis": son_hareket.kaynak},
            banka_kodu=BANKA_KODU, donem_basi=donem_basi,
        )]

    @staticmethod
    def _iban(satirlar: list[Satir]) -> tuple[Satir, str]:
        adaylar = [(s, e.group(1).replace(" ", "")) for s in satirlar if (e := _IBAN.search(s.metin))]
        if not adaylar:
            raise OkumaHatasi("deger", "'IBAN :' bulunamadı")
        yer, yazim = _tek_deger(adaylar, "IBAN")
        try:
            return yer, iban.dogrula(yazim)
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None

    @staticmethod
    def _para_birimi(satirlar: list[Satir], duzler: list[str]) -> tuple[Satir, str]:
        adaylar = [(s, e.group(1)) for s, d in zip(satirlar, duzler) if (e := _PARA_BIRIMI.match(d))]
        if not adaylar:
            raise OkumaHatasi("deger", "para birimi bulunamadı (beklenen 'Döviz : 999 - TL')")
        yer, yazim = _tek_deger(adaylar, "para birimi")
        try:
            return yer, para.para_birimi_kodu(yazim)
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None

    @staticmethod
    def _donem(satirlar: list[Satir], duzler: list[str]) -> tuple[Satir, date, date]:
        adaylar = [(s, f"{e.group(1)} - {e.group(2)}") for s, d in zip(satirlar, duzler) if (e := _DONEM.search(d))]
        if not adaylar:
            raise OkumaHatasi("tarih", "'Tarih Aralığı : gg.aa.yyyy - gg.aa.yyyy' bulunamadı (belgenin dönemi)")
        yer, yazim = _tek_deger(adaylar, "dönem")
        bas, son = (_tarih(p) for p in yazim.split(" - "))
        return yer, bas, son

    @staticmethod
    def _hareketler(satirlar: list[Satir], duzler: list[str], bas: date, son: date) -> list[Hareket]:
        """Tablo başlığından sonrası tablo bölgesi. Belge sırasıyla okunur (devam satırı bir önceki hareketin açıklamasına eklenir), sonra
        eskiden yeniye sıralanıp yürüyen bakiye zinciri denetlenir. Hareket olmayan ve gürültü de olmayan satır OKUNAMADI."""
        try:
            basi = next(i for i, d in enumerate(duzler) if _TABLO_BASLIGI.match(d))
        except StopIteration:
            raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı ('TARİH SAAT VALÖR FİŞ NO MEBLAĞ BAKİYE B/A AÇIKLAMA')") from None
        belge: list[tuple[Hareket, tuple[int, int, int]]] = []
        for s, duz in zip(satirlar[basi + 1:], duzler[basi + 1:]):
            metin = s.metin.strip()
            e = _HAREKET.match(metin)
            if e:
                belge.append(_hareket(e, s, bas, son))
                continue
            if _GURULTU.match(duz):
                continue
            if belge and not _TARIH_BASI.match(metin) and not _TUTAR_CIFTI.search(metin):  # açıklamanın devam satırı
                h, saat = belge[-1]
                belge[-1] = (replace(h, aciklama=f"{h.aciklama} {metin}".strip()), saat)
                continue
            raise OkumaHatasi("deger", f"sayfa {s.sayfa} satır {s.no} tanınmadı: '{metin[:40]}' ({_HAREKET_BEKLENTISI})")
        return _eskiden_yeniye(belge)


AKBANK_HAREKETLER = AkbankHareketlerPdf()
