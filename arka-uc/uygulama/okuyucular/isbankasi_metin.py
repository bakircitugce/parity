"""
İş Bankası "CARİ HESAP ÖZETİ" metin okuyucusu (T-52) — banka 07.08.2026'dan itibaren hesap özetini eski Excel (.xls, isbankasi.py) yerine
sabit genişlikli DÜZ METİN (.txt, UTF-8) ekle gönderdi; dönem saatleri de değişti (05:00–04:59). Bu okuyucu o biçimi okur; Excel biçimi
olduğu gibi kalır (ikisi de kayıtlı, hangisi gelirse o okur).

Düzen (satırlar): banka/şube başlığı ve belge zamanı; "… SICIL NO : … SAYFA : 1"; "07/08/2026 - 08/08/2026 TARİHLERİ ARASI CARİ HESAP ÖZETİ";
"MÜŞTERİ ADI: … IBAN: TR07 …  MEVCUT BAKİYE: +11.749,50"; çizgi; iki satırlık tablo başlığı (İŞLEM TARİHİ · VALÖRÜ · ŞUBE · FİŞ NO · İŞL KOD ·
İŞLEM TUTARI · BAKİYE · AÇIKLAMA); çizgi; "10.000,00 DEVREDEN BAKİYE"; hareket satırları "gg/aa/yy gg/aa/yy şube fişno kod ±tutar bakiye
açıklama" + açıklamanın devam satırları (tarihle başlamaz, sağa yaslı); boş satırlar; "T E Ş E K K Ü R E D E R İ Z"; dipnotlar.
- IBAN açık ve sağlamalı. Kapanış "MEVCUT BAKİYE" (işaretli Türkçe yazım). Açılış "DEVREDEN BAKİYE" satırı; zincir açılıştan
  denetlenir; son bakiye MEVCUT BAKİYE'ye eşit olmalı (değilse OKUNAMADI). Dönem ortak kural (ekstre.donem_gunu): 07/08 - 08/08 → 07.08.
  MEVCUT BAKİYE belgenin DÜZENLENDİĞİ anın bakiyesidir (ilk satırın sonundaki "08/08/2026 - 05:46:25"): belge dönem bittikten sonra
  (bitiş gününün 04:59'undan sonra; tek günlük dönemde gün sonundan sonra) düzenlendiyse ve ikisi ayrışıyorsa kapanış tablonun son
  bakiyesidir (ekstre.donem_sonrasi_kapanis; 🔴 gerçek 04.03.2026 Excel özeti) — hareketsiz belgede belgenin yazdığı DEVREDEN BAKİYE
  (metin özeti açılışı ayrıca yazar; Excel ve PDF yazmaz, orada hareketsiz belgenin kapanışı Mevcut Bakiye kalır, hata olursa önceki
  günle süreklilik yakalar); dönem içinde düzenlenmişse ayrışma yine OKUNAMADI.
- 🔴 Belge PARA BİRİMİ YAZMIYOR (e-postanın konusu "… TL Özeti" der, ek söylemez). Belgede bir para birimi sözcüğü bulunursa okunur;
  yoksa `para_birimi` boş bırakılır ve hesaba bağlanırken listedeki hesabın para birimi alınır (eslesme.esle); listede yoksa
  belge bağlanmaz, insana düşer. Tahmin yok: "TL olsa gerek" denmez.
- Tablo okuyucusu olarak kayıtlıdır: metin dosyası ayraçsız olduğundan her satır tek hücredir; satırlar birleştirilerek okunur.
- Kaynak: satır = dosyadaki satır, sütun = 1.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time

from .. import iban, para
from .ekstre import Ekstre, Hareket, Kaynak, bakiye_zincirini_denetle, donem_cozumu, donem_sonrasi_kapanis
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi, bos_mu, metin

AD, SURUM = "isbankasi_metin", 1
BANKA = "Türkiye İş Bankası"
_BASLIK = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*-\s*(\d{2})/(\d{2})/(\d{4})\s+tarihleri arasi cari hesap ozeti")
_IBAN = re.compile(r"IBAN\s*:\s*([A-Z]{2}\d{2}(?: ?\d{4}){5} ?\d{2})")
_KAPANIS = re.compile(r"MEVCUT BAK[İI]YE\s*:\s*([+-]?\d[\d.]*,\d{2})(?:\s+([A-Z]{2,3})\b)?")
_TUTAR = r"[+-]?\d{1,3}(?:\.\d{3})*,\d{2}"
_DEVIR = re.compile(rf"^\s*({_TUTAR})\s+DEVREDEN BAK[İI]YE\s*$")
_HAREKET = re.compile(rf"^\s*(\d{{2}}/\d{{2}}/\d{{2}})\s+(\d{{2}}/\d{{2}}/\d{{2}})\s+(\S+)\s+(\S+)\s+(\S+)\s+({_TUTAR})\s+({_TUTAR})\s*(.*)$")
_TARIH_KISA = re.compile(r"^(\d{2})/(\d{2})/(\d{2})$")
_DEVAM = re.compile(r"^\s{20,}(\S.*)$")
_BELGE_ANI = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*-\s*(\d{2}):(\d{2}):(\d{2})\s*$")
_SON = ("t e s e k k u r", "(*) cekilen tutar", "bu hesap ozeti", "turkiye is bankasi as |", "islem saatleri")


def _satir_metni(satir: list[object]) -> str:
    """Satırın metni; baştaki boşluklar KORUNUR (devam satırları sağa yaslıdır, girinti onları hareket satırından ayırır)."""
    return " ".join(h if isinstance(h, str) else metin(h) for h in satir if not bos_mu(h))


def _tutar(yazi: str) -> object:
    try:
        return para.tutar_coz(yazi.lstrip("+"), "tr")
    except para.TutarHatasi as hata:
        raise OkumaHatasi("tutar", f"tutar okunamadı ({hata.kod}): '{yazi[:20]}'") from None


def _belge_ani(metinler: list[str]) -> datetime | None:
    """Belgenin düzenlendiği an: ilk satırların sonundaki "08/08/2026 - 05:46:25"; yoksa ya da okunamazsa None (kural uygulanmaz)."""
    for m in metinler[:3]:
        e = _BELGE_ANI.search(m)
        if e:
            try:
                return datetime(int(e.group(3)), int(e.group(2)), int(e.group(1)), int(e.group(4)), int(e.group(5)), int(e.group(6)))
            except ValueError:
                return None
    return None


def _kisa_tarih(yazi: str) -> date:
    e = _TARIH_KISA.fullmatch(yazi)
    if not e:
        raise OkumaHatasi("tarih", f"tarih okunamadı: '{yazi[:12]}' (beklenen 07/08/26)")
    try:
        return date(2000 + int(e.group(3)), int(e.group(2)), int(e.group(1)))
    except ValueError:
        raise OkumaHatasi("tarih", f"tarih geçersiz: '{yazi[:12]}'") from None


class IsBankasiMetin:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[list[object]]) -> bool:
        duzler = [duz_yazi(_satir_metni(s)) for s in satirlar[:20]]
        return any(_BASLIK.search(d) for d in duzler) and any("mevcut bakiye" in d and "iban" in d for d in duzler)

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre]:
        metinler = [_satir_metni(s) for s in satirlar]
        baslik = next(((i, e) for i, m in enumerate(metinler) if (e := _BASLIK.search(duz_yazi(m)))), None)
        if baslik is None:
            raise OkumaHatasi("tarih", "'gg/aa/yyyy - gg/aa/yyyy TARİHLERİ ARASI CARİ HESAP ÖZETİ' satırı bulunamadı")
        bas = date(int(baslik[1].group(3)), int(baslik[1].group(2)), int(baslik[1].group(1)))
        son = date(int(baslik[1].group(6)), int(baslik[1].group(5)), int(baslik[1].group(4)))
        tarih, donem_basi = donem_cozumu(bas, son)  # ay boyu dönem: dönemin son günü (T-115)
        iban_yeri = next(((i, e) for i, m in enumerate(metinler) if (e := _IBAN.search(m))), None)
        if iban_yeri is None:
            raise OkumaHatasi("deger", "'IBAN:' bulunamadı")
        try:
            hesap = iban.dogrula(iban_yeri[1].group(1).replace(" ", ""))
        except iban.IbanHatasi as hata:
            raise OkumaHatasi("deger", f"IBAN okunamadı ({hata.kod})") from None
        kapanis_yeri = next(((i, e) for i, m in enumerate(metinler) if (e := _KAPANIS.search(m.upper().replace("İ", "I")))), None)
        if kapanis_yeri is None:
            raise OkumaHatasi("deger", "'MEVCUT BAKİYE:' bulunamadı")
        kapanis = _tutar(kapanis_yeri[1].group(1))
        para_birimi = ""
        if kapanis_yeri[1].group(2):
            try:
                para_birimi = para.para_birimi_kodu(kapanis_yeri[1].group(2))
            except para.TutarHatasi:
                para_birimi = ""
        acilis, acilis_kaynak, hareketler = self._tablo(metinler)
        bakiye_zincirini_denetle(hareketler, acilis)  # type: ignore[arg-type]
        kapanis_kaynak = Kaynak(kapanis_yeri[0] + 1, 1)
        donem_bitisi = datetime.combine(son, time(23, 59, 59) if son == bas else time(4, 59, 59))  # bankanın metin günü 05:00–04:59
        son_hareket = donem_sonrasi_kapanis(kapanis, hareketler, _belge_ani(metinler), donem_bitisi)  # type: ignore[arg-type]
        if son_hareket is not None:  # belge dönemden sonra düzenlenmiş, MEVCUT BAKİYE sonraki hareketleri de içeriyor
            kapanis, kapanis_kaynak = son_hareket.bakiye, Kaynak(son_hareket.kaynak.satir, 1)
        elif not hareketler and kapanis != acilis and (ani := _belge_ani(metinler)) is not None and ani > donem_bitisi:
            kapanis, kapanis_kaynak = acilis, acilis_kaynak  # hareketsiz dönem: kapanış belgenin yazdığı açılış (DEVREDEN BAKİYE)
        son_bakiye = hareketler[-1].bakiye if hareketler else acilis
        if son_bakiye != kapanis:
            raise OkumaHatasi("deger", f"'MEVCUT BAKİYE {para.duz_yaz(kapanis)}' ile tablonun son bakiyesi {para.duz_yaz(son_bakiye)} çelişiyor")  # type: ignore[arg-type]
        kaynaklar = {"iban": Kaynak(iban_yeri[0] + 1, 1), "tarih": Kaynak(baslik[0] + 1, 1), "kapanis": kapanis_kaynak, "acilis": acilis_kaynak}
        if para_birimi:
            kaynaklar["para_birimi"] = Kaynak(kapanis_yeri[0] + 1, 1)
        return [Ekstre(
            okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=hesap, tarih=tarih, para_birimi=para_birimi, acilis=acilis, kapanis=kapanis,  # type: ignore[arg-type]
            hareketler=tuple(hareketler), banka_borc_toplami=None, banka_alacak_toplami=None, kaynaklar=kaynaklar, banka_kodu="ISBANKASI",
            donem_basi=donem_basi,
        )]

    @staticmethod
    def _tablo(metinler: list[str]) -> tuple[object, Kaynak, list[Hareket]]:
        acilis = acilis_kaynak = None
        hareketler: list[Hareket] = []
        for i, m in enumerate(metinler):
            duz = duz_yazi(m).strip()
            if not duz:
                continue
            if duz.startswith(_SON) or duz.startswith("t e s e k k u r"):
                break
            e = _DEVIR.match(m.upper().replace("İ", "I"))
            if e:
                if acilis is not None:
                    raise OkumaHatasi("deger", f"{i + 1}. satır: ikinci 'DEVREDEN BAKİYE' satırı")
                acilis, acilis_kaynak = _tutar(e.group(1)), Kaynak(i + 1, 1)
                continue
            if acilis is None:
                continue  # başlık bölgesi
            e = _HAREKET.match(m)
            if e:
                hareketler.append(Hareket(len(hareketler) + 1, _kisa_tarih(e.group(1)), _kisa_tarih(e.group(2)), e.group(8).strip(), e.group(4),
                                          _tutar(e.group(6)), _tutar(e.group(7)), Kaynak(i + 1, 1)))  # type: ignore[arg-type]
                continue
            devam = _DEVAM.match(m)
            if devam and hareketler:
                son = hareketler[-1]
                hareketler[-1] = Hareket(son.sira, son.islem_tarihi, son.valor_tarihi, f"{son.aciklama} {devam.group(1).strip()}".strip(), son.referans,
                                         son.tutar, son.bakiye, son.kaynak)
                continue
            raise OkumaHatasi("deger", f"{i + 1}. satır tanınmadı: '{m.strip()[:40]}' (hareket satırı 'gg/aa/yy gg/aa/yy şube fişno kod ±tutar bakiye açıklama' beklenir)")
        if acilis is None:
            raise OkumaHatasi("deger", "'DEVREDEN BAKİYE' (açılış) satırı bulunamadı")
        return acilis, acilis_kaynak, hareketler  # type: ignore[return-value]


ISBANKASI_METIN = IsBankasiMetin()
