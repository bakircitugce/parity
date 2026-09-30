"""
Mutabakat okuma sorguları — günün çalıştırma özeti, sonuç satırları, dosyaları ve seçimleri.

Ekran adresleri (api.py) ile rapor ve kanıt paketi (rapor/) AYNI sorguları kullanır: ekranda görülen ile raporda yazan
iki ayrı hesaptan çıkmasın. Tutarlar düz metindir ("1234.56"), boş olan None.
Nedenin ve kaynak hücrenin cümlesi istenen dildedir (aciklama.py); Türkçe neden kayıttaki cümledir.
"""

from __future__ import annotations

import psycopg

from ..aciklama import dil_sec, metin, yaz
from ..para import duz_yaz
from .gun import Gun


def tutar_metni(tutar: object) -> str | None:
    return None if tutar is None else duz_yaz(tutar)  # type: ignore[arg-type]


def calisma_ozeti(bag: psycopg.Connection, gun: Gun) -> dict[str, object] | None:
    """Günün geçerli çalıştırmasının özeti; yoksa None."""
    satir = bag.execute(
        "SELECT c.id, c.baslatildi, c.rapor_dosyasi, c.uyarilar, c.ayarlar, k.kullanici_adi FROM mutabakat_calismasi c "
        "LEFT JOIN kullanici k ON k.id = c.baslatan_id WHERE c.sirket_id = %s AND c.tarih = %s AND c.durum = 'gecerli'",
        (gun.sirket_id, gun.tarih)).fetchone()
    if satir is None:
        return None
    kimlik, zaman, rapor, uyarilar, ayarlar, baslatan = satir
    sayilar = dict(bag.execute("SELECT sonuc, count(*) FROM mutabakat WHERE calisma_id = %s GROUP BY sonuc", (kimlik,)).fetchall())
    return {"id": kimlik, "baslatildi": zaman.isoformat(), "baslatan": baslatan or "", "raporDosyasi": rapor,
            "uyarilar": uyarilar, "ayarlar": ayarlar, "sayilar": sayilar}


def neden_metni(sebep: str, ayrinti: dict[str, object], dil: str) -> str:
    """Türkçede kayıttaki cümle; başka dilde kod ve değerlerden kurulan cümle (kodsuz eski satırda kayıttaki cümle)."""
    return sebep if dil == "tr" or not ayrinti.get("kod") else metin(ayrinti, dil)


def sonuc_satirlari(bag: psycopg.Connection, calisma: int, dil: str = "tr") -> list[dict[str, object]]:
    """Çalıştırmanın hesap sonuçları, beklenen hesap listesi sırasıyla, kaynaklarıyla; neden ve hücre `dil`de.
    Hesabın adı çalıştırma anındaki kayıttan (hesap_adi); göç 0010'dan eski satırda güncel addan (GPT S7)."""
    dil = dil_sec(dil)
    satirlar = bag.execute(
        "SELECT COALESCE(m.hesap_adi, h.kisa_ad), h.iban, m.para_birimi, m.sonuc, m.sap_kapanis, m.tbase_kapanis, m.banka_kapanis, m.fark_banka_sap, "
        "m.fark_banka_tbase, m.fark_tbase_sap, m.tutmayan, m.sebep, m.ayrinti, r.satir_no, d.ad, e.kaynak -> 'kapanis', "
        "b.ad, r.sube_metni, r.sap_hesap_no, ep.konu FROM mutabakat m "
        "JOIN hesap h ON h.id = m.hesap_id JOIN banka b ON b.id = h.banka_id LEFT JOIN tbase_rapor_satiri r ON r.id = m.tbase_satiri_id "
        "LEFT JOIN ekstre e ON e.id = m.ekstre_id LEFT JOIN dosya d ON d.id = e.dosya_id "
        "LEFT JOIN eposta ep ON ep.dosya_id = d.ust_dosya_id WHERE m.calisma_id = %s ORDER BY h.id",
        (calisma,)).fetchall()
    sonuc = []
    for ad, iban, pb, durum, sap, tbase, banka, f1, f2, f3, tutmayan, sebep, ayrinti, rapor_satiri, ekstre_dosyasi, hucre, banka_adi, sube, sap_no, konu in satirlar:
        sonuc.append({
            "hesap": {"ad": ad or iban, "iban": iban, "paraBirimi": pb, "banka": banka_adi}, "sonuc": durum,
            "sap": tutar_metni(sap), "tbase": tutar_metni(tbase), "banka": tutar_metni(banka),
            "farklar": {"bankaSap": tutar_metni(f1), "bankaTbase": tutar_metni(f2), "tbaseSap": tutar_metni(f3)},
            "tutmayan": tutmayan, "sebep": neden_metni(sebep, ayrinti, dil),
            # T-41: rapor satırının şubesi ve SAP hesap no'su (T-Base dökümünden), ekstrenin geldiği e-postanın konusu (Tuğçe'nin "Banka" sütunu)
            "kaynak": {"raporSatiri": rapor_satiri, "ekstreDosyasi": ekstre_dosyasi,
                       "kapanisHucresi": yaz("hucre", {"satir": hucre[0], "sutun": hucre[1]}, dil) if hucre else None,
                       "sube": sube or "", "sapHesapNo": sap_no or "", "epostaKonusu": konu},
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
