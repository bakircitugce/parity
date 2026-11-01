"""
Mutabakat okuma sorguları — günün çalıştırma özeti, sonuç satırları, dosyaları ve seçimleri.

Ekran adresleri (api.py) ile rapor ve kanıt paketi (rapor/) AYNI sorguları kullanır: ekranda görülen ile raporda yazan
iki ayrı hesaptan çıkmasın. Tutarlar düz metindir ("1234.56"), boş olan None.
Nedenin ve kaynak hücrenin cümlesi istenen dildedir (aciklama.py); Türkçe neden kayıttaki cümledir.
Farkın izi (T-126): FARK satırına "farkinIzi" eklenir — günün ekstresinin hareketlerinden (ekstre_hareket) farkı açıklayan hareket
(fark_izi.py; cümle aciklama.py). Hareketler çalıştırmanın toleransıyla aranır; öteki satırlarda None.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import psycopg

from ..aciklama import dil_sec, metin, yaz
from ..aciklama_uyari import eski_kaydi_coz
from ..para import duz_yaz
from .fark_izi import HAREKET_SINIRI, IzHareketi, aranan_fark, iz_bul
from .gun import Gun
from .karsilastirma import tbase_sap_farki


def tutar_metni(tutar: object) -> str | None:
    return None if tutar is None else duz_yaz(tutar)  # type: ignore[arg-type]


# T-171: "T-Base ≠ SAP" kararının SQL eşi (karsilastirma.tbase_sap_farki ile aynı: |T-Base − SAP| > ÇALIŞTIRMANIN toleransı; biri boşsa
# farklı değil). Kayıttaki kapanışlardan kurulur: T-171'den önceki çalıştırmalara da uygulanır. Takma adlar: m = mutabakat,
# c = mutabakat_calismasi (sorgu ikisini de bağlamalı). Eşlik testi: test_tbase_sap_ekstresiz_api.py test_sql_sayimi_ile_satir_karari_…
TBASE_SAP_AYRI = ("(m.tbase_kapanis IS NOT NULL AND m.sap_kapanis IS NOT NULL AND "
                  "abs(m.tbase_kapanis - m.sap_kapanis) > COALESCE(NULLIF(c.ayarlar ->> 'tolerans', '')::numeric, 0))")

# 🔴 T-147 (ürün sahibi 04.10 gece): payroll hesabı — ekstresi gelmemiş, hesap listesinde ay sonu istisnası işaretli — motorun kodu
# ekstre_yok kalır, ekranda PAYROLL yazar ve İNCELENECEK de AÇIK da sayılmaz (banka bu hesaba ekstre göndermez). Kural tek yerde:
# ekranın payrollMu'su (arayuz/src/gun/sonuclar.ts) ile aynı; günün özeti, liste, takvim, Bana gelenler ve Pano buradan sayar.
# 🔴 T-171 (05.10.2026): T-Base ≠ SAP olan payroll da "payroll" sayılıyordu (incelenecek 0, gri rozet) — artık sayılmaz, incelenecektir;
# rozeti yine PAYROLL'dur (payroll_hesabi_mi).
# T-175 (06.10.2026, ürün sahibi: "önerdiğin gibi"): T-Base ya da SAP'ı BOŞ payroll da payroll sayılmaz — kayıt eksik, incelenecektir.
# T-174 (aynı karar): kayıtları tutmayan payroll ay sonunda da AÇIKTIR (ay_sonu.acik_hesap_mi — payroll_kayitlari_tutuyor, aynı kural).
PAYROLL_KOSULU = (f"m.sonuc = 'ekstre_yok' AND h.ay_sonu_istisnasi AND m.tbase_kapanis IS NOT NULL AND m.sap_kapanis IS NOT NULL "
                  f"AND NOT {TBASE_SAP_AYRI}")


def payroll_hesabi_mi(sonuc: object, istisna: object) -> bool:
    """Payroll HESABI (rozet PAYROLL): ekstre yok + listede işaretli — T-Base ≠ SAP olsa da (arayuz payrollHesabiMi)."""
    return sonuc == "ekstre_yok" and bool(istisna)


def payroll_mu(sonuc: object, istisna: object, *, tbase_sap_ayri: bool, bakiye_bos: bool) -> bool:
    """Bir sonuç satırı sayımda payroll mu (PAYROLL_KOSULU'nun Python'daki aynısı): payroll hesabı VE kayıtları tutuyor — T-Base ≠ SAP
    değil (T-171) VE T-Base ile SAP'ın ikisi de dolu (T-175). Bayraklar adla verilir (varsayılanı yok): unutan çağıran kayıtları tutmayan
    payroll'u sessizce "payroll" saymasın."""
    return payroll_hesabi_mi(sonuc, istisna) and not tbase_sap_ayri and not bakiye_bos


def payroll_kayitlari_tutuyor(tbase: Decimal | None, sap: Decimal | None, tolerans: Decimal) -> bool:
    """T-174 / T-175: payroll hesabının kayıtları tutuyor mu — T-Base ile SAP'ın ikisi de var ve farkları çalıştırmanın toleransının
    içinde (karsilastirma.tbase_sap_farki). Tutmuyorsa (farklı ya da biri boş) payroll günde incelenecek, ay sonunda açıktır
    (ay_sonu.acik_hesap_mi). SQL eşi: PAYROLL_KOSULU'nun T-Base / SAP koşulları."""
    return tbase is not None and sap is not None and tbase_sap_farki(tbase, sap, tolerans) is None


def payroll_bos_bakiye(sonuc: object, istisna: object, tbase: object, sap: object) -> list[str] | None:
    """T-175: payroll hesabında (payroll_hesabi_mi) T-Base ya da SAP boşsa boş taraflar, motorun "bakiye boş" sırasıyla ("sap",
    "tbase"); payroll değilse ya da ikisi de doluysa None. Kayıttaki kapanışlardan kurulur: T-175'ten önceki çalıştırmalara da uygulanır.
    Bilinen sınır (satir_tbase_sap_farki ile aynı): iki T-Base satırlı hesapta kayıttaki kapanış ilk satırdandır."""
    if not payroll_hesabi_mi(sonuc, istisna):
        return None
    bos = [ad for ad, deger in (("sap", sap), ("tbase", tbase)) if deger is None]
    return bos or None


def satir_tbase_sap_farki(sonuc: object, ayrinti: object, tbase: Decimal | None, sap: Decimal | None, tolerans: Decimal) -> Decimal | None:
    """T-171: bankayla karşılaştırılamayan satırda (OK ve FARK dışı) T-Base − SAP, toleransı aşıyorsa (karsilastirma.tbase_sap_farki);
    öteki satırlarda ve mükerrer raporda (hangi T-Base satırı bilinmez) None. Kayıttaki kapanışlardan ve çalıştırmanın toleransından
    kurulur — T-171'den önceki çalıştırmalarda da çalışır (motorun yeni yazdığı fark_tbase_sap'a bakmaz). Bilinen sınır: iki T-Base
    satırlı ekstresiz hesapta kayıttaki kapanış ilk satırdandır (motor o satıra fark yazmaz; burada ilk satırla karar verilir)."""
    if sonuc in ("ok", "fark") or (isinstance(ayrinti, Mapping) and ayrinti.get("kod") == "mukerrer_rapor"):
        return None
    return tbase_sap_farki(tbase, sap, tolerans)


def calisma_sayilari(bag: psycopg.Connection, calisma: int) -> tuple[dict[str, int], int]:
    """Çalıştırmanın sonuç koduna göre HAM sayıları (motorun kodu) ve payroll sayısı (sayilar['ekstre_yok']'un içindedir)."""
    sayilar = dict(bag.execute("SELECT sonuc, count(*) FROM mutabakat WHERE calisma_id = %s GROUP BY sonuc", (calisma,)).fetchall())
    payroll = bag.execute(f"SELECT count(*) FROM mutabakat m JOIN hesap h ON h.id = m.hesap_id JOIN mutabakat_calismasi c ON c.id = m.calisma_id "
                          f"WHERE m.calisma_id = %s AND {PAYROLL_KOSULU}", (calisma,)).fetchone()[0]
    return sayilar, int(payroll)


_OZET = ("SELECT c.id, c.baslatildi, c.rapor_dosyasi, c.uyarilar, c.ayarlar, k.kullanici_adi, c.baslatan_ad_soyad FROM mutabakat_calismasi c "
          "LEFT JOIN kullanici k ON k.id = c.baslatan_id ")


def calisma_ozeti(bag: psycopg.Connection, gun: Gun) -> dict[str, object] | None:
    """Günün geçerli çalıştırmasının özeti; yoksa None."""
    return _ozet(bag, bag.execute(_OZET + "WHERE c.sirket_id = %s AND c.tarih = %s AND c.durum = 'gecerli'",
                                  (gun.sirket_id, gun.tarih)).fetchone())


def calismanin_ozeti(bag: psycopg.Connection, calisma: int) -> dict[str, object] | None:
    """Numarası verilen çalıştırmanın özeti (geçerli olsun olmasın; T-106 eski kapanışın raporu); yoksa None. Biçim calisma_ozeti'ninki."""
    return _ozet(bag, bag.execute(_OZET + "WHERE c.id = %s", (calisma,)).fetchone())


def _ozet(bag: psycopg.Connection, satir: tuple | None) -> dict[str, object] | None:
    if satir is None:
        return None
    kimlik, zaman, rapor, uyarilar, ayarlar, baslatan, baslatan_ad_soyad = satir
    sayilar, payroll = calisma_sayilari(bag, kimlik)
    # T-88: T-96'dan önceki kalıpsız uyarı kalıbına çözülür (cümle aynı kalır): İngilizce ekran ve rapor eski günü de kendi dilinde yazar.
    # T-89: "baslatanAdSoyad" çalıştıranın çalıştırma anındaki ad soyadı (boş: eski kayıt ya da adı yoktu); "baslatan" kimliktir (kullanıcı adı)
    return {"id": kimlik, "baslatildi": zaman.isoformat(), "baslatan": baslatan or "", "baslatanAdSoyad": baslatan_ad_soyad, "raporDosyasi": rapor,
            "uyarilar": None if uyarilar is None else [eski_kaydi_coz(u) for u in uyarilar], "ayarlar": ayarlar, "sayilar": sayilar,
            "payroll": payroll}  # T-147: sayilar ham (motorun kodu); payroll ekstre_yok'un içinde, incelenecek sayılmaz


def neden_metni(sebep: str, ayrinti: dict[str, object], dil: str) -> str:
    """Türkçede kayıttaki cümle; başka dilde kod ve değerlerden kurulan cümle (kodsuz eski satırda kayıttaki cümle)."""
    return sebep if dil == "tr" or not ayrinti.get("kod") else metin(ayrinti, dil)


# notlu OK nedenleri → kısa not kodu (aciklama.py); zincir kesik 04.10.2026, hafta sonu / tatil arası T-172 (05.10.2026)
_NOTLAR = {"ok_dogrulanamadi": "not_dogrulanamadi", "ok_ilk_gun": "not_ilk_gun", "ok_zincir_kesik": "not_zincir_kesik",
           "ok_hafta_sonu": "not_hafta_sonu", "ok_anlik": "not_anlik"}  # ok_anlik: P1 01.11.2026, günün sonundan önceki anın bakiyesi


def not_metni(ayrinti: dict[str, object], dil: str) -> str | None:
    """Notlu OK'ın kısa notu (T-119): üç tutar eşit ama zincir kesikse, hafta sonu / tatil arasında açılış önceki kapanışı tutmuyorsa
    (T-172), ekstre zinciri doğrulanamadıysa ya da ilk günse OK rozetinin altında görünür; öteki sonuçlarda None (neden zaten görünür)."""
    kod = _NOTLAR.get(str(ayrinti.get("kod") or ""))
    return metin({"kod": kod, "degerler": ayrinti.get("degerler") or {}}, dil) if kod else None


def calismanin_toleransi(bag: psycopg.Connection, calisma: int) -> Decimal:
    """Çalıştırmanın kendi toleransı (ayar özetinden; güncel ayardan değil — sonuç hangi toleransla çıktıysa iz de onunla aranır).
    Yazılmamış eski çalıştırmada 0,00."""
    satir = bag.execute("SELECT ayarlar ->> 'tolerans' FROM mutabakat_calismasi WHERE id = %s", (calisma,)).fetchone()
    return Decimal(satir[0]) if satir and satir[0] else Decimal("0.00")


def farkin_izi(bag: psycopg.Connection, ekstre_id: int | None, tutmayan: str, banka_sap: Decimal | None, banka_tbase: Decimal | None,
               tolerans: Decimal, dil: str) -> dict[str, object] | None:
    """FARK satırının izi (T-126): {"durum": tek|cift|yok, "hareketler": [[hareket], …] (tek: her grup tek aday; cift: ikililer; yok: boş),
    "aciklama": dildeki cümle}. Hareketler karşılaştırmada kullanılan ekstreninkiler (mutabakat.ekstre_id → ekstre_hareket); tutarı
    arananı tutanlar önde, sonra belge sırası, en çok HAREKET_SINIRI: çok hareketli günde sınır eşleşmeyi düşürmez. Ekstresi olmayan
    satırda (eski kayıt) hiç hareket taranmaz ve "yok" (0 hareket) denir. Aranan tutar kurulamazsa (tutmayan boş) None."""
    aranan = aranan_fark(tutmayan, banka_sap, banka_tbase)
    if aranan is None:
        return None
    hareketler = [] if ekstre_id is None else [IzHareketi(tarih, tutar, aciklama, referans) for tarih, tutar, aciklama, referans in bag.execute(
        "SELECT islem_tarihi, tutar, aciklama, referans FROM ekstre_hareket WHERE ekstre_id = %s "
        "ORDER BY (abs(tutar - %s) <= %s) DESC, sira LIMIT %s", (ekstre_id, aranan, tolerans, HAREKET_SINIRI)).fetchall()]
    iz = iz_bul(tutmayan, aranan, hareketler, tolerans)
    return {"durum": iz.durum, "hareketler": [[h.kayit() for h in grup] for grup in iz.gruplar], "aciklama": metin(iz.ayrinti(), dil)}


def sonuc_satirlari(bag: psycopg.Connection, calisma: int, dil: str = "tr") -> list[dict[str, object]]:
    """Çalıştırmanın hesap sonuçları, beklenen hesap listesi sırasıyla, kaynaklarıyla; neden ve hücre `dil`de.
    Hesabın adı çalıştırma anındaki kayıttan (hesap_adi); göç 0010'dan eski satırda güncel addan (GPT S7).
    "not" (T-119): notlu OK'ın kısa notu — zincir kesik / zincir doğrulanamadı / ilk gün; öteki sonuçlarda None.
    "kaynak": raporSatiri · ekstreDosyasi · kapanisHucresi · sube · sapHesapNo · epostaKonusu (T-41) ve T-116 standart Excel'in
    "Daily Transactions" sütunları için: bankaMetni (T-Base'in yazdığı banka adı; rapor satırı yoksa ""), tbaseAcilis / sapAcilis
    (dökümün Begin Amount'ları, düz metin; düz düzende ya da boş hücrede None), postaGondericisi (hesap listesindeki ekstre
    göndericisi — "Mail ile talep ediliyor: <gönderici>" satırı; yoksa ""), standartBankaYazisi (hesap listesinde bu hesap için
    sabitlenen "Banka" yazısı — Tuğçe'nin hep yazdığı metin, göç 0026; rapor doluysa onu olduğu gibi yazar; yoksa "").
    "farkinIzi" (T-126): FARK satırında farkı açıklayan hareket(ler) ve dildeki cümle (farkin_izi); öteki satırlarda None.
    "tbaseSapFarki" (T-171): bankayla karşılaştırılamayan satırda T-Base ≠ SAP ise T-Base − SAP (düz metin; satir_tbase_sap_farki) — alan
    YALNIZ o durumda vardır (öteki satırlarda hiç yok: ekranın eski cevapla davranışı ve sözleşme dosyaları değişmez).
    "bosBakiye" (T-175): payroll hesabında T-Base ya da SAP boşsa boş taraflar (["sap"], ["tbase"] ya da ikisi; payroll_bos_bakiye) —
    alan yine YALNIZ o durumda vardır."""
    dil = dil_sec(dil)
    tolerans = calismanin_toleransi(bag, calisma)
    satirlar = bag.execute(
        "SELECT COALESCE(m.hesap_adi, h.kisa_ad), h.iban, m.para_birimi, m.sonuc, m.sap_kapanis, m.tbase_kapanis, m.banka_kapanis, m.fark_banka_sap, "
        "m.fark_banka_tbase, m.fark_tbase_sap, m.tutmayan, m.sebep, m.ayrinti, r.satir_no, d.ad, e.kaynak -> 'kapanis', "
        "b.ad, r.sube_metni, r.sap_hesap_no, ep.konu, h.ay_sonu_istisnasi, r.banka_metni, r.tbase_acilis, r.sap_acilis, h.posta_gondericisi, "
        "h.standart_banka_yazisi, m.ekstre_id "
        "FROM mutabakat m "
        "JOIN hesap h ON h.id = m.hesap_id JOIN banka b ON b.id = h.banka_id LEFT JOIN tbase_rapor_satiri r ON r.id = m.tbase_satiri_id "
        "LEFT JOIN ekstre e ON e.id = m.ekstre_id LEFT JOIN dosya d ON d.id = e.dosya_id "
        "LEFT JOIN eposta ep ON ep.dosya_id = d.ust_dosya_id WHERE m.calisma_id = %s ORDER BY h.id",
        (calisma,)).fetchall()
    sonuc = []
    for (ad, iban, pb, durum, sap, tbase, banka, f1, f2, f3, tutmayan, sebep, ayrinti, rapor_satiri, ekstre_dosyasi, hucre, banka_adi, sube,
         sap_no, konu, istisna, banka_metni, tbase_acilis, sap_acilis, gonderici, banka_yazisi, ekstre_id) in satirlar:
        tbase_sap = satir_tbase_sap_farki(durum, ayrinti, tbase, sap, tolerans)  # T-171: çalıştırmanın toleransıyla
        bos = payroll_bos_bakiye(durum, istisna, tbase, sap)  # T-175
        sonuc.append({
            **({"tbaseSapFarki": duz_yaz(tbase_sap)} if tbase_sap is not None else {}),
            **({"bosBakiye": bos} if bos else {}),
            "hesap": {"ad": ad or iban, "iban": iban, "paraBirimi": pb, "banka": banka_adi}, "sonuc": durum,
            "istisna": bool(istisna),  # T-114: listede ay sonu istisnası işaretli hesap (payroll); ekran "ekstre yok"u gri "beklenmez" gösterir
            "sap": tutar_metni(sap), "tbase": tutar_metni(tbase), "banka": tutar_metni(banka),
            "farklar": {"bankaSap": tutar_metni(f1), "bankaTbase": tutar_metni(f2), "tbaseSap": tutar_metni(f3)},
            "tutmayan": tutmayan, "sebep": neden_metni(sebep, ayrinti, dil), "not": not_metni(ayrinti, dil),  # T-119 notlu OK
            # T-126 farkın izi: yalnız FARK satırında (hareketler karşılaştırmada kullanılan ekstreden; tolerans çalıştırmanın)
            "farkinIzi": farkin_izi(bag, ekstre_id, tutmayan, f1, f2, tolerans, dil) if durum == "fark" else None,
            # T-41: rapor satırının şubesi ve SAP hesap no'su (T-Base dökümünden), ekstrenin geldiği e-postanın konusu (Tuğçe'nin "Banka" sütunu)
            "kaynak": {"raporSatiri": rapor_satiri, "ekstreDosyasi": ekstre_dosyasi,
                       "kapanisHucresi": yaz("hucre", {"satir": hucre[0], "sutun": hucre[1]}, dil) if hucre else None,
                       "sube": sube or "", "sapHesapNo": sap_no or "", "epostaKonusu": konu,
                       # T-116: standart Excel bankayı T-Base'in metniyle, açılışları dökümden, "Mail ile talep ediliyor"u göndericiyle yazar
                       "bankaMetni": banka_metni or "", "tbaseAcilis": tutar_metni(tbase_acilis), "sapAcilis": tutar_metni(sap_acilis),
                       "postaGondericisi": gonderici or "",
                       "standartBankaYazisi": banka_yazisi or ""},  # hesap listesinde sabitlenen "Banka" yazısı (göç 0026)
        })
    return sonuc


def gun_dosyalari(bag: psycopg.Connection, gun: Gun) -> list[dict[str, object]]:
    """Günün dosyaları (içeriksiz): ad, tür, biçim, boyut, özet, kim, ne zaman."""
    satirlar = bag.execute(
        "SELECT d.id, d.ad, d.bicim, d.tur, d.boyut, d.ozet, g.eklendi, u.kullanici_adi FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id "
        "LEFT JOIN kullanici u ON u.id = d.yukleyen_id WHERE g.sirket_id = %s AND g.tarih = %s ORDER BY g.eklendi, d.id",
        (gun.sirket_id, gun.tarih)).fetchall()
    return [{"id": k, "ad": a, "bicim": b, "tur": t, "boyut": s, "ozet": o, "eklendi": e.isoformat(), "yukleyen": y or ""}
            for k, a, b, t, s, o, e, y in satirlar]


def secimler(bag: psycopg.Connection, gun: Gun) -> list[dict[str, object]]:
    satirlar = bag.execute(
        "SELECT s.iban, s.dosya_id, f.ad, u.kullanici_adi, s.aciklama FROM gun_secimi s JOIN dosya f ON f.id = s.dosya_id "
        "LEFT JOIN kullanici u ON u.id = s.secen_id WHERE s.sirket_id = %s AND s.tarih = %s ORDER BY s.iban", (gun.sirket_id, gun.tarih)).fetchall()
    return [{"iban": i, "dosyaId": d, "dosya": a, "secen": k or "", "aciklama": c} for i, d, a, k, c in satirlar]


def genis_excel_yalniz_yonetici(bag: psycopg.Connection) -> bool:
    """Ayar: ayrıntılı (geniş) Excel'i — günün mutabakat raporunu — yalnız yönetici mi indirebilir (T-116 2. adım, göç 0025)?
    Ekranın gün gövdesi (api.py: kartı gizler) ve raporun indirme ucu (rapor/api.py: 403) AYNI yerden okur; ikisi ayrışmasın.
    Tek sorgu, kilitsiz: bayrak sonucu etkilemez, çalıştırmanın ayar özetine girmez."""
    return bool(bag.execute("SELECT genis_excel_yalniz_yonetici FROM ayarlar").fetchone()[0])


def ay_raporu_yalniz_yonetici(bag: psycopg.Connection) -> bool:
    """Ayar: ayın Excel raporunu yalnız yönetici mi indirebilir (T-155, göç 0031; varsayılan kapalı = herkes)? Aylık sayfasının
    gövdesi (ay_api.py: düğmeyi gizler) ve raporun indirme ucu (rapor/api.py: 403) AYNI yerden okur; ikisi ayrışmasın."""
    return bool(bag.execute("SELECT ay_raporu_yalniz_yonetici FROM ayarlar").fetchone()[0])
