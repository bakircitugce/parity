"""
Ayarlar — ortam değişkenlerinden okunur (tek kutuda compose verir, geliştirmede .env).

Gizli değerler (veritabanı şifresi, ilk yönetici şifresi) koda yazılmaz. Zorunlu ayar yoksa ya da bir değer
geçersizse uygulama açılışta açık hata verir; sessizce varsayılanla çalışmaz.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time


class AyarEksik(RuntimeError):
    """Zorunlu bir ortam değişkeni yok ya da değeri geçersiz."""


@dataclass(frozen=True)
class Ayarlar:
    veritabani_url: str
    oturum_suresi_dk: int = 480
    sifre_maliyeti: int = 12
    cerez_guvenli: bool = False
    ilk_yonetici_kullanici: str = ""
    ilk_yonetici_sifre: str = ""
    kilit_esigi: int = 5
    kilit_suresi_dk: int = 15
    dosya_en_cok_mb: int = 50  # kapıdaki (nginx) sınırla aynı; bu ikinci kat
    marka_klasoru: str = ""  # kurum logosu (logo.png) buradan okunur; Excel raporuna girer (T-41). Boşsa logo yok.
    arayuz_klasoru: str = ""  # T-40 masaüstü paketi: derlenmiş ekran (arayuz/dist) buradan sunulur. Kutuda boş (ekranı kapı sunar).
    # T-42 işlem mutabakatı (vadeli mevduat listesi + kredi/döviz "bugün işlem yok" beyanı). Yeni özellik KAPALI başlar (AGENTS
    # kural 8): kapalıyken okuma, çalıştırma, API gövdeleri ve rapor bugünküyle birebir aynıdır. Değer istek boyunca islem_ayari.py'den okunur.
    islem_mutabakati: bool = False
    # T-116 standart Excel: Investment / Loan / FX sayfalarındaki "Attachment File" hücresi (B16) kurumun ağ arşiv klasörüne köprü
    # olur (Tuğçe'nin dosyasındaki gibi; biçim file:///\\sunucu\paylasim\...). Adres kurum içi olduğu için koda değil ayara yazılır;
    # boşsa köprü konmaz (rapor/standart.py).
    standart_arsiv_baglantisi: str = ""
    # T-127 toplu geçmiş koşu + renkli takvim: ay sayfasında "Klasörden toplu yükle" ve takvim hücresinin rengi (mutabakat/gun_rengi.py).
    # Yeni özellik KAPALI başlar (AGENTS kural 8): kapalıyken ay gövdesi bugünküyle birebir aynıdır (topluYukleme ve günlerin renk
    # alanları HİÇ yok); ekranda düğme de renk de olmaz. Toplu koşu ekranın işidir: mevcut uçları sırayla çağırır, yeni uç yoktur.
    toplu_yukleme: bool = False
    # T-134 eksik ekstre e-postası taslakları (sabah toplamada bankaya talep ve kurum içi özet, .eml). Yeni özellik KAPALI başlar
    # (AGENTS kural 8): kapalıyken uçlar yok (404), gün gövdesi bugünküyle birebir, ekranda düğme yok. Değer istek boyunca
    # eksik_ekstre_ayari.py'den okunur.
    eksik_ekstre_taslagi: bool = False
    # T-154 fotoğraf zorunluluğu (ürün sahibi 04.10 gece, C7): açıkken yönetici dışındaki herkes ilk girişte profil fotoğrafını yükler,
    # yüklemeden Parity açılmaz (ekranın kapısı; sunucu oturum gövdesinde "fotografZorunlu" ile bildirir — oturum.py). Yeni özellik
    # KAPALI başlar (AGENTS kural 8): kapalıyken oturum gövdesi bugünküyle birebir. Tuğçe'nin kurulumunda tohumla açık.
    fotograf_zorunlu: bool = False
    # T-132 rakamın yeri: sonuçtaki rakama tıklayınca kaynağı (PDF sayfası işaretli; MT940 / metin / Excel satırları). Yeni özellik
    # KAPALI başlar (AGENTS kural 8): kapalıyken adresler yok (404), sonuç gövdeleri bugünküyle birebir aynı (rakam_yeri/govde.py).
    kaynak_gosterimi: bool = False
    # T-133 tekrar eden fark: FARK satırında "bu fark N karşılaştırma günüdür var ve büyüyor / aynı / küçülüyor / değişiyor" (sabah
    # özetinde de kısa ek). Yeni özellik KAPALI başlar (AGENTS kural 8): kapalıyken sonuç gövdeleri ve özet bugünküyle birebir aynı
    # (mutabakat/tekrar_fark_govde.py). Göç gerekmez.
    tekrar_eden_fark: bool = False
    # T-135 sabah tek tuş: "Mutabakata başla" — günün banka e-postaları posta kaynağından (Outlook ya da klasör) çekilir, gün klasörüne
    # (ggaayyyy/EKSTRELER) kaydedilir, güne yüklenir ve karşılaştırılır (sabah/ paketi). Yeni özellik KAPALI başlar (AGENTS kural 8):
    # kapalıyken uç yok (404), oturum gövdesi bugünküyle birebir aynı, ekranda düğme yok. Kesin bilinmeyen her şey ayardır; Tuğçe'nin
    # betiği gelince denetlenecek varsayımlar sabah/__init__.py'de.
    sabah_tek_tus: bool = False
    posta_kaynagi: str = "outlook"  # outlook (bu bilgisayardaki Outlook, yalnız okuma) · klasor (yerel klasördeki .msg / .eml)
    outlook_posta_kutusu: str = ""  # Outlook'ta görünen posta kutusu adı ya da adresi (ortak kutu); boş = kişinin kendi kutusu
    outlook_klasoru: str = ""  # kutunun kökünden klasör yolu, Outlook'ta göründüğü gibi ("Gelen Kutusu/Bankalar"); boş = gelen kutusu
    posta_klasoru: str = ""  # klasör kaynağının klasörü (ör. Tuğçe'nin betiğinin e-postaları kaydettiği yer)
    gun_klasoru_koku: str = ""  # gün klasörlerinin kökü: <kök>/ggaayyyy/EKSTRELER ve MAILLER (masaüstü paketi kendi veri kökünü verir);
    # ekranda yer seçilince (T-135 eki, göç 0028) o geçer — bu değer seçilmemişken kullanılır ve sorunun önerisidir (sabah/kok.py)
    posta_pencere_baslangic: time = time(0, 0)  # pencere günün kendisinde bu saatte başlar ...
    posta_pencere_bitis: time = time(12, 0)  # ... ve sonraki (bitis_gunu'ncu) mutabakat gününün bu saatinde biter (yerel saat)
    posta_pencere_bitis_gunu: int = 1  # 0 = aynı gün; 1 = ertesi mutabakat günü (hafta sonu ve tatil atlanır, ay sonu günü sayılır)
    # T-162 (ürün sahibi 05.10.2026): gün klasörünün yolu ekranda Windows'un klasör seçme penceresiyle de seçilebilsin (sabah/klasor_secici.py).
    # Pencereyi sunucu açar: yalnız sunucu kişinin kendi bilgisayarındayken anlamlı — masaüstü paketinde tohum açar (kurulum.json
    # klasor_secici → baslat.pyw OZELLIK_ORTAMI).
    # Varsayılan KAPALI (kutuda Linux kabının ekranı yok): kapalıyken uç 404, oturum gövdesinde işaret yok, ekranda düğme yok.
    klasor_secici: bool = False


POSTA_KAYNAKLARI = ("outlook", "klasor")


def _tam_sayi(kaynak: Mapping[str, str], ad: str, varsayilan: int, en_az: int, en_cok: int) -> int:
    ham = kaynak.get(ad, "").strip()
    if not ham:
        return varsayilan
    if not ham.isdigit() or not en_az <= int(ham) <= en_cok:
        raise AyarEksik(f"{ad} geçersiz: {en_az}–{en_cok} arası tam sayı olmalı")
    return int(ham)


def _evet_hayir(kaynak: Mapping[str, str], ad: str, varsayilan: bool) -> bool:
    ham = kaynak.get(ad, "").strip().lower()
    if not ham:
        return varsayilan
    if ham in ("true", "1", "evet"):
        return True
    if ham in ("false", "0", "hayir", "hayır"):
        return False
    raise AyarEksik(f"{ad} geçersiz: true ya da false olmalı")


def _saat(kaynak: Mapping[str, str], ad: str, varsayilan: time) -> time:
    ham = kaynak.get(ad, "").strip()
    if not ham:
        return varsayilan
    parcalar = ham.split(":")
    if len(parcalar) != 2 or not all(p.isdigit() and len(p) == 2 for p in parcalar) or int(parcalar[0]) > 23 or int(parcalar[1]) > 59:
        raise AyarEksik(f"{ad} geçersiz: SS:DD biçiminde saat olmalı (ör. 12:00)")
    return time(int(parcalar[0]), int(parcalar[1]))


def _sabah_ayarlari(kaynak: Mapping[str, str]) -> dict[str, object]:
    """T-135 sabah tek tuş ayarları. Bayrak açıkken eksik zorunlu ayar açılışta açık hata verir (sessizce varsayılanla çalışmaz)."""
    acik = _evet_hayir(kaynak, "SABAH_TEK_TUS", False)
    posta_kaynagi = kaynak.get("POSTA_KAYNAGI", "").strip().lower() or "outlook"
    if posta_kaynagi not in POSTA_KAYNAKLARI:
        raise AyarEksik("POSTA_KAYNAGI geçersiz: outlook ya da klasor olmalı")
    baslangic = _saat(kaynak, "POSTA_PENCERE_BASLANGIC", time(0, 0))
    bitis = _saat(kaynak, "POSTA_PENCERE_BITIS", time(12, 0))
    bitis_gunu = _tam_sayi(kaynak, "POSTA_PENCERE_BITIS_GUNU", 1, 0, 5)
    if bitis_gunu == 0 and bitis <= baslangic:
        raise AyarEksik("POSTA_PENCERE_BITIS, aynı gün biten pencerede POSTA_PENCERE_BASLANGIC'tan sonra olmalı")
    degerler: dict[str, object] = {
        "sabah_tek_tus": acik, "posta_kaynagi": posta_kaynagi,
        "outlook_posta_kutusu": kaynak.get("OUTLOOK_POSTA_KUTUSU", "").strip(), "outlook_klasoru": kaynak.get("OUTLOOK_KLASORU", "").strip(),
        "posta_klasoru": kaynak.get("POSTA_KLASORU", "").strip(), "gun_klasoru_koku": kaynak.get("GUN_KLASORU_KOKU", "").strip(),
        "posta_pencere_baslangic": baslangic, "posta_pencere_bitis": bitis, "posta_pencere_bitis_gunu": bitis_gunu,
        "klasor_secici": _evet_hayir(kaynak, "KLASOR_SECICI", False),
    }
    if acik and not degerler["gun_klasoru_koku"]:
        raise AyarEksik("SABAH_TEK_TUS açıkken GUN_KLASORU_KOKU tanımlı olmalı (gün klasörlerinin kökü)")
    if acik and posta_kaynagi == "klasor" and not degerler["posta_klasoru"]:
        raise AyarEksik("POSTA_KAYNAGI=klasor iken POSTA_KLASORU tanımlı olmalı")
    return degerler


def ayarlari_oku(ortam: Mapping[str, str] | None = None) -> Ayarlar:
    """Ortamdan ayarları okur. Testlerde `ortam` ile sözlük verilir."""
    kaynak = os.environ if ortam is None else ortam
    url = kaynak.get("VERITABANI_URL", "").strip()
    if not url:
        raise AyarEksik("VERITABANI_URL tanımlı değil (kutu/.env ya da ortam değişkeni)")
    return Ayarlar(
        veritabani_url=url,
        oturum_suresi_dk=_tam_sayi(kaynak, "OTURUM_SURESI_DAKIKA", 480, 5, 24 * 60),
        sifre_maliyeti=_tam_sayi(kaynak, "SIFRE_MALIYETI", 12, 10, 15),
        cerez_guvenli=_evet_hayir(kaynak, "OTURUM_CEREZ_GUVENLI", False),
        ilk_yonetici_kullanici=kaynak.get("ILK_YONETICI_KULLANICI", "").strip(),
        ilk_yonetici_sifre=kaynak.get("ILK_YONETICI_SIFRE", ""),
        kilit_esigi=_tam_sayi(kaynak, "GIRIS_KILIT_ESIGI", 5, 3, 20),
        kilit_suresi_dk=_tam_sayi(kaynak, "GIRIS_KILIT_DAKIKA", 15, 1, 24 * 60),
        dosya_en_cok_mb=_tam_sayi(kaynak, "DOSYA_EN_COK_MB", 50, 1, 200),
        marka_klasoru=kaynak.get("MARKA_KLASORU", "").strip(),
        arayuz_klasoru=kaynak.get("ARAYUZ_KLASORU", "").strip(),
        islem_mutabakati=_evet_hayir(kaynak, "ISLEM_MUTABAKATI", False),
        standart_arsiv_baglantisi=kaynak.get("STANDART_ARSIV_BAGLANTISI", "").strip(),
        toplu_yukleme=_evet_hayir(kaynak, "TOPLU_YUKLEME", False),
        eksik_ekstre_taslagi=_evet_hayir(kaynak, "EKSIK_EKSTRE_TASLAGI", False),
        fotograf_zorunlu=_evet_hayir(kaynak, "FOTOGRAF_ZORUNLU", False),
        kaynak_gosterimi=_evet_hayir(kaynak, "KAYNAK_GOSTERIMI", False),
        tekrar_eden_fark=_evet_hayir(kaynak, "TEKRAR_EDEN_FARK", False),
        **_sabah_ayarlari(kaynak),  # type: ignore[arg-type]
    )
