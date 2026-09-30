"""
"Investment (Vadeli)" sayfası (T-42) — günün T-Base vadeli listesi, T-Base'in kendi hesabının denetimi ve bankanın vade günü girişiyle
karşılaştırmanın sonucu, Tuğçe'nin şablonunun düzeninde.

Kaynak: RaporVerisi.islemler["vadeli"] — ekranın GET /api/gunler/{t}/sonuc gövdesindeki "islemler" ile aynı yapı ve aynı sorgu
(mutabakat/islem_sorgular.gun_islemleri): ekran ile Excel iki ayrı hesaptan çıkmasın. Sonuç, neden, bankanın tutarı ve fark karşılaştırma
motorundan (mutabakat/yatirim.py) gelir; burada yeniden karar verilmez, yalnız denetlenir.

Düzen: başlık bloğu (islem_ortak) → 5. satırda "#" + T-Base'in 16 sütunu olduğu gibi (okuyucunun kolon adları ve sırası) + Tuğçe'nin
kontrol sütunları (W–Z'si: dönüş, Check, net kazanç, Check) + banka sütunları (Bank Amount, Difference, Result, Banka (kaynak),
Comment) → her mevduat bir satır → para birimi toplamları → notlar → okunamayan satırlar.
- Tutarlar SAYI hücresi (stil.tutar_degeri: 15 anlamlı haneden uzunu metin), tarihler gerçek tarih; formül YOK (hesap Decimal ile).
- Kontrol sütunları T-Base'in tanımıyla: Return = Amount + Interest − Withholding Tax − Other Tax − Fund; Net Gain = Return Amount −
  Amount (motorun kural 3'ü). Check: T-Base'in yazdığı = hesaplanan mı, kuruşu kuruşuna; tutmayan Check T-BASE TUTMUYOR renginde
  (turuncu, ekranın tonu). Tuğçe'nin sayfasındaki metin/sayı karışıklığı (06.08'de tutar aynıyken "False") burada olmaz: iki taraf
  da Decimal.
- Tutarsız belge üretilmez (AGENTS kural 5; para.TutarHatasi, rapor inmez): (1) satırın farkı banka − Return Amount değilse; (2) sonuç
  T-Base'in hesabını tutmuş sayan bir sonuçken (OK, FARK, HAREKET YOK, BİRDEN ÇOK HAREKET, EKSTRE YOK, EKSTRE KULLANILAMADI — motor bu
  sonuçlara T-Base denetiminden SONRA varır) Check tutmuyorsa ya da sonuç T-BASE TUTMUYOR iken iki Check de tutuyorsa (rapor motorla
  aynı şeyi söylemiyor); (3) para birimi toplamında satır farklarının toplamı ≠ girişi bulunan satırların banka toplamı − Return Amount
  toplamı; (4) sunucunun toplamı (vadeli.toplam: Return Amount'ların ve bulunan banka tutarlarının toplamı) ≠ satırların toplamı.
- Bank Amount toplamı yalnız bankada girişi bulunan satırları içerir; altında not ve para birimi başına "bulunan / bütün satır" (Daily
  Transactions'taki 'milyonluk fark' yanılgısının dersi, T-57).
- "#" T-Base listesindeki satır numarasıdır (satirNo): neden cümleleri ("listenin başka satırına da uyuyor (satır 3)") ve okunamayan
  satırlar bu numarayla anlatır; sıra numarası yazılsaydı cümledeki satır sayfada bulunamazdı. Altında not.
- Okunamayan satırlar (okuyucunun satır hataları) mutabakata girmez; tablonun altında numara ve nedenle listelenir (sessizce düşmez).
- Liste yoksa, boşsa, birden çok liste ya da okunamamışsa tablonun yerine tek satır durum cümlesi. Durumla çelişen satırlar gelirse
  (ör. "birden çok liste" + satır) ikisi de görünür; "boş liste" cümlesi satır varken hiç yazılmaz. Okunan satırı olan listenin
  ("satirlar") hiçbir satırı sonuca girmediyse — motor yalnız başka şirketin hesabındaki satırı sonuca almaz (yatirim.py kural 1) —
  "liste boş" DENMEZ: kontrol edilmedi (_durum). Ekrandaki gibi iki parça: durum satırında olgu, altındaki not satırında nereye
  bakılacağı (Özet'teki uyarılar). Tek cümle yazdırmada ilk kâğıdın kenarında kesiliyordu (durum hücresi sağa taşar, sonraki
  kâğıtlara geçmez); olgu ilk kâğıda sığar.
- Sözleşmede T-Base'in Active ve Type yazısı yoksa (satırın "aktif", "tur" alanı) o iki sütun boş kalır; hesap listesinde olmayan
  satırda (hesap yok) IBAN satırın "iban" alanında aranır.
- Yazdırma üç kâğıt enine (26 sütun; excel.py), kimlik sütunları (#, Active, Bank) her kâğıtta; ekranda IBAN'a kadar (A–D) donuk.
"""

from __future__ import annotations

from decimal import Decimal

from openpyxl.styles import Alignment

from ..para import TutarHatasi, duz_yaz, topla, tutar_coz, tutar_ya_da_bos
from .etiketler import METIN
from .gunluk_islemler import para_birimi_sirasi
from .islem_etiketleri import DENETIM, ISLEM, VADELI_BANKA, VADELI_KOLONLARI, VADELI_KONTROL, VADELI_SONUC, YORUM
from .islem_ortak import BASLIK_SATIRI, baslik_blogu, durum_satiri, tablo_basligi, tarih_degeri
from .sayfa import tutar_renkleri
from .stil import (RaporStili, durum_rengi, genislikler, rozet, satir_bicimle, satir_tonu, sutun_genisligi, toplam_satiri, tutar_degeri,
                   yazi)
from .veri import RaporVerisi

# Sütun türleri (stil.satir_bicimle): o ortalı, w sarmalı, k IBAN (Consolas), m metin, d tarih, t tutar
_TURLER = "oowkomddtdttttttttotottoww"
# Genişlikler (karakter): # 5, Active 8, Bank 16 (sarmalı; her kâğıtta tekrar eder, sabit), IBAN 29 (Consolas 9, 26 karakter),
# Type 10–20 (yazılanın en uzununa göre), tarih 11, tutar 15–17 (sığmayan sayı "####" olur), uzun kontrol başlığı 20 (dört satıra
# sarılır, bant yüksekliği islem_ortak'ta), Check 10 ("Tutmuyor"), sonuç 25 (en uzun rozet "LİSTEDE OLMAYAN HESAP"), kaynak 30, neden 54
_GENISLIK = (5, 8, 16, 29, 9, 10, 11, 11, 16, 11, 9, 15, 15, 12, 12, 15, 16, 20, 10, 17, 10, 16, 17, 25, 30, 54)
_TUR_SUTUNU, _SONUC_SUTUNU, _NOT_SUTUNU, _DENETIM_SUTUNLARI = 6, 24, 4, (19, 21)
_TUTARLAR = ("anapara", "faiz", "stopaj", "digerVergi", "fon", "netKazanc", "donusTutari")
_TOPLAM_SUTUNLARI = {"anapara": 9, "faiz": 12, "stopaj": 13, "digerVergi": 14, "fon": 15, "netKazanc": 16, "donusTutari": 17,
                     "bankaTutari": 22, "fark": 23}
# Motorun T-Base denetiminden SONRA vardığı sonuçlar (mutabakat/yatirim.py kural 3'ten sonrası): bunlarda T-Base'in hesabı tutmuştur
_TBASE_TUTAN = frozenset({"ok", "fark", "hareket_yok", "birden_cok_hareket", "ekstre_yok", "ekstre_guvenilmez"})
_DURUM = {"yuklenmedi": ("vadeli_yuklenmedi", "liste_yuklenmedi"), "birden_cok_liste": ("vadeli_birden_cok_liste", "birden_cok_liste"),
          "okunamadi": ("vadeli_okunamadi", "liste_okunamadi")}  # durum → (cümle, renk kodu)


def _d(metin: object) -> Decimal:
    return tutar_coz(str(metin), "en")  # sözleşmenin düz yazısı: "1234.56"


def _yazi(deger: object) -> object:
    """T-Base'in yazısı olduğu gibi ("0" dahil); yoksa boş hücre (boş yazı değil)."""
    return None if deger in (None, "") else deger


def _denetimler(s: dict[str, object]) -> tuple[Decimal, bool, Decimal, bool]:
    """T-Base'in kendi hesabı: (hesaplanan dönüş, tutuyor mu, hesaplanan net kazanç, tutuyor mu). Tutarsızlıkta TutarHatasi."""
    t = {alan: _d(s[alan]) for alan in _TUTARLAR}
    donus = topla([t["anapara"], t["faiz"], -t["stopaj"], -t["digerVergi"], -t["fon"]])
    net = topla([t["donusTutari"], -t["anapara"]])
    donus_tutuyor, net_tutuyor = t["donusTutari"] == donus, t["netKazanc"] == net
    sonuc, tuttu = str(s["sonuc"]), donus_tutuyor and net_tutuyor
    if (sonuc in _TBASE_TUTAN and not tuttu) or (sonuc == "tbase_tutmuyor" and tuttu):
        raise TutarHatasi("toplam", f"vadeli satır {s['satirNo']}: sonuç {sonuc}, T-Base'in kendi hesabı "
                                    f"{'tutuyor' if tuttu else 'tutmuyor'} — rapor motorla aynı şeyi söylemiyor")
    banka, fark = tutar_ya_da_bos(s["bankaTutari"], "en"), tutar_ya_da_bos(s["fark"], "en")  # type: ignore[arg-type]
    if (banka is None) != (fark is None) or (banka is not None and fark != topla([banka, -t["donusTutari"]])):
        raise TutarHatasi("toplam", f"vadeli satır {s['satirNo']}: fark {fark} ≠ banka {banka} − Return Amount {t['donusTutari']}")
    return donus, donus_tutuyor, net, net_tutuyor


def _hucreler(s: dict[str, object], dil: str) -> tuple[list[object], tuple[bool, bool]]:
    """Satırın 26 hücresi (tabloyla aynı sırada) ve iki Check'in sonucu."""
    donus, donus_tutuyor, net, net_tutuyor = _denetimler(s)
    hesap = s.get("hesap") or {}
    belge = (s.get("belge") or {}).get("ad") or ""  # type: ignore[union-attr]
    kaynak = " · ".join(p for p in (belge, s.get("hareketAciklamasi") or "") if p) or None  # boş yazı değil boş hücre
    yorum = str(s["sebep"]) + ("\n" + ISLEM[dil]["okuma_notu"] if s.get("okumaNotu") else "")
    t, tarih = tutar_degeri, tarih_degeri
    return [s["satirNo"], _yazi(s.get("aktif")), s["banka"], hesap.get("iban") or s.get("iban") or None, s["paraBirimi"],  # type: ignore[union-attr]
            _yazi(s.get("tur")), tarih(s["islemTarihi"]), tarih(s["valorTarihi"]), t(s["anapara"]), tarih(s["vadeTarihi"]),
            t(s["faizOrani"]), t(s["faiz"]), t(s["stopaj"]), t(s["digerVergi"]), t(s["fon"]), t(s["netKazanc"]), t(s["donusTutari"]),
            t(duz_yaz(donus)), DENETIM[dil][donus_tutuyor], t(duz_yaz(net)), DENETIM[dil][net_tutuyor], t(s["bankaTutari"]),
            t(s["fark"]), VADELI_SONUC[dil].get(str(s["sonuc"]), s["sonuc"]), kaynak, yorum], (donus_tutuyor, net_tutuyor)


def _toplamlar(satirlar: list[dict[str, object]], pb: str) -> dict[str, Decimal | None]:
    """Para biriminin toplamları; fark iki bağımsız yoldan (satır farklarının toplamı = banka toplamı − Return Amount toplamı,
    girişi bulunan satırlarda). Hiçbir satırında banka girişi bulunmayan para biriminde banka ve fark toplamı BOŞ (None).
    🔴 T-42 önizlemesi: EUR satırının ekstresi yokken toplamda "Bank Amount 0,00 · Difference 0,00" yazıyordu — "fark yok" diye
    okunur; oysa karşılaştırılacak banka tutarı hiç yoktu."""
    grup = [s for s in satirlar if s["paraBirimi"] == pb]
    toplam: dict[str, Decimal | None] = {alan: topla([_d(s[alan]) for s in grup if s[alan] is not None]) for alan in _TOPLAM_SUTUNLARI}
    eslesen = [s for s in grup if s["fark"] is not None]
    kontrol = topla([_d(s["bankaTutari"]) for s in eslesen]) - topla([_d(s["donusTutari"]) for s in eslesen])
    if toplam["fark"] != kontrol:
        raise TutarHatasi("toplam", f"vadeli {pb}: fark toplamı {toplam['fark']} ≠ banka toplamı − Return Amount toplamı {kontrol}")
    if not any(s["bankaTutari"] is not None for s in grup):
        toplam["bankaTutari"] = toplam["fark"] = None
    return toplam


def _sunucu_toplami(vadeli: dict[str, object], satirlar: list[dict[str, object]]) -> None:
    """Sunucunun toplamı (ekranda görünen) satırların toplamıyla aynı mı? Boş banka toplamı sıfır sayılır."""
    toplam = vadeli.get("toplam")
    if toplam is None:
        return
    beklenen = topla([_d(s["donusTutari"]) for s in satirlar])
    banka = topla([_d(s["bankaTutari"]) for s in satirlar if s["bankaTutari"] is not None])
    sunucu = tuple(tutar_ya_da_bos(toplam.get(alan), "en") or Decimal("0.00") for alan in ("beklenen", "banka"))  # type: ignore[union-attr]
    if (beklenen, banka) != sunucu:
        raise TutarHatasi("toplam", f"vadeli toplam: satırlardan {beklenen} / {banka}, sunucudan {sunucu[0]} / {sunucu[1]}")


def _durum(vadeli: dict[str, object], satirlar: list[object], m: dict[str, str]) -> tuple[str, str, str | None] | None:
    """Tablonun yerindeki durum cümlesi, renk kodu ve (varsa) altındaki not satırı; satırlar tabloysa None."""
    durum, hata_sayisi = str(vadeli["durum"]), len(vadeli.get("hatalar") or [])  # type: ignore[arg-type]
    hatalar = hata_sayisi > 0
    dosya = (vadeli.get("dosya") or {}).get("ad") or "—"  # type: ignore[union-attr]
    if satirlar and durum in ("satirlar", "bos"):
        return None
    if durum == "satirlar":
        # Okunan satır vardı, sonuca hiçbiri girmedi: hepsi başka şirketlerin hesabında (yatirim.py kural 1; uyarısı Özet'te).
        # 🔴 T-42 denetimi (30.09): bu durum "liste boş" cümlesine düşüyordu — kanıt paketine giren raporda dolu liste "boş",
        # bu şirketin mevduatı "kontrol edildi, yok" gibi görünüyordu. Kontrol edilmedi (amber, satırsız listenin tonu).
        anahtar = "vadeli_baska_sirketin_hatali" if hatalar else "vadeli_baska_sirketin"
        return m[anahtar].format(dosya=dosya, sayi=hata_sayisi), "liste_satirsiz", m["vadeli_baska_sirketin_notu"]
    if durum == "bos":
        if hatalar:  # liste satırlıydı ama hiçbiri okunamadı: "mevduat yok" DENMEZ
            return m["vadeli_satirsiz"].format(dosya=dosya), "liste_satirsiz", None
        return m["vadeli_bos"].format(dosya=dosya), "liste_bos", None
    if durum in _DURUM:
        anahtar, kod = _DURUM[durum]
        return m[anahtar].format(dosya=dosya), kod, None
    return m["bilinmeyen_durum"].format(kod=durum), "", None


def vadeli_sayfasi(ws, veri: RaporVerisi, dil: str, stil: RaporStili, logo: bytes | None) -> None:  # type: ignore[no-untyped-def]
    m, vadeli = ISLEM[dil], veri.islemler["vadeli"]  # type: ignore[index]
    satirlar: list[dict[str, object]] = list(vadeli.get("satirlar") or [])
    tur = sutun_genisligi((s.get("tur") for s in satirlar), _GENISLIK[_TUR_SUTUNU - 1], 20)
    genislikler(ws, *_GENISLIK[:_TUR_SUTUNU - 1], tur, *_GENISLIK[_TUR_SUTUNU:])
    baslik_blogu(ws, veri, m["baslik_vadeli"], stil, logo, sutun=_NOT_SUTUNU)  # D: A–C her kâğıtta tekrar eder
    basliklar = ("#", *VADELI_KOLONLARI, *VADELI_KONTROL, *VADELI_BANKA, METIN[dil]["kaynak_basligi"], YORUM)
    tablo_basligi(ws, basliklar, stil)
    satir = BASLIK_SATIRI
    durum = _durum(vadeli, satirlar, m)
    if durum is not None:
        metin, kod, notu = durum
        satir += 1
        durum_satiri(ws, satir, metin, kod, _NOT_SUTUNU, len(basliklar), stil)
        if notu:  # ekrandaki notun karşılığı: nereye bakılacağı (D'de, tablonun öteki notları gibi)
            satir += 1
            ws.cell(row=satir, column=_NOT_SUTUNU, value=notu).font = stil.not_yazisi
    ilk = satir + 1
    for s in satirlar:
        satir += 1
        hucreler, denetimler = _hucreler(s, dil)
        for sutun, deger in enumerate(hucreler, start=1):
            ws.cell(row=satir, column=sutun, value=deger)
        satir_bicimle(ws, satir, _TURLER, stil, satir_tonu(str(s["sonuc"])))
        rozet(ws.cell(row=satir, column=_SONUC_SUTUNU), str(s["sonuc"]))
        for sutun, tuttu in zip(_DENETIM_SUTUNLARI, denetimler):
            if not tuttu:
                ws.cell(row=satir, column=sutun).font = yazi(10, durum_rengi("tbase_tutmuyor")[0], kalin=True)  # T-BASE TUTMUYOR rengi
    if satirlar:
        _sunucu_toplami(vadeli, satirlar)
        satir = _toplam_ve_notlar(ws, satir, ilk, satirlar, dil, stil)
    _okunamayanlar(ws, satir, list(vadeli.get("hatalar") or []), m, stil)
    ws.freeze_panes = ws.cell(row=BASLIK_SATIRI + 1, column=5)  # "#" … Account No (IBAN) başlıkla birlikte donuk


def _toplam_ve_notlar(ws, satir: int, ilk: int, satirlar: list[dict[str, object]], dil: str, stil: RaporStili) -> int:  # type: ignore[no-untyped-def]
    """Para birimi toplamları (bir boş satırdan sonra, TRY önde), koşullu tutar renkleri ve notlar. Son yazılan satırı döner."""
    m = ISLEM[dil]
    satir += 1
    birimler = para_birimi_sirasi({str(s["paraBirimi"]) for s in satirlar})
    for pb in birimler:
        satir += 1
        toplam = _toplamlar(satirlar, pb)
        ws.cell(row=satir, column=1, value=METIN[dil]["toplam_pb"].format(pb=pb))
        ws.cell(row=satir, column=5, value=pb)
        for alan, sutun in _TOPLAM_SUTUNLARI.items():
            deger = toplam[alan]
            ws.cell(row=satir, column=sutun, value=None if deger is None else tutar_degeri(duz_yaz(deger)))
        satir_bicimle(ws, satir, _TURLER, stil)
        toplam_satiri(ws, satir, len(_TURLER), stil)
        ws.cell(row=satir, column=1).alignment = Alignment(horizontal="left", vertical="center")  # etiket dar A'dan sağa taşsın
    tutar_renkleri(ws, f"I{ilk}:R{satir} T{ilk}:T{satir} V{ilk}:W{satir}", f"W{ilk}:W{satir}")
    kapsam = ", ".join(m["kapsam"].format(pb=pb, bulunan=sum(1 for s in satirlar if s["paraBirimi"] == pb and s["bankaTutari"] is not None),
                                          toplam=sum(1 for s in satirlar if s["paraBirimi"] == pb)) for pb in birimler)
    for metin in (m["banka_notu"], m["kapsam_notu"].format(kapsam=kapsam), m["sira_notu"]):  # D'den: A–C her kâğıtta tekrar eder
        satir += 1
        ws.cell(row=satir, column=_NOT_SUTUNU, value=metin).font = stil.not_yazisi
    return satir


def _okunamayanlar(ws, satir: int, hatalar: list[dict[str, object]], m: dict[str, str], stil: RaporStili) -> None:  # type: ignore[no-untyped-def]
    """Okuyucunun okuyamadığı satırlar (mutabakata girmedi): başlık ve her biri numarası + nedeniyle. Numarası olmayan (dosya
    düzeyi) neden olduğu gibi yazılır."""
    if not hatalar:
        return
    satir += 2
    ws.cell(row=satir, column=_NOT_SUTUNU, value=m["okunamayan_baslik"]).font = stil.kalin
    for hata in hatalar:
        satir += 1
        no = int(hata.get("satirNo") or 0)  # type: ignore[call-overload]
        metin = m["okunamayan_satir"].format(no=no, neden=hata["neden"]) if no > 0 else str(hata["neden"])
        ws.cell(row=satir, column=_NOT_SUTUNU, value=metin).font = stil.govde
