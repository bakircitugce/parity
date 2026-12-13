"""
Veritabanı yetkileri — uygulamanın çalışma hesabı ile şema sahibinin ayrılması.

🔴 GPT incelemesi (27.09.2026, R4): uygulama kurulumun yönetici (süper kullanıcı) hesabıyla çalışıyordu; bu hesap
denetim kaydının korumasını devre dışı bırakıp kayıt silebiliyordu. Artık:
- Şema sahibi (kurulum yöneticisi) yalnız kurulum adımında kullanılır (uygulama/kurulum.py).
- Uygulama, süper kullanıcı olmayan ve hiçbir tablonun sahibi olmayan ayrı bir hesapla çalışır.
- Bu hesap denetim kaydına, dosyalara ve mutabakat sonuçlarına yalnız ekleyebilir ve okuyabilir; değiştiremez,
  silemez, boşaltamaz; tetikleyiciyi kapatamaz (sahip değil). Göç ve kurulum tablolarını yalnız okur.
Adım her kurulumda yeniden çalışır (tekrar çalıştırmak güvenlidir); yeni göçlerle gelen tablolar da yetkisini alır.
"""

from __future__ import annotations

import re

import psycopg
from psycopg import sql

from .gizlilik import gizli_ayikla

_ROL_ADI = re.compile(r"^[a-z_][a-z0-9_]{2,62}$")
_YALNIZ_OKUNUR = ("sema_gocleri", "kurulum")
# Yalnız eklenir: kanıt niteliğindeki kayıtlar. Dosyalar (kaynak belge) ve mutabakat sonuçları sonradan değiştirilemez;
# sonuç değişecekse yeni çalıştırma yapılır (göç 0004). İşlem mutabakatı (T-42a, göç 0021): liste düzeyi sonuç, vadeli satır
# sonuçları ve kredi / döviz beyanı — beyan geri alınınca da yeni satır eklenir (son satır geçerli). Günü yeniden açma (T-106, göç
# 0027): kim, ne zaman, hangi nedenle ve kapanış anındaki günün hâli — eski kapanışın kanıtı buna dayanır, değiştirilemez.
# İade faturası modülü (T-219, göç 0035): yüklenen SAP dökümü ve fatura XML'i; listeden çıkarma da ayrı satırdır, belge silinmez.
_YALNIZ_EKLENIR = ("denetim_kaydi", "dosya", "geri_gonderme", "mutabakat", "onay", "islem_listesi", "islem_mutabakati", "islem_beyani",
                   "talimat_eslesme", "islem_doviz",
                   "gun_yeniden_acma", "iade_belge", "iade_belge_kaldirma", "iade_portal_olay",
                   "iade_portal_mesaj")  # T-223 (göç 0037): portalın "kaydedildi" mesajının kişinin öğrettiği kalıbı


class YetkiHatasi(RuntimeError):
    """Uygulama hesabı hazırlanamadı."""


def _var_olanlar(bag: psycopg.Connection, tablolar: tuple[str, ...]) -> list[str]:
    """Şemada gerçekten bulunan tablolar (kısıtlı yetki yalnız onlara yazılabilir)."""
    return [t for t in tablolar if bag.execute("SELECT to_regclass(%s) IS NOT NULL", (f"public.{t}",)).fetchone()[0]]


def _komutlar(bag: psycopg.Connection, rol: str, vt: str) -> list[sql.Composed]:
    r, v = sql.Identifier(rol), sql.Identifier(vt)
    komutlar = [
        sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(v),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(v, r),
        sql.SQL("REVOKE CREATE ON SCHEMA public FROM PUBLIC"),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(r),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(r),
        sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(r),
        sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(r),
    ]
    for yetkiler_, tablolar in (("INSERT, UPDATE, DELETE, TRUNCATE", _YALNIZ_OKUNUR), ("UPDATE, DELETE, TRUNCATE", _YALNIZ_EKLENIR)):
        var_olan = _var_olanlar(bag, tablolar)
        if var_olan:
            komutlar.append(sql.SQL("REVOKE " + yetkiler_ + " ON {} FROM {}").format(sql.SQL(", ").join(map(sql.Identifier, var_olan)), r))
    return komutlar


def ayarla(sahip_url: str, rol: str, sifre: str) -> None:
    """Uygulama hesabını oluşturur ya da günceller ve yetkilerini baştan kurar (şema sahibi bağlantısıyla)."""
    if not _ROL_ADI.match(rol):
        raise YetkiHatasi(f"geçersiz uygulama hesabı adı: {rol}")
    if len(sifre) < 16:
        raise YetkiHatasi("uygulama hesabı şifresi en az 16 karakter olmalı")
    ozellik = sql.SQL("LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
    try:
        with psycopg.connect(sahip_url, autocommit=True, connect_timeout=10) as bag:
            if bag.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (rol,)).fetchone() is None:
                bag.execute(sql.SQL("CREATE ROLE {} {}").format(sql.Identifier(rol), ozellik))
            bag.execute(sql.SQL("ALTER ROLE {} WITH {} PASSWORD {}").format(sql.Identifier(rol), ozellik, sql.Literal(sifre)))
            vt = bag.execute("SELECT current_database()").fetchone()[0]
            with bag.transaction():
                for komut in _komutlar(bag, rol, vt):
                    bag.execute(komut)
    except psycopg.Error as hata:
        metin = gizli_ayikla(str(hata).strip(), sahip_url).replace(sifre, "***")
        raise YetkiHatasi(f"uygulama hesabı hazırlanamadı: {type(hata).__name__}: {metin[:300]}") from None
