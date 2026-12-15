"""
Portal olaylarının kaydı (T-220) — iade_portal_olay (göç 0036, 0037); YALNIZ EKLENİR.

Bir kalemin (şirket + SAP referansı) portaldaki hâli SON olayından okunur:
  kaydedildi     → taslak portalda kaydedildi: kalem yeniden DOLDURULMAZ (aynı faturaya iki iade kesilmesin). Sonuç boşsa kişi
                   kendisi bildirmiştir; `parity` ise "Kaydet"e Parity basmış ve portalın mesajını tanımıştır (T-223 toplu kesim).
  kayit_belirsiz → Parity "Kaydet"e basmak üzereydi / bastı ama sonucu doğrulayamadı (T-223). Basmadan ÖNCE yazılır. Kalem, kişi
                   "kaydedilmiş" (→ kaydedildi) ya da "kaydedilmemiş" (→ kaydedilmedi) diyene kadar yeniden DOLDURULMAZ.
  kaydedilmedi   → "Kaydet"ten sonra kişi "kaydedilmedi" dedi ya da Parity son anda basmadı (T-223). Kilitli değil (tek tek doldurulabilir)
                   ama toplu kesime ALINMAZ: form portalda dolu kalmış olabilir, kişi elle kaydedip söylemeyi unutursa mükerrer olmasın.
  geri_alindi    → o bilgi geri alındı: kalem yeniden doldurulabilir (ekranda iz kalmaz; kayıt tabloda durur). İki yoldan yazılır:
                   "portalda kaydettim" geri alınınca (api.py) ya da kişi daha önce doldurulmuş faturanın taslağı olmadığını söyleyip
                   onu toplu kesime yeniden aldığında (T-225, toplu_api.py `siraya-al`); hangisi olduğu denetim kaydındadır.
  dolduruldu / durdu → son doldurma denemesi ve sonucu (tamam · kontrol · eksik · durdu)
Forma yazılan değerler SAKLANMAZ. Kaydetme (commit) ve denetim kaydı çağıranın işidir (api.py, toplu_api.py) — aynı işlemde.

Portalın mesajı (T-223, iade_portal_mesaj — göç 0037): "Kaydet"ten sonra çıkan mesajın kalıbı (kaydedici.mesaj_kalibi). Parity yalnız
kişinin "bu, kaydedildi demek" diye öğrettiği kalıbı tanır; kalıp koda yazılmaz (portalı Parity'yi yazan görmedi).
"""

from __future__ import annotations

import psycopg

OLAYLAR = ("dolduruldu", "durdu", "kaydedildi", "geri_alindi", "kayit_belirsiz", "kaydedilmedi")
KILITLEYEN = ("kaydedildi", "kayit_belirsiz")  # son olayı bunlardan biri olan kalem doldurulmaz, "Kaydet"ine basılmaz


def ekle(bag: psycopg.Connection, sirket_id: int, referans: str, olay: str, sonuc: str, kullanici_id: int) -> None:
    if olay not in OLAYLAR:
        raise ValueError(f"bilinmeyen portal olayı: {olay}")
    bag.execute("INSERT INTO iade_portal_olay (sirket_id, referans, olay, sonuc, kullanici_id) VALUES (%s, %s, %s, %s, %s)",
                (sirket_id, referans, olay, sonuc, kullanici_id))


def son_durumlar(bag: psycopg.Connection, sirket_id: int) -> dict[str, dict[str, object]]:
    """Şirketin kalemlerinin portaldaki hâli: referans → {olay, sonuc, kim, zaman}. Geri alınmış kalem sözlükte yer almaz."""
    satirlar = bag.execute(
        "SELECT DISTINCT ON (o.referans) o.referans, o.olay, o.sonuc, o.zaman, COALESCE(NULLIF(u.ad_soyad, ''), u.kullanici_adi) "
        "FROM iade_portal_olay o JOIN kullanici u ON u.id = o.kullanici_id WHERE o.sirket_id = %s ORDER BY o.referans, o.id DESC",
        (sirket_id,)).fetchall()
    return {referans: {"olay": olay, "sonuc": sonuc, "kim": kim, "zaman": zaman.isoformat()}
            for referans, olay, sonuc, zaman, kim in satirlar if olay != "geri_alindi"}


def son_olay(bag: psycopg.Connection, sirket_id: int, referans: str) -> str:
    """Kalemin son olayı; hiç olayı yoksa ya da son olayı geri alınmışsa boş."""
    return str(son_durumlar(bag, sirket_id).get(referans, {}).get("olay") or "")


def kaydedildi_mi(bag: psycopg.Connection, sirket_id: int, referans: str) -> bool:
    return son_olay(bag, sirket_id, referans) == "kaydedildi"


def taninan_mesajlar(bag: psycopg.Connection, sirket_id: int) -> frozenset[str]:
    """Şirkette "kaydedildi demek" diye öğretilmiş mesaj kalıpları."""
    return frozenset(kalip for (kalip,) in bag.execute("SELECT kalip FROM iade_portal_mesaj WHERE sirket_id = %s", (sirket_id,)).fetchall())


def mesaj_ogren(bag: psycopg.Connection, sirket_id: int, kalip: str, kullanici_id: int) -> bool:
    """Kalıbı öğrenilmişlere ekler; zaten varsa ya da kalıp boşsa False. Çağıran şirketi kilitlemiş olmalı (aynı kalıp iki kez eklenmesin)."""
    if not kalip or kalip in taninan_mesajlar(bag, sirket_id):
        return False
    bag.execute("INSERT INTO iade_portal_mesaj (sirket_id, kalip, kullanici_id) VALUES (%s, %s, %s)", (sirket_id, kalip[:300], kullanici_id))
    return True
