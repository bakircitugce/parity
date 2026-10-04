"""
Sabah toplama paneli (T-33) — GET /api/gunler/{tarih}/toplama?dil=tr|en

Günün ekranında banka başına satır: bu şirketin o bankadaki BEKLENEN hesapları, kaçının ekstresi OKUNDU, kaçı EKSİK, kaçı
ÇELİŞEN (aynı hesap-gün için farklı kapanışlı birden çok belge, seçim yapılmamış). "Bankanın e-postası bulundu" ile "bütün
hesapları okundu" AYRI durumlardır (GPT görüşü): e-posta gelmiş ama bir hesabın eki eksik olabilir. Eksik hesaplar için hazır
istek e-postası metni (`dil`de) döner; ekran bir tıkla kopyalar. Her hesap satırı belgenin adını, kapanışı ve okunan hücreyi
taşır (okuma adımıyla aynı kaynak: gunu_oku). Okuma adımıyla aynı yoldan hesaplanır; hiçbir şey yazmaz.
Şirket sınırı T-36'dan gelir: başka şirketin belgesi bu listede yoktur (gün = şirket + tarih).
Hesap listesinde ay sonu istisnası işaretli hesap (T-114: payroll gibi, banka ekstre göndermez) ekstresi gelmediğinde "eksik"
DEĞİL "beklenmez" sayılır: beklenen/eksik sayısına ve istek e-postasına girmez, ekranda gri görünür (ürün sahibi 02.10: "kırmızı boyayıp
hata varmış gibi gösteriyoruz"). Ekstresi gelirse olağan hesap gibi "okundu".
T-134: ayar EKSIK_EKSTRE_TASLAGI açıkken "eksik" hesaplar için Outlook taslakları (.eml) bu panelin AYNI kararından kurulur
(eksik_ekstre_api.py: okumayı toplama_okumasi ile alır, gövdeyi toplama ile kurar); bu gövde bayraktan etkilenmez.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

import psycopg
from fastapi import APIRouter, Depends

from .. import ilerleme
from ..aciklama import dil_sec, yaz
from ..para import duz_yaz
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from .gun import Gun
from .kapsam import GunBelgesi
from .okuma import GunOkumasi, gunu_oku

yonlendirici = APIRouter()

ISTEK_METNI = {
    "tr": ("Sayın {banka} yetkilisi,\n\n{sirket} adına {tarih} gün sonu itibarıyla aşağıdaki hesaplarımızın ekstrelerini e-posta ile "
           "iletebilir misiniz?\n\n{hesaplar}\n\nTeşekkürler."),
    "en": ("Dear {banka} team,\n\nCould you please send the end-of-day statements as of {tarih} for the following accounts of {sirket}?"
           "\n\n{hesaplar}\n\nThank you."),
}


@dataclass(frozen=True)
class HesapSatiri:
    kod: str
    iban: str
    para_birimi: str
    durum: str  # okundu · eksik · celisen · beklenmez (listede işaretli hesap, ekstre gelmedi)
    belgeler: tuple[tuple[int, str, str, str | None], ...]  # (dosya no, görünen ad, kapanış, hücre)


def _tarih_metni(tarih: date, dil: str) -> str:
    return tarih.strftime("%d.%m.%Y") if dil == "tr" else tarih.strftime("%d %b %Y")


def _hucre(b: GunBelgesi, dil: str) -> str | None:
    k = b.ekstre.kaynaklar.get("kapanis")
    if k:
        return yaz("hucre", {"satir": k.satir, "sutun": k.sutun}, dil)
    if b.ekstre.bakiye_kaynagi in ("onceki_gun", "sifir"):  # T-118: bakiye kuraldan — hücre yerine kuralın cümlesi
        t = b.ekstre.bakiye_kaynagi_tarihi
        return yaz(f"bakiye_kaynagi_{b.ekstre.bakiye_kaynagi}", {"tarih": t.isoformat()} if t else {}, dil)
    return None


def toplama_okumasi(bag: psycopg.Connection, gun: Gun) -> GunOkumasi:
    """Toplamanın okuması (T-59 canlı ilerlemesiyle). Eksik ekstre taslakları (T-134) da bu okumadan kurar (eksik_ekstre_api.py)."""
    ilerleme.basla(gun, "okuma")  # T-59
    try:
        return gunu_oku(bag, gun)
    finally:
        ilerleme.bitir(gun)


def toplama(bag: psycopg.Connection, gun: Gun, dil: str, okuma: GunOkumasi | None = None) -> dict[str, object]:
    """Panelin gövdesi; `okuma` verilmezse günün dosyaları burada okunur (verilirse yeniden okunmaz)."""
    okuma = toplama_okumasi(bag, gun) if okuma is None else okuma
    hesaplar = bag.execute(
        "SELECT h.id, h.kisa_ad, h.iban, h.para_birimi, h.posta_gondericisi, h.ay_sonu_istisnasi, b.kod, b.ad, s.ad FROM hesap h JOIN banka b ON b.id = h.banka_id "
        "JOIN sirket s ON s.id = h.sirket_id WHERE h.etkin AND h.sirket_id = %s ORDER BY b.kod, h.id", (gun.sirket_id,)).fetchall()
    secimler = dict(bag.execute("SELECT iban, dosya_id FROM gun_secimi WHERE sirket_id = %s AND tarih = %s", (gun.sirket_id, gun.tarih)).fetchall())
    # Günün belgeleri hesaba (IBAN) göre; yalnız günün tarihli ekstreler
    belgeler: dict[str, list[tuple[int, GunBelgesi]]] = defaultdict(list)
    for dosya_id, _, b in okuma.belgeler():
        if b.ekstre.tarih == gun.tarih:
            belgeler[b.ekstre.iban].append((dosya_id, b))
    # Güne bağlı e-postalar (parçaları güne giren): konu, gönderen, zaman ve hangi dosyaları getirdiği
    epostalar = bag.execute(
        "SELECT e.dosya_id, e.konu, e.gonderen_adres, e.gonderim, array_agg(d.id) FROM gun_dosyasi g JOIN dosya d ON d.id = g.dosya_id "
        "JOIN eposta e ON e.dosya_id = d.ust_dosya_id WHERE g.sirket_id = %s AND g.tarih = %s GROUP BY e.dosya_id, e.konu, e.gonderen_adres, e.gonderim",
        (gun.sirket_id, gun.tarih)).fetchall()
    bankalar: dict[str, dict[str, object]] = {}
    sirket_adi = hesaplar[0][8] if hesaplar else gun.sirket_kodu
    for _, kisa_ad, iban, pb, gonderici, istisna, banka_kodu, banka_adi, _ in hesaplar:
        banka = bankalar.setdefault(banka_kodu, {"kod": banka_kodu, "ad": banka_adi, "hesaplar": [], "gondericiler": set(), "dosyalar": set()})
        for g in gonderici.lower().split("|"):  # hesap listesinin posta_gondericisi kolonu; birden çok yazım "|" ile (Yapı Kredi iki adres)
            if g.strip():
                banka["gondericiler"].add(g.strip())  # type: ignore[union-attr]
        gelen = belgeler.get(iban, [])
        kapanislar = {duz_yaz(b.ekstre.kapanis) for _, b in gelen}
        if not gelen:
            durum = "beklenmez" if istisna else "eksik"
        elif len({d for d, _ in gelen}) > 1 and len(kapanislar) > 1 and iban not in secimler:
            durum = "celisen"
        else:
            durum = "okundu"
        banka["hesaplar"].append(HesapSatiri(kisa_ad or iban, iban, pb, durum,  # type: ignore[union-attr]
                                            tuple((d, b.dosya, duz_yaz(b.ekstre.kapanis), _hucre(b, dil)) for d, b in gelen)))
        banka["dosyalar"].update(d for d, _ in gelen)  # type: ignore[union-attr]
    cikti = []
    for kod in sorted(bankalar):
        banka = bankalar[kod]
        satirlar: list[HesapSatiri] = banka["hesaplar"]  # type: ignore[assignment]
        # Bankanın e-postası: parçaları bu bankanın hesaplarına düşen ya da göndericisi listedeki adresle eşleşen e-postalar
        bankanin_epostalari = [
            {"konu": konu, "gonderen": gonderen, "gonderim": gonderim.isoformat() if gonderim else None}
            for _, konu, gonderen, gonderim, dosyalar in epostalar
            if set(dosyalar) & banka["dosyalar"] or any(g and g in gonderen.lower() for g in banka["gondericiler"])  # type: ignore[operator, union-attr]
        ]
        eksik = [s for s in satirlar if s.durum == "eksik"]
        cikti.append({
            "kod": kod, "ad": banka["ad"], "beklenen": sum(1 for s in satirlar if s.durum != "beklenmez"),
            "okunan": sum(1 for s in satirlar if s.durum == "okundu"), "eksik": len(eksik),
            "celisen": sum(1 for s in satirlar if s.durum == "celisen"), "beklenmez": sum(1 for s in satirlar if s.durum == "beklenmez"),
            "epostaBulundu": bool(bankanin_epostalari), "epostalar": bankanin_epostalari,
            "hesaplar": [{"kod": s.kod, "iban": s.iban, "paraBirimi": s.para_birimi, "durum": s.durum,
                          "belgeler": [{"dosyaId": d, "dosya": ad, "kapanis": k, "hucre": h} for d, ad, k, h in s.belgeler]} for s in satirlar],
            "istekMetni": ISTEK_METNI[dil].format(
                banka=banka["ad"], sirket=sirket_adi, tarih=_tarih_metni(gun.tarih, dil),
                hesaplar="\n".join(f"- {s.kod} — {s.iban} ({s.para_birimi})" for s in eksik)) if eksik else None,
        })
    return {**gun.disari(), "bankalar": cikti, "eslesmeyen": len(okuma.eslesmeyenler()), "okunamayan": len(okuma.okunamayanlar())}


@yonlendirici.get("/api/gunler/{tarih}/toplama")
def gunun_toplamasi(dil: str = "tr", gun: Gun = Depends(gunu_coz), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    return toplama(bag, gun, dil_sec(dil))
