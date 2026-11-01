"""
Okuma önizlemesi (T-19) — GET /api/gunler/{tarih}/okuma?dil=tr|en

Günün dosyalarından ne okunduğunu, karşılaştırmayı çalıştırmadan gösterir:
- her dosyanın türü ve biçimi; rapordan satır sayısı, tarihleri ve okunamayan satırları;
- her ekstreden banka, IBAN, listedeki hesap, tarih, para birimi, açılış, kapanış (belgedeki hücresiyle), hareket sayısı
  ve üç doğrulama denetimi (açıklamaları `dil`de);
- hiç okunamayan dosyanın nedeni (kod ve açıklama; ekran kodu kendi dilinde başlığa çevirir);
- hesaba bağlanamayan ekstreler (`eslesmeyenler`, T-48): hesap no, banka, para birimi, tarih, kapanış, neden (listede yok /
  birden çok aday) — karşılaştırmaya girmez, ekranda "eşleşmedi" olarak görünür;
- çok hesaplı belgede okunamayan hesaplar (`kismi`, T-122): hesap (IBAN ya da hesap no, tamamı) ve kısaltılmışı (uyarıyla aynı yazım),
  satır, kod, okuyucunun nedeni — ekran "N hesap: M okundu, K okunamadı" notu ve hesap başına satır yazar.
Aynı hesap-gün için birden çok dosyada ekstre varsa `catismalar` adayları ve insanın seçimiyle döner (seçim ekranı bunu
kullanır; sunucudaki seçim kuralıyla aynı: o gün, o IBAN, en az iki ayrı dosya). EN_SON_EKSTRE açıkken (T-196) adaylarda e-postanın
gönderim zamanı (`zaman`), çatışmada Parity'nin önerisi (`onerilen`) ve aynı kapanışlı çatışmada kendiliğinden esas alınanlar
(`otomatikSecimler`); kapalıyken bu alanlar HİÇ yok (gövde bugünküyle birebir).
İşlem mutabakatı açıkken (T-42a) her dosyada `islemListesi`: okunmuş T-Base vadeli listesinin özeti (okunan satır sayısı, listenin günü,
satır hataları — islem_sorgular.liste_ozeti), vadeli listesi olmayan ya da okunamayan dosyada null; kapalıyken alan hiç yok.
Çalıştırmayla AYNI okuma yolundan geçer (okuma.py). İş verisine hiçbir şey yazmaz (yalnız okuma önbelleğine — T-58, iş verisi değil);
oturum açmış herkes görebilir.
"""

from __future__ import annotations

from datetime import date

import psycopg
from fastapi import APIRouter, Depends

from .. import en_son_ekstre_ayari, ilerleme, islem_ayari
from ..aciklama import dil_sec, yaz
from ..para import duz_yaz
from ..sirketler import gunu_coz
from ..veritabani import baglanti
from . import saklama
from .en_son_ekstre import belge_zamanlari, oneriler
from .gun import Gun
from .islem_sorgular import liste_ozeti
from .kapsam import GunBelgesi, hesap_kisalt
from .karsilastirma import ayni_kapanis
from ..okuyucular.ekstre import Ekstre
from .okuma import GunOkumasi, OkunanDosya, gunu_oku

yonlendirici = APIRouter()


def _ekstre(sira: int, belge: GunBelgesi, hesaplar: dict[str, str], dil: str) -> dict[str, object]:
    e, hucre = belge.ekstre, belge.ekstre.kaynaklar.get("kapanis")
    return {
        "sira": sira, "banka": e.banka, "iban": e.iban, "hesap": hesaplar.get(e.iban), "tarih": e.tarih.isoformat(),
        "paraBirimi": e.para_birimi, "acilis": None if e.acilis is None else duz_yaz(e.acilis), "kapanis": duz_yaz(e.kapanis),
        "hareketSayisi": len(e.hareketler), "okuyucu": e.okuyucu,
        "kapanisHucresi": yaz("hucre", {"satir": hucre.satir, "sutun": hucre.sutun}, dil) if hucre else _kural_metni(e, dil),
        "bakiyeKaynagi": e.bakiye_kaynagi,  # T-118: belge · onceki_gun · sifir (hareketsiz_belge: çözülmedi, OKUNAMADI)
        "dogrulama": belge.dogrulama.sonuc,
        "denetimler": [{"ad": d.ad, "durum": d.durum, "aciklama": d.metin(dil)} for d in belge.dogrulama.denetimler],
    }


def _kural_metni(e: Ekstre, dil: str) -> str | None:
    """T-118: bankanın bakiyesi ekstreden değil kuraldansa, hücre yerine kuralın cümlesi (ekran "satır x, sütun y" yerine bunu yazar)."""
    if e.bakiye_kaynagi not in ("onceki_gun", "sifir"):
        return None
    return yaz(f"bakiye_kaynagi_{e.bakiye_kaynagi}", {"tarih": e.bakiye_kaynagi_tarihi.isoformat()} if e.bakiye_kaynagi_tarihi else {}, dil)


def _dosya(d: OkunanDosya, tarih: date, hesaplar: dict[str, str], dil: str) -> dict[str, object]:
    rapor = None if d.rapor is None else {
        "satirSayisi": len(d.rapor.satirlar), "gununSatiri": sum(1 for s in d.rapor.satirlar if s.tarih == tarih),
        "tarihler": sorted({s.tarih.isoformat() for s in d.rapor.satirlar}),
        "hatalar": [{"satirNo": h.satir_no, "neden": h.neden, "kod": h.kod} for h in d.rapor.hatalar],
    }
    govde: dict[str, object] = {
        "id": d.dosya_id, "ad": d.ad, "tur": d.tespit.tur, "bicim": d.tespit.bicim, "uyarilar": list(d.tespit.uyarilar),
        "rapor": rapor, "ekstreler": [_ekstre(sira, b, hesaplar, dil) for sira, b in d.belgeler],
        "eslesmeyenler": [{"sira": e.sira, "hesapNo": e.ekstre.hesap_no or e.ekstre.iban, "banka": e.ekstre.banka, "tarih": e.ekstre.tarih.isoformat(),
                           "paraBirimi": e.ekstre.para_birimi, "kapanis": duz_yaz(e.ekstre.kapanis), "durum": e.durum, "adaylar": list(e.adaylar)}
                          for e in d.eslesmeyenler],  # T-48: hesaba bağlanamayan ekstreler (insana düşer); IBAN'lı ama bağlanamayan (para birimi yok, listede yok — T-52) belgede kimlik IBAN'dır
        "kismi": [{"hesap": k.hesap, "hesapKisa": hesap_kisalt(k.hesap), "satir": k.satir, "kod": k.kod, "neden": k.neden} for k in d.kismi],  # T-122
        "hata": None if d.hata is None else {"kod": d.hata[0], "neden": d.hata[1]}}
    if islem_ayari.acik_mi():  # T-42a: çalıştırmayla aynı bayrakla okundu (okuma.gunu_oku)
        govde["islemListesi"] = (liste_ozeti(d.islem) if d.islem is not None
                                 else liste_ozeti(d.doviz, "doviz") if d.doviz is not None else None)  # T-42c
    return govde


def _catismalar(okuma: GunOkumasi, tarih: date, hesaplar: dict[str, str], secim: dict[str, int]) -> list[dict[str, object]]:
    gruplar: dict[str, list[tuple[int, GunBelgesi]]] = {}
    for dosya_id, _, belge in okuma.belgeler():
        if belge.ekstre.tarih == tarih:
            gruplar.setdefault(belge.ekstre.iban, []).append((dosya_id, belge))
    return [{"iban": iban, "hesap": hesaplar.get(iban), "secilen": secim.get(iban),
             "adaylar": [{"dosyaId": d, "dosya": b.dosya, "kapanis": duz_yaz(b.ekstre.kapanis), "dogrulama": b.dogrulama.sonuc}
                         for d, b in adaylar]}
            for iban, adaylar in sorted(gruplar.items())
            if len({d for d, _ in adaylar}) > 1 and not ayni_kapanis(tuple(b for _, b in adaylar))]  # aynı kapanışlı kopyalar çatışma değil (T-52)


def _en_son_ekstre(bag: psycopg.Connection, okuma: GunOkumasi, tarih: date, secim: dict[str, int],
                   catismalar: list[dict[str, object]]) -> dict[str, object]:
    """T-196 (yalnız EN_SON_EKSTRE açıkken): çatışan adaylara e-postanın gönderim zamanı ve `onerilen` (en son gönderilen; zamanı
    bilinmeyen aday varsa None) eklenir; aynı kapanışlı çatışmada kendiliğinden esas alınanlar `otomatikSecimler`de (çalıştırmayla AYNI
    kural: en_son_ekstre.otomatik_secim). Kapalıyken çağrılmaz: gövde bugünküyle birebir."""
    zamanlar = belge_zamanlari(bag, [d for d, _, _ in okuma.belgeler()])
    oneriler_ = {o.iban: o for o in oneriler(okuma, tarih, zamanlar)}
    for c in catismalar:
        oneri = oneriler_.get(str(c["iban"]))
        c["onerilen"] = oneri.dosya_id if oneri else None
        for a in c["adaylar"]:  # type: ignore[union-attr]
            zaman = zamanlar.get(int(a["dosyaId"]))  # type: ignore[index]
            a["zaman"] = zaman.isoformat() if zaman else None  # type: ignore[index]
    return {"otomatikSecimler": [{"iban": o.iban, "dosyaId": o.dosya_id, "adaySayisi": o.aday_sayisi}
                                 for o in oneriler_.values() if o.otomatik and o.iban not in secim]}


@yonlendirici.get("/api/gunler/{tarih}/okuma")
def gunun_okumasi(dil: str = "tr", gun: Gun = Depends(gunu_coz), bag: psycopg.Connection = Depends(baglanti)) -> dict[str, object]:
    dil = dil_sec(dil)
    ilerleme.basla(gun, "okuma")  # T-59
    try:
        okuma = gunu_oku(bag, gun)
    finally:
        ilerleme.bitir(gun)
    hesaplar = {h.iban: h.ad for h in saklama.beklenen_hesaplar(bag, gun.sirket_id)}
    secim = dict(bag.execute("SELECT iban, dosya_id FROM gun_secimi WHERE sirket_id = %s AND tarih = %s", (gun.sirket_id, gun.tarih)).fetchall())
    catismalar = _catismalar(okuma, gun.tarih, hesaplar, secim)
    ek = _en_son_ekstre(bag, okuma, gun.tarih, secim, catismalar) if en_son_ekstre_ayari.acik_mi() else {}
    return {**gun.disari(), "dosyalar": [_dosya(d, gun.tarih, hesaplar, dil) for d in okuma.dosyalar], "catismalar": catismalar, **ek}
