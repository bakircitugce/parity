"""
Okuma önbelleğinin veritabanı tarafı (T-58) — tablo okuma_onbellegi: içerik özeti başına bir kayıt (damga + kayıt metni).

- Okuma ve yazma isteğin KENDİ işleminde, ayrı bir alt işlemde (savepoint) yapılır: önbellek sorgusu hata verirse (tablo yok, bağlantı
  sorunu) yalnız o alt işlem geri alınır, istek sürer; belge önbelleksiz okunur (fail-safe, günlüğe uyarı). İstek geri alınırsa
  (çalıştırma hatası) yazılan kayıt da geri gider — bir sonraki okuma yeniden yazar.
- Aynı belgeyi aynı anda yazan başka bir işlem varsa BEKLENMEZ: belgeye özgü danışma kilidi alınamazsa yazma atlanır (o işlem yazar).
  🔴 Neden: kayıt işlemin sonuna kadar kilitli kalır; iki istek (ör. Oku ve Toplama aynı anda) birbirinin kaydını bekleyip çevrime
  girebilirdi. Kilit sınıfı mutabakat/gun_durumu.py'deki kilitlerle (7301–7303) çakışmaz.
- Eski damgalı kayıt üstüne yazılır (belge başına tek kayıt; tablo büyümez).
"""

from __future__ import annotations

import logging

import psycopg

_logger = logging.getLogger("parity.okuma_onbellegi")
_KILIT_SINIFI = 7358  # T-58: pg_advisory_xact_lock(sınıf, belge) — iki tamsayılı kilit alanı


def kayitlari_oku(bag: psycopg.Connection, ozetler: list[str]) -> dict[str, tuple[str, str]]:
    """Özet → (damga, kayıt metni). Sorgu hata verirse boş (bütün belgeler yeniden okunur)."""
    if not ozetler:
        return {}
    try:
        with bag.transaction():
            satirlar = bag.execute("SELECT ozet, damga, sonuc FROM okuma_onbellegi WHERE ozet = ANY(%s)", (ozetler,)).fetchall()
    except psycopg.Error as hata:
        _logger.warning("okuma önbelleği okunamadı (%s); belgeler yeniden okunuyor", type(hata).__name__)
        return {}
    return {str(o): (str(d), str(s)) for o, d, s in satirlar}


def kaydi_yaz(bag: psycopg.Connection, ozet: str, damga: str, metin: str) -> bool:
    """Kaydı yazar ya da eskisinin üstüne yazar; yazıldıysa True. Başka işlem aynı belgeyi yazıyorsa ya da yazma hata verirse False."""
    try:
        with bag.transaction():
            if not bag.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", (_KILIT_SINIFI, int(ozet[:7], 16))).fetchone()[0]:
                return False
            bag.execute("INSERT INTO okuma_onbellegi (ozet, damga, sonuc) VALUES (%s, %s, %s) "
                        "ON CONFLICT (ozet) DO UPDATE SET damga = EXCLUDED.damga, sonuc = EXCLUDED.sonuc, yazildi = now()",
                        (ozet, damga, metin))
        return True
    except psycopg.Error as hata:
        _logger.warning("okuma önbelleğine yazılamadı (%s); belge bir dahaki okumada yeniden okunur", type(hata).__name__)
        return False
