"""
Onay yolunda iş akışı (T-27) — notla geri gönderme ve kişinin "bana gelenler" listesi. Gün = şirket + tarih (T-36).

Geri gönderme:
- Yalnız sırası gelen kademe (kontrol eden ya da onaylayan) geri gönderir; hazırlayan kendine, yönetici hiç gönderemez.
  Not zorunludur (neden geri gönderildiği yazılmadan iş dönmez).
- İstek kişinin ekranda gördüğü çalıştırmanın numarasını taşır; değiştiyse 409 sonuc_degisti (GPT S2).
- Etkisi: o çalıştırma geçersiz olur (gun_durumu.calismayi_bozar) — verilmiş onayları onunla düşer, kayıtları geçmişte kalır.
  OK'ler yerinde kalır (dosyalar değişmedi): hazırlayan düzeltip (dosya, seçim) karşılaştırmayı yeniden çalıştırır, onay yolu
  baştan akar. Kim, hangi kademe, hangi not, ne zaman: geri_gonderme tablosu (yalnız eklenir) ve denetim kaydı.
- Günün ekranı "geri gönderildi" notunu, günün SON çalıştırması geri gönderilen çalıştırmaysa gösterir (sonra yeniden
  çalıştırıldıysa ya da başka nedenle bozulduysa göstermez).
Bana gelenler:
- Kontrol eden / onaylayan: sırası kendi rolünde olan açık günler ("onay_bekliyor").
- Hazırlayan: sırası hazırlayanda olan günler (onaylayıp kontrole gönderecek) ve geri gönderilen günler ("geri_gonderildi").
  T-120: sıra zincirin ilk adımındayken hazine ve muhasebe teyidi yoksa iş "teyit_bekleniyor"dur (önce "bilgi aldım" işaretlenir,
  sonra onaylanır — onaylar.py 409 teyit_eksik); teyit varsa "onay_bekliyor".
- Yönetici finansal onay vermez; yalnız geri gönderilenleri görür (yeniden çalıştırabilir).
- Yeniden açılmış gün (T-106): henüz yeniden karşılaştırılmadıysa (günün son çalıştırması yeniden açılan kapanış) hazırlayana ve yöneticiye
  "karsilastirma_bekleniyor" işi (kademe hazırlayan; geç ekstre eklenip karşılaştırma çalıştırılır); karşılaştırıldıktan sonra olağan
  teyit / onay işleri. Yeniden açılmış günün her işi "yenidenAcma" işaretini taşır (kim, ne zaman, neden, hangi kapanış); öteki işlerde alan yok.
- Liste kişinin görebildiği şirketlerle sınırlıdır; her iş şirket koduyla gelir (ekran o şirkete geçip günü açar).
"""

from __future__ import annotations

import psycopg

from .. import denetim
from ..hatalar import UygulamaHatasi
from ..kullanicilar import Kullanici
from .gun import Gun
from .gun_durumu import calismayi_bozar, gecerli_calisma, gecerli_oklar, gunu_kilitle
from .kapanislar import son_yeniden_acma
from .onaylar import KADEMELER, gorulen_mi, onay_durumu
from .sorgular import calisma_sayilari
from .teyit import teyit_var_mi


def son_geri_gonderme(bag: psycopg.Connection, gun: Gun) -> dict[str, object] | None:
    """Günün son çalıştırması geri gönderildiyse notu; değilse None."""
    satir = bag.execute(
        "SELECT g.calisma_id, g.kademe, k.kullanici_adi, k.ad_soyad, g.aciklama, g.gonderildi FROM geri_gonderme g "
        "JOIN mutabakat_calismasi c ON c.id = g.calisma_id JOIN kullanici k ON k.id = g.gonderen_id "
        "WHERE c.sirket_id = %s AND c.tarih = %s ORDER BY g.id DESC LIMIT 1", (gun.sirket_id, gun.tarih)).fetchone()
    if satir is None:
        return None
    son = bag.execute("SELECT id FROM mutabakat_calismasi WHERE sirket_id = %s AND tarih = %s ORDER BY id DESC LIMIT 1",
                      (gun.sirket_id, gun.tarih)).fetchone()
    if son is None or son[0] != satir[0]:
        return None
    _, kademe, ad, tam_ad, aciklama, zaman = satir
    return {"kademe": kademe, "kullaniciAdi": ad, "adSoyad": tam_ad, "aciklama": aciklama, "gonderildi": zaman.isoformat()}


def geri_gonder(bag: psycopg.Connection, gun: Gun, kullanici: Kullanici, aciklama: str, adres: str = "", *,
                gorulen_calisma: int) -> dict[str, object]:
    """Kişinin gördüğü çalıştırmayı (günün geçerli çalıştırmasıysa) notla geri gönderir."""
    gunu_kilitle(bag, gun)  # T-28: aynı anda gelen son onay günü kapattıysa geri gönderme onu açamasın
    calisma = gecerli_calisma(bag, gun)
    if calisma is None:
        raise UygulamaHatasi(404, "calisma_yok", "Bu gün için geri gönderilecek bir sonuç yok")
    gorulen_mi(calisma, gorulen_calisma)  # GPT S2: görülmemiş yeni sonuç geri gönderilmez
    siradaki = onay_durumu(bag, calisma)["siradaki"]
    if siradaki is None:
        raise UygulamaHatasi(409, "onay_tamam", "Bu gün son onayla kapandı")
    if siradaki == KADEMELER[0] or kullanici.rol != siradaki:
        raise UygulamaHatasi(403, "yetki_yok", "Geri göndermeyi yalnız sırası gelen kontrol eden ya da onaylayan yapar")
    not_ = aciklama.strip()
    if not not_:
        raise UygulamaHatasi(422, "not_gerekli", "Geri gönderirken neden yazılmalı")
    bag.execute("INSERT INTO geri_gonderme (calisma_id, gonderen_id, kademe, aciklama) VALUES (%s, %s, %s, %s)",
                (calisma, kullanici.id, siradaki, not_[:1000]))
    denetim.yaz(bag, "geri_gonderildi", kullanici_id=kullanici.id, kullanici_adi=kullanici.kullanici_adi, nesne=f"calisma:{calisma}",
                ayrinti={**gun.denetim(), "kademe": siradaki, "aciklama": not_[:1000]}, adres=adres)
    calismayi_bozar(bag, gun, f"geri gönderildi ({siradaki})")
    return {**gun.disari(), "geriGonderme": son_geri_gonderme(bag, gun)}


def gelen_isler(bag: psycopg.Connection, kullanici: Kullanici, sirket_idleri: list[int]) -> list[dict[str, object]]:
    """Kullanıcının üzerindeki işler (verilen şirketlerde), yeniden eskiye."""
    isler: list[dict[str, object]] = []
    if kullanici.rol in KADEMELER:
        for sirket_id, kod, tarih, calisma, baslatildi in bag.execute(
                "SELECT c.sirket_id, s.kod, c.tarih, c.id, c.baslatildi FROM mutabakat_calismasi c JOIN sirket s ON s.id = c.sirket_id "
                "WHERE c.durum = 'gecerli' AND c.sirket_id = ANY(%s) ORDER BY c.tarih DESC, s.kod", (sirket_idleri,)).fetchall():
            durum = onay_durumu(bag, calisma)
            if durum["siradaki"] == kullanici.rol and all(v["kullaniciAdi"] != kullanici.kullanici_adi for v in durum["verilen"]):  # type: ignore[union-attr]
                sayilar, payroll = calisma_sayilari(bag, calisma)
                ilk_adim = durum["siradaki"] == durum["kademeler"][0]  # type: ignore[index]
                tur = "teyit_bekleniyor" if ilk_adim and not teyit_var_mi(gecerli_oklar(bag, Gun(sirket_id, kod, tarih))) else "onay_bekliyor"
                isler.append(_isaretle(bag, Gun(sirket_id, kod, tarih), {
                    "tarih": tarih.isoformat(), "sirket": kod, "tur": tur, "kademe": durum["siradaki"],
                    "zaman": baslatildi.isoformat(), "sayilar": sayilar, "payroll": payroll, "verilen": durum["verilen"], "geriGonderme": None}))
    if kullanici.rol in ("hazirlayan", "yonetici"):
        for gun in _karsilastirma_bekleyenler(bag, sirket_idleri):  # T-106: yeniden açıldı, henüz karşılaştırılmadı
            isler.append(_isaretle(bag, gun, {"tarih": gun.tarih.isoformat(), "sirket": gun.sirket_kodu, "tur": "karsilastirma_bekleniyor",
                                              "kademe": KADEMELER[0], "zaman": None, "sayilar": {}, "payroll": 0, "verilen": [], "geriGonderme": None}))
        gunler = [Gun(s, k, t) for s, k, t in bag.execute(
            "SELECT DISTINCT c.sirket_id, s.kod, c.tarih FROM geri_gonderme g JOIN mutabakat_calismasi c ON c.id = g.calisma_id "
            "JOIN sirket s ON s.id = c.sirket_id WHERE c.sirket_id = ANY(%s)", (sirket_idleri,)).fetchall()]
        for gun in gunler:
            geri = son_geri_gonderme(bag, gun)
            if geri is not None:
                isler.append(_isaretle(bag, gun, {"tarih": gun.tarih.isoformat(), "sirket": gun.sirket_kodu, "tur": "geri_gonderildi",
                                                  "kademe": geri["kademe"], "zaman": geri["gonderildi"], "sayilar": {}, "payroll": 0, "verilen": [],
                                                  "geriGonderme": geri}))
    return sorted(isler, key=lambda i: (str(i["tarih"]), str(i["zaman"]), str(i["sirket"])), reverse=True)


def _isaretle(bag: psycopg.Connection, gun: Gun, is_: dict[str, object]) -> dict[str, object]:
    """T-106: gün yeniden açıldıysa işe "yenidenAcma" (son açılış) eklenir; karşılaştırma bekleyen işin zamanı açılış zamanıdır.
    Hiç açılmamış günün işi değişmez (alan yok)."""
    acma = son_yeniden_acma(bag, gun)
    if acma is not None:
        is_["yenidenAcma"] = acma
        if is_["zaman"] is None:
            is_["zaman"] = acma["acildi"]
    return is_


def _karsilastirma_bekleyenler(bag: psycopg.Connection, sirket_idleri: list[int]) -> list[Gun]:
    """Yeniden açılmış ve o günden beri karşılaştırılmamış günler: günün son çalıştırması, son yeniden açılan kapanıştır (geçerli
    çalıştırma yok). Karşılaştırılıp sonra başka nedenle bozulan gün buraya girmez (öteki açık günler gibi)."""
    return [Gun(s, k, t) for s, k, t in bag.execute(
        "SELECT DISTINCT y.sirket_id, s.kod, y.tarih FROM gun_yeniden_acma y JOIN sirket s ON s.id = y.sirket_id "
        "WHERE y.sirket_id = ANY(%s) AND y.calisma_id = (SELECT max(c.id) FROM mutabakat_calismasi c "
        "WHERE c.sirket_id = y.sirket_id AND c.tarih = y.tarih)", (sirket_idleri,)).fetchall()]
