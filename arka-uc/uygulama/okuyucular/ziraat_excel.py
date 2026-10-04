"""
Ziraat Bankası "Müşteri Vadesiz Mevduat Ekstresi" Excel okuyucusu (T-52) — bankanın e-postası taranmış PDF'in YANINDA küçük bir .xlsx de
taşır (Tuğçe'nin 5 günlük setinde 06–07.08). Excel metin katmanı kesindir: görüntüden okumaya (ziraat.py) gerek kalmaz; ikisi de gelirse
ikisi de okunur, aynı hesap-gün için iki belge olur (çelişirse ekranda çatışma görünür, aynıysa sorun yok).

Düzen (satır = "Etiket | Değer"): "MÜŞTERİ VADESİZ MEVDUAT EKSTRESİ", "Kişisel Bilgiler", "Ad/Soyad - Unvan", "Şube Adı", "IBAN" (ortası
maskeli: TR…****… → hesap kimliği, T-48 deseni + banka ipucu ZIRAAT), "Müşteri/Hesap No", "Dönem" ("06.08.2026-06.08.2026"),
"Döviz Cinsi" ("TRY"), "Adres"; sonra "İşlemler", başlık "Tarih · Fiş No · Tutar · Bakiye · Açıklama", "Devir Bakiye" satırı (açılış =
bakiye hücresi), hareket satırları (🔴 gerçek hareketli örnek yok: sütun sırası başlıktan; zincir denetlenir), dipnot.
- Dönem kuralı ortak (ekstre.donem_cozumu): aynı gün / ertesi gün / hafta sonuna uzanan → başladığı gün; ay boyu dönem → dönemin son
  günü, dönem başı ekstrede durur (T-115; eskiden OKUNAMADI).
- Kapanış = son hareketin bakiyesi, hareketsizse Devir Bakiye. Sayı hücreleri Excel'in ham yazımından kesin (tablo.HamSayi); metin
  tutarlar Türkçe yazım. Bankanın toplamları yok. Banka bu dosyayı openpyxl'in açamadığı sade bir SpreadsheetML olarak yazar:
  tablo.py'nin yalın xlsx okuyucusu devreye girer.
"""

from __future__ import annotations

import re
from datetime import date

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu
from .tablo import OkumaHatasi, bos_mu, etiket_yazimi, metin, tarih_hucresi, tutar_hucresi

AD, SURUM = "ziraat_excel", 1
BANKA, BANKA_KODU = "Ziraat Bankası", "ZIRAAT"
_BASLIK = etiket_yazimi("MÜŞTERİ VADESİZ MEVDUAT EKSTRESİ")
_ETIKETLER = {etiket_yazimi(ad): alan for ad, alan in {"IBAN": "iban", "Dönem": "donem", "Dönemi": "donem", "Döviz Cinsi": "para_birimi"}.items()}
_KOLONLAR = {etiket_yazimi(ad): alan for ad, alan in {"Tarih": "tarih", "Fiş No": "fis", "Tutar": "tutar", "Bakiye": "bakiye", "Açıklama": "aciklama"}.items()}
_DEVIR = etiket_yazimi("Devir Bakiye")
_TARIH = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")


def _dolu(satir: list[object]) -> list[tuple[int, object]]:
    return [(k, h) for k, h in enumerate(satir) if not bos_mu(h)]


def _etiketler(satirlar: list[list[object]]) -> dict[str, tuple[Kaynak, object]]:
    sonuc: dict[str, tuple[Kaynak, object]] = {}
    for i, satir in enumerate(satirlar[:60]):
        dolu = _dolu(satir)
        if len(dolu) >= 2:
            alan = _ETIKETLER.get(etiket_yazimi(metin(dolu[0][1])))
            if alan and alan not in sonuc:
                sonuc[alan] = (Kaynak(i + 1, dolu[1][0] + 1), dolu[1][1])
    return sonuc


def _tarih(yazi: str) -> date:
    e = _TARIH.search(yazi)
    if not e:
        raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:20]}' (beklenen 06.08.2026)")
    try:
        return date(int(e.group(3)), int(e.group(2)), int(e.group(1)))
    except ValueError:
        raise OkumaHatasi("tarih", f"tarih geçersiz: '{yazi[:20]}'") from None


def _donem(hucre: object) -> tuple[date, date | None]:
    """(gün, dönem başı) — ay boyu dönem (01.08.2026-31.08.2026, T-115) dönemin son gününe."""
    yazi = metin(hucre)
    tarihler = _TARIH.findall(yazi)
    if len(tarihler) < 2:
        raise OkumaHatasi("tarih", f"'Dönem' okunamadı: '{yazi[:30]}' (beklenen '06.08.2026-06.08.2026')")
    bas, son = (date(int(y), int(a), int(g)) for g, a, y in tarihler[:2])
    return donem_cozumu(bas, son)


def _tutar(hucre: object, ne: str) -> object:
    deger = tutar_hucresi(hucre, "tr")
    if deger is None:
        raise OkumaHatasi("tutar", f"{ne} boş")
    return deger


class ZiraatExcel:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[list[object]]) -> bool:
        ust = satirlar[:60]
        baslik = any(etiket_yazimi(metin(h)) == _BASLIK for s in ust for _, h in _dolu(s))
        return baslik and "iban" in _etiketler(ust)

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre]:
        etiket = _etiketler(satirlar)
        for alan, gorunen in (("iban", "IBAN"), ("donem", "Dönem"), ("para_birimi", "Döviz Cinsi")):
            if alan not in etiket:
                raise OkumaHatasi("deger" if alan != "donem" else "tarih", f"'{gorunen}' belgede bulunamadı")
        yazim = metin(etiket["iban"][1]).replace(" ", "").upper()
        hesap, hesap_no = "", ""
        if "*" in yazim:
            hesap_no = yazim  # ortası maskeli: hesap kimliği, listede desenle bağlanır (T-48)
        else:
            try:
                hesap = iban.dogrula(yazim)
            except iban.IbanHatasi as hata:
                raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        try:
            para_birimi = para.para_birimi_kodu(metin(etiket["para_birimi"][1]))
        except para.TutarHatasi as hata:
            raise OkumaHatasi("deger", str(hata)) from None
        tarih, donem_basi = _donem(etiket["donem"][1])
        acilis, acilis_kaynak, hareketler = self._tablo(satirlar)
        bakiye_zincirini_denetle(hareketler, acilis)
        kapanis = hareketler[-1].bakiye if hareketler else acilis
        kaynaklar = {"iban": etiket["iban"][0], "tarih": etiket["donem"][0], "para_birimi": etiket["para_birimi"][0], "acilis": acilis_kaynak,
                     "kapanis": hareketler[-1].kaynak if hareketler else acilis_kaynak}
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,  # type: ignore[arg-type]
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None, kaynaklar=kaynaklar, hesap_no=hesap_no, banka_kodu=BANKA_KODU,
            donem_basi=donem_basi,
        )]

    @staticmethod
    def _tablo(satirlar: list[list[object]]) -> tuple[object, Kaynak, list[Hareket]]:
        baslik = None
        for i, satir in enumerate(satirlar):
            kolonlar = {alan: k for k, h in _dolu(satir) if (alan := _KOLONLAR.get(etiket_yazimi(metin(h))))}
            if {"tarih", "tutar", "bakiye"} <= set(kolonlar):
                baslik = (i, kolonlar)
                break
        if baslik is None:
            raise OkumaHatasi("baslik", "hareket tablosunun başlığı bulunamadı (Tarih · Fiş No · Tutar · Bakiye · Açıklama)")
        bas, kolonlar = baslik
        acilis = acilis_kaynak = None
        hareketler: list[Hareket] = []
        for i in range(bas + 1, len(satirlar)):
            satir = satirlar[i]
            dolu = _dolu(satir)
            if not dolu:
                if acilis is not None or hareketler:
                    break  # tablo bitti
                continue
            hucre = lambda alan: satir[kolonlar[alan]] if alan in kolonlar and kolonlar[alan] < len(satir) else None  # noqa: E731
            if any(etiket_yazimi(metin(h)) == _DEVIR for _, h in dolu):
                if acilis is not None:
                    raise OkumaHatasi("deger", f"{i + 1}. satır: ikinci 'Devir Bakiye' satırı")
                acilis, acilis_kaynak = _tutar(hucre("bakiye"), "'Devir Bakiye' bakiyesi"), Kaynak(i + 1, kolonlar["bakiye"] + 1)
                continue
            if acilis is None:
                raise OkumaHatasi("deger", f"{i + 1}. satır: hareket satırından önce 'Devir Bakiye' satırı yok")
            if bos_mu(hucre("tarih")):
                if len(dolu) == 1 and kolonlar.get("aciklama") != dolu[0][0]:
                    break  # tek hücreli dipnot: tablo bitti
                raise OkumaHatasi("deger", f"{i + 1}. satır tanınmadı: '{metin(dolu[0][1])[:40]}' (hareket satırı tarihle başlar)")
            tarih_hucre = hucre("tarih")
            try:
                tarih = tarih_hucresi(tarih_hucre) if not isinstance(tarih_hucre, str) else _tarih(tarih_hucre)
            except OkumaHatasi as hata:
                raise OkumaHatasi("tarih", f"{i + 1}. satır: {hata}") from None
            hareketler.append(Hareket(len(hareketler) + 1, tarih, None, metin(hucre("aciklama")), metin(hucre("fis")),
                                      _tutar(hucre("tutar"), f"{i + 1}. satırın tutarı"), _tutar(hucre("bakiye"), f"{i + 1}. satırın bakiyesi"),  # type: ignore[arg-type]
                                      Kaynak(i + 1, kolonlar["tutar"] + 1)))
        if acilis is None:
            raise OkumaHatasi("deger", "'Devir Bakiye' (açılış) satırı bulunamadı")
        return acilis, acilis_kaynak, hareketler  # type: ignore[return-value]


ZIRAAT_EXCEL = ZiraatExcel()
