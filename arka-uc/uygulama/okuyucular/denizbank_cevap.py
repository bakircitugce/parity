"""
Denizbank'ın eksiz "hareket yok" cevabı (ürün sahibi onayı 04.10.2026) — Denizbank bazı günler ekstre göndermiyor; Tuğçe'nin isteğine
("ggaayyyy DENIZBANK EKSTRE", Eylül'den "Denizbank | gg.aa.yyyy Tarihli Hesap Ekstre Talebi Hakkında (…)") EKSİZ bir cevapla
"Hareket bulunmamaktadır." diye dönüyor. Eskiden bu e-posta belge sayılmıyor, hesap "ekstre yok" kalıyordu. Bu okuyucu cevabı T-118
kuralına bağlar (Tuğçe 02.10: "ilgili gün için mutlaka bakiye var: ya geçmiş günün aynısı ya da 0"): o hesap ve gün için yer tutucu
ekstre (bakiye_kaynagi "hareketsiz_belge", kapanış 0,00, açılış yok); bakiyeyi günün okuması koyar (hazirlik.hareketsiz_bakiye: aynı
hesabın önceki kapanışı, o da yoksa 0); çözülemezse doğrulamada OKUNAMADI — 0 asla gerçek bakiye sanılmaz.
Belge: e-posta alma yazar (eposta_cevabi.belge_yaz: gönderen, konu, ekler, gövde); metnin parçaları cevap_metni.py'de.

🔴 Gerçek cevaplar (Haziran–Temmuz 2026; depoda değil): gövde düz metin — "Merhaba," / "Hareket bulunmamaktadır." / "Saygılarımla." +
imza + yasal metin; altında alıntılanan istek ("… adına gg.aa.yyyy itibarıyla banka ekstrelerinin …") ve tablosu (Outlook düz metninde
her hücre ayrı satırda: Bank · Branch · Currency · Account No · DENİZ BANK A.Ş. · şube · TL · boşluklu IBAN; HTML gövdede satır sekmeli).
Gövdede tutar yok. Gün çoğu cevapta yalnız konuda ("RE: 04062026 EKSTRE"); biri üç günü soran isteğe ("10072026 &13072026 &14.07.2026").
Bir cevabın en üstü "Hesaplarda hareket olmadığında ekstreler gönderilmemektedir" (koşul; "hareket yok" sayılmaz). Ekli cevaplarda
("Ekstre görüntüsü ektedir. 01/09 için hareket izlenmemektedir") bakiye ektedir: onları ekin okuyucusu (T-130) okur, bu okuyucu karışmaz.

Kurallar — tanıma (uygun_mu; tutmazsa belge olmaz, e-posta "okunabilir belge yok" uyarısıyla kalır):
- Gönderen Denizbank: adresin alan adı denizbank.com ya da alt alanı (info@e-posta.denizbank.com), ya da hesap listesinde Denizbank'ın
  posta_gondericisi (adres ya da alan adı). Görünen ada bakılmaz.
- Ekstre eki yok: yalnız görsel ekler (imza logosu); görsel olmayan ya da atlanan ek varsa cevap ekli sayılır.
- CEVABIN KENDİSİNDE (alıntı değil) "hareket yok" cümlesi (kalıplar cevap_metni.py'de, yazılı).
Okuma (tutmazsa OKUNAMADI, açık nedenle; yer tutucu yok):
- Cevapta "hareket var" ya da "ekte / ekstre … yer almaktadır" da yazıyorsa belirsiz.
- Gün: cümlede varsa cümleden, yoksa konudan; ikisi çelişirse ya da hiç yoksa OKUNAMADI. Konu birden çok gün sayıyorsa genel cümle
  hepsine (gerçek 14.07 cevabı: istek üç günü soruyor, cevap "Hareket bulunmamaktadır.").
- Hesap: cevabın yanıtladığı isteğin tablosundan (alıntıdaki ilk tablolu mesaj) IBAN'la; 🔴 gerçek 30.09 zincirinde (ekli) iki ayrı
  şirketin iki ayrı isteği var — cevap yalnız en yakın isteğe aittir. IBAN Denizbank'ın olmalı (banka kodu 00134). Cümle genelse
  ("Hareket bulunmamaktadır.", "Hesaplarınızda …") tablodaki bütün hesaplar; IBAN söylüyorsa yalnız o (tabloda olmalı); para birimi
  ("döviz" dahil) ya da numara söylüyorsa tablodan uyan hesap — çok hesaplı tabloda TEK hesaba düşmeli; çok hesaplı tabloda cümlede genel
  olmayan bir sözcük (vadesiz, vadeli …) varsa hangi hesap olduğu belirsizdir. Gerçek isteklerin hepsi tek hesaplı.
- Her (hesap, gün) için bir yer tutucu. Kaynaklar (satır = belgedeki satır, sütun 2): IBAN ve para birimi tablodaki hücre, tarih cümle
  ya da konu satırı, hareket_yok cümlenin satırı.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .cevap_metni import (HAREKET_YOK, Cumle, HesapIsareti, TabloHesabi, celisen_ifade, cumle_gunleri, cumleler, hesap_isaretleri,
                          konu_gunleri, talep_tablosu)
from .ekstre import Ekstre, Kaynak
from .eposta_cevabi import CevapBelgesi, belge_oku, bolumle
from .pdf_metin import duz_yazi
from .tablo import OkumaHatasi

AD, SURUM = "denizbank_eposta_cevabi", 1
BANKA, BANKA_KODU = "Denizbank", "DENIZBANK"  # BANKA ve ipucu metinli/görüntü Denizbank okuyucularıyla aynı (denizbank.py)
ALAN_ADLARI = ("denizbank.com",)
IBAN_BANKA_KODU = "00134"  # Denizbank'ın EFT kodu 0134: Türk IBAN'ının 5.–9. haneleri (gerçek listedeki Denizbank hesabında doğrulandı)


def _denizbank_gondericisi_mi(belge: CevapBelgesi) -> bool:
    adres = belge.gonderen.strip().lower()
    alan = adres.rsplit("@", 1)[1] if "@" in adres else ""
    if any(alan == a or alan.endswith("." + a) for a in ALAN_ADLARI):
        return True
    return any("denizbank" in duz_yazi(b).replace(" ", "") for b in belge.listedeki_bankalar)


def _cevap_cumleleri(belge: CevapBelgesi) -> list[Cumle]:
    return cumleler(bolumle(belge.govde)[0])


def _kapsam(tablo: list[TabloHesabi], isaret: HesapIsareti) -> list[TabloHesabi]:
    """Cümlenin kapsadığı hesaplar: IBAN söylüyorsa o hesaplar; para birimi ya da numara söyleyen cümle tablodan uyanlara süzer ve
    çok hesaplı tabloda TEK hesaba düşmeli; genel cümle (öteki sözcükleri genel) tablonun hepsine. Tek hesaplı tabloda cümlenin
    söylediği para birimi ve numara o hesapla tutmalı."""
    if any(i not in {h.iban for h in tablo} for i in isaret.ibanlar):
        raise OkumaHatasi("deger", "cümledeki IBAN talep tablosunda yok; cevabın hangi hesaba ait olduğu belirsiz")
    adaylar = [h for h in tablo if (not isaret.ibanlar or h.iban in isaret.ibanlar) and isaret.para_birimine_uyar_mi(h.para_birimi)
               and all(n in h.iban[2:] for n in isaret.numaralar)]
    if not adaylar:
        raise OkumaHatasi("deger", "cümlenin söylediği hesap (para birimi ya da numara) talep tablosunda yok")
    if len(adaylar) > 1 and not isaret.ibanlar and (isaret.para_birimleri or isaret.numaralar or isaret.diger):
        raise OkumaHatasi("deger", f"cümle bir hesabı işaret ediyor ama talep tablosunda {len(adaylar)} hesap uyuyor; hangisi olduğu belirsiz")
    return adaylar


def _yer_tutucu(h: TabloHesabi, tarih: date, tarih_yeri: Kaynak, cumle_yeri: Kaynak) -> Ekstre:
    return Ekstre(okuyucu=f"{AD}/{SURUM}", banka=BANKA, iban=h.iban, tarih=tarih, para_birimi=h.para_birimi, acilis=None,
                  kapanis=Decimal("0.00"), hareketler=(), banka_borc_toplami=None, banka_alacak_toplami=None,  # 0,00: yer tutucu (tutar alanı)
                  kaynaklar={"iban": h.iban_yeri, "para_birimi": h.para_birimi_yeri, "tarih": tarih_yeri, "hareket_yok": cumle_yeri},
                  banka_kodu=BANKA_KODU, bakiye_kaynagi="hareketsiz_belge")


class DenizbankCevabi:
    ad = AD
    surum = SURUM

    def uygun_mu(self, satirlar: list[list[object]]) -> bool:
        belge = belge_oku(satirlar)
        return (belge is not None and _denizbank_gondericisi_mi(belge) and not belge.belge_eki_var()
                and any(HAREKET_YOK.search(c.duz) for c in _cevap_cumleleri(belge)))

    def oku(self, satirlar: list[list[object]]) -> list[Ekstre]:
        belge = belge_oku(satirlar)
        if belge is None or not _denizbank_gondericisi_mi(belge) or belge.belge_eki_var():
            raise OkumaHatasi("deger", "Denizbank'ın eksiz cevabı değil (belge biçimi, gönderen ya da ek)")
        cevap = _cevap_cumleleri(belge)
        yoklar = [c for c in cevap if HAREKET_YOK.search(c.duz)]
        if not yoklar:
            raise OkumaHatasi("deger", "cevapta 'hareket yok' cümlesi yok")
        celisen = celisen_ifade(cevap)
        if celisen:
            raise OkumaHatasi("deger", f"cevap belirsiz: 'hareket yok' yanında '{celisen}' da yazıyor; yer tutucu üretilmez")
        konudakiler = konu_gunleri(belge.konu)
        tablo = talep_tablosu(bolumle(belge.govde))
        yabanci = [h for h in tablo if not re.fullmatch(rf"TR\d{{2}}{IBAN_BANKA_KODU}\d+", h.iban)]
        if yabanci:
            raise OkumaHatasi("deger", f"talep tablosundaki {len(yabanci)} hesap Denizbank'ın değil (IBAN'ın banka kodu {IBAN_BANKA_KODU} değil)")
        ekstreler: dict[tuple[date, str], Ekstre] = {}
        for c in yoklar:
            gunler = cumle_gunleri(c, konudakiler)
            tarih_yeri = Kaynak(c.satir, 2) if gunler else Kaynak(belge.konu_satiri, 2)
            if not (gunler := gunler or konudakiler):
                raise OkumaHatasi("tarih", "gün bulunamadı: ne 'hareket yok' cümlesinde ne konuda tarih var")
            for h in _kapsam(tablo, hesap_isaretleri(c)):
                for tarih in gunler:
                    ekstreler.setdefault((tarih, h.iban), _yer_tutucu(h, tarih, tarih_yeri, Kaynak(c.satir, 2)))
        return [ekstreler[k] for k in sorted(ekstreler)]


DENIZBANK_CEVAP = DenizbankCevabi()
