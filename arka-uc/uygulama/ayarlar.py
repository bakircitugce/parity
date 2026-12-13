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
    # T-196 en son ekstre: aynı gün aynı hesaba birden çok ekstre gelirse e-posta gönderim zamanı en geç olan önerilir; aynı kapanışta
    # kendiliğinden esas alınır, farklı kapanışta insan onaylar (mutabakat/en_son_ekstre.py). Yeni özellik KAPALI başlar (AGENTS kural 8):
    # kapalıyken çalıştırma ve okuma gövdeleri bugünküyle birebir aynı. Göç gerekmez.
    en_son_ekstre: bool = False
    # T-188 klasör yarısı: sabah tek tuştan sonra Excel'e gömülen ekstrelerin görünen adlı kopyaları gün klasöründe EKSTRELER/ADLI
    # (sabah/adli_kopya.py). Yeni özellik KAPALI başlar (AGENTS kural 8): kapalıyken klasöre hiçbir şey yazılmaz, gövdede alan yok.
    ekstre_adi_klasorde: bool = False
    # T-197 hazine talimatları: günün talimat dosyaları (e-imza zarfı / PDF) okunur, T-Base vadeli satırlarıyla alan alan
    # karşılaştırılır (talimat/). İşlem mutabakatı (ISLEM_MUTABAKATI) açık olmalı. Yeni özellik KAPALI başlar (AGENTS kural 8):
    # kapalıyken talimat dosyası tanınır ama okunmaz, sonuç gövdelerinde alan yok.
    talimat_kontrolu: bool = False
    # T-42c döviz listesi: T-Base'in "<ggaayyyy> FX.xls" dökümü okunur, satırları işlem kartının döviz bölümünde ve FX (Döviz)
    # sayfasında; TALIMAT_KONTROLU da açıksa döviz talimatıyla karşılaştırılır. İşlem mutabakatı açık olmalı. Yeni özellik KAPALI
    # başlar (AGENTS kural 8): kapalıyken liste tanınır ama okunmaz, döviz bölümü bugünkü gibi yalnız beyandır.
    doviz_listesi: bool = False
    # T-194 yönetici özeti: Sonuç adımında yöneticiye tek sayfalık özet e-postasının TASLAĞI (.eml; günün özeti + hesap tablosu + işlem
    # cümlesi + onay zinciri; ek: standart Excel). Parity e-posta göndermez. Alıcılar virgülle (boşsa taslak alıcısız). Yeni özellik
    # KAPALI başlar (AGENTS kural 8): kapalıyken adres 404, gün gövdesinde alan yok.
    yonetici_ozeti: bool = False
    yonetici_ozeti_alicilar: str = ""
    # T-200 gün sonu hatırlatması (Tuğçe 10.10 "17:00 hatırlatma"; Mehmet 01.11.2026): kesim saatinden (Ayarlar → kesim saati) sonra, bugün
    # iş günüyse, bir önceki mutabakat günü kapanmamış şirketler ekranın üstünde şeritle hatırlatılır (mutabakat/hatirlatma_api.py). Yeni
    # özellik KAPALI başlar (AGENTS kural 8): kapalıyken adres {"acik": false}, oturum gövdesinde alan yok, ekran hiç sormaz.
    gun_sonu_hatirlatmasi: bool = False
    # T-207 yeni tasarım (Mehmet 19.11.2026: "özellik listesini çıkar, taşımaya başlayalım"): üst yönetim vitrininde onaylanan görünüşün
    # (docs/tasarim/vitrin) çalışan ekranlara PARÇA PARÇA taşınması. Tek anahtar; KAPALI başlar (AGENTS kural 8): kapalıyken oturum
    # gövdesinde alan yok, ekran bugünküyle birebir aynı. Açıkken yalnız taşınmış parçalar yeni görünüşle çizilir; taşınmamış her özellik
    # eski görünüşüyle çalışır — hiçbir özellik çıkmaz (liste ve durum: docs/tasarim/ozellik-listesi.md). Sunucunun hesabı, uçları ve
    # yetkileri bu anahtarla DEĞİŞMEZ: yalnız ekran farklı çizer.
    yeni_tasarim: bool = False
    # T-207 parça 12 — el işinin günlük süresi, dakika (EL_ISI_DAKIKA; 1–1440). Pano'nun "kazanılan süre"si YALNIZ bu verildiyse hesaplanır
    # (mutabakat/hazirlik_suresi.py): ölçülen her gün için (el işi − ölçülen). Varsayılanı YOK (None): "günde 3 saat" rakamı süreç
    # sahibiyle doğrulanmadan ekrana kazanç yazılmaz. Yalnız YENI_TASARIM açıkken anlamı vardır (hazırlık süresi o görünüşün parçası).
    el_isi_dakika: int | None = None
    # T-201 talimat klasörü (Tuğçe 01.11 §4/§6/§7; Mehmet 01.11.2026): hazine talimatlarının durduğu klasörün yolu (ağ paylaşımı olabilir).
    # Doluysa Yükle adımında "Talimatları klasörden al": adında _IN_ / _FX_ geçen ve tarihi günün listesindeki valör / işlem tarihine (+2
    # gün) uyan dosyalar açılır, şirketin unvanı geçenler güne eklenir (mutabakat/talimat_toplama.py). TALIMAT_KONTROLU açık olmalı. Boş =
    # KAPALI (AGENTS kural 8): kapalıyken uç 404, oturum gövdesinde alan yok, ekranda kart yok.
    talimat_klasoru: str = ""
    # T-219 iade faturası modülü (Tuğçe 01.12.2026; Mehmet 06.12.2026: "Parity'ye ayrı bir modül olarak girsin, yandaki sekmelerde"):
    # SAP'in açık kalem dökümü ile asıl faturaların e-fatura XML'i yüklenir; Parity tutarı karşılaştırır ve portala yazılacak değerleri
    # hazırlar (iade/ paketi). İlk adım portala DOKUNMAZ. Yeni özellik KAPALI başlar (AGENTS kural 8): kapalıyken uçlar 404, oturum
    # gövdesinde alan yok, yan menüde sekme yok. Tasarım kodu ve seri kuruma özeldir (koda yazılmaz); boşsa hazırlanan listede yer almaz.
    iade_modulu: bool = False
    iade_tasarim_kodu: str = ""
    iade_seri: str = ""
    # T-222 (Tuğçe 07.12.2026, ilk gerçek denemeden sonra): portal formundaki zorunlu "Onay Hiyerarşileri" listesinde her faturada
    # seçilecek değer. Kuruma özeldir (koda yazılmaz); boşsa hazırlanan listede yer almaz ve portalda o alanı insan seçer.
    iade_onay_hiyerarsisi: str = ""
    # T-220 iade modülünün ikinci adımı (Mehmet 06.12.2026: "Parity kendisi otomatik kesmesi gerekiyor"): hazır kalemin değerlerini
    # e-fatura portalındaki forma Parity yazar (iade/portal/ paketi) — bu bilgisayarda kurulu tarayıcıyı ayrı bir profille açar, portala
    # girişi İNSAN yapar, Parity formu doldurur ve her yazdığını geri okuyup doğrular; "Kaydet"e İNSAN basar. Yalnız masaüstü kurulumunda
    # çalışır (tarayıcı sunucunun olduğu bilgisayarda açılır). KAPALI başlar (AGENTS kural 8); IADE_MODULU da açık olmalı. Kapalıyken uçlar
    # 404, oturum gövdesinde alan yok, ekranda düğme yok. Portalın adresi kuruma özeldir (koda yazılmaz); boşsa ekran "ayar eksik" der.
    # Tarayıcının yolu ve profil klasörü verilmezse: kurulu Edge (yoksa Chrome) ve kişinin kendi alanı (%LOCALAPPDATA%\Parity).
    iade_portal: bool = False
    iade_portal_adresi: str = ""
    iade_portal_tarayici: str = ""
    iade_portal_profili: str = ""
    # T-223 iade — toplu kesim (Tuğçe 07.12.2026: "Hazır olan faturaları toplu şekilde kestirebilir miyiz?"; Mehmet 07.12.2026 17:41
    # "evet": toplu kesimde "Kaydet"e Parity basar — yalnız TASLAK; "Kaydet ve Gönder"e basılmaz, gönderme insanda). Hazır kalemler art
    # arda doldurulur; yalnız BÜTÜN adımları doğrulanan formda "Kaydet"e basılır; portalın mesajı tanınmazsa durulur ve insana sorulur.
    # KAPALI başlar (AGENTS kural 8); IADE_MODULU ve IADE_PORTAL da açık olmalı. Kapalıyken uçlar 404, oturum gövdesinde alan yok.
    iade_toplu: bool = False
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


def _talimat_klasoru(kaynak: Mapping[str, str]) -> str:
    """T-201: TALIMAT_KLASORU yalnız talimat kontrolü açıkken anlamlı — klasörden alınan talimat okunmayacaksa ayar yanlış kurulmuştur."""
    yol = kaynak.get("TALIMAT_KLASORU", "").strip()
    if yol and not _evet_hayir(kaynak, "TALIMAT_KONTROLU", False):
        raise AyarEksik("TALIMAT_KLASORU verilmişse TALIMAT_KONTROLU açık olmalı (klasörden alınan talimatlar okunur, karşılaştırılır)")
    return yol


def _el_isi_dakika(kaynak: Mapping[str, str]) -> int | None:
    """EL_ISI_DAKIKA: boşsa None (kazanılan süre hesaplanmaz); doluysa 1–1440 arası tam sayı, değilse açık hata (sessizce yok sayılmaz)."""
    if not kaynak.get("EL_ISI_DAKIKA", "").strip():
        return None
    return _tam_sayi(kaynak, "EL_ISI_DAKIKA", 0, 1, 24 * 60)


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
        en_son_ekstre=_evet_hayir(kaynak, "EN_SON_EKSTRE", False),
        ekstre_adi_klasorde=_evet_hayir(kaynak, "EKSTRE_ADI_KLASORDE", False),
        talimat_kontrolu=_evet_hayir(kaynak, "TALIMAT_KONTROLU", False),
        doviz_listesi=_evet_hayir(kaynak, "DOVIZ_LISTESI", False),
        yonetici_ozeti=_evet_hayir(kaynak, "YONETICI_OZETI", False),
        yonetici_ozeti_alicilar=kaynak.get("YONETICI_OZETI_ALICILAR", "").strip(),
        gun_sonu_hatirlatmasi=_evet_hayir(kaynak, "GUN_SONU_HATIRLATMASI", False),
        yeni_tasarim=_evet_hayir(kaynak, "YENI_TASARIM", False),
        el_isi_dakika=_el_isi_dakika(kaynak),
        talimat_klasoru=_talimat_klasoru(kaynak),
        iade_modulu=_evet_hayir(kaynak, "IADE_MODULU", False),
        iade_tasarim_kodu=kaynak.get("IADE_TASARIM_KODU", "").strip()[:60],
        iade_seri=kaynak.get("IADE_SERI", "").strip()[:20],
        iade_onay_hiyerarsisi=kaynak.get("IADE_ONAY_HIYERARSISI", "").strip()[:60],
        iade_portal=_evet_hayir(kaynak, "IADE_PORTAL", False),
        iade_portal_adresi=kaynak.get("IADE_PORTAL_ADRESI", "").strip()[:300],
        iade_portal_tarayici=kaynak.get("IADE_PORTAL_TARAYICI", "").strip()[:400],
        iade_portal_profili=kaynak.get("IADE_PORTAL_PROFILI", "").strip()[:400],
        iade_toplu=_evet_hayir(kaynak, "IADE_TOPLU", False),
        **_sabah_ayarlari(kaynak),  # type: ignore[arg-type]
    )
