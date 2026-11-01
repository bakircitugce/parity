"""
Parity masaüstü başlatıcısı (T-40) — kişisel bilgisayarda Docker'sız çalışma.

Kurulum programı (Parity_Kurulum.exe) programı <kök>\\uygulama\\ klasörüne açar. Veriler <kök>\\veri\\ klasöründe durur
(güncellemede ve kaldırmada silinmez). Bu dosya paketteki Python'la çalışır (python\\pythonw.exe -E -s; konsol penceresi yok).

Sıra:
1. İlk açılış: şifre penceresi (kullanıcı kendi şifresini koyar) → veritabanı kümesi (initdb) → veritabanı → kurulum adımı
   (göçler + sınırlı uygulama hesabı; kutudaki "kurulum" konteynerinin aynısı) → sunucu → ilk kayıtlar API'den
   (hesap listesi, tek kademe onay, kullanıcı). Kodda ve pakette hiçbir şifre yok: veritabanı şifreleri rastgele üretilir ve
   yalnız <kök>\\veri\\ayar\\gizli.json'da durur; kullanıcı şifresi hiçbir dosyaya yazılmaz.
2. Sonraki açılışlar: veritabanı → (sürüm değiştiyse güncelleme öncesi yedek) → kurulum adımı (yeni sürümün göçleri) →
   sunucu → tarayıcı.
3. Pencere: "Parity'yi aç", "Yedek al", "Kapat". Kapat (ya da pencereyi kapatmak) sunucuyu ve veritabanını düzgün durdurur;
   o gün yedek alınmadıysa önce otomatik yedek alınır (son 30 otomatik yedek tutulur).
4. "Yedekten geri dön" (T-73): yedekler listesi → seçim → açık uyarı ve onay → güvenlik yedeği → yedek yan veritabanına yüklenir,
   göçler uygulanır → yer değiştirir → sunucu açılır (sıra ve hata yolu geri_donus.py; pencere geri_donus_penceresi.py; yazılar
   yedek_listesi.py — üçü bu dosyanın yanında durur, paketle.py kopyalar).
Yalnız bu bilgisayardan erişilir (127.0.0.1); ağa açılmaz, internete bağlanmaz.

Denemeler için: `--sessiz` pencere açmaz, ilk kurulum bilgisini ortamdan alır (PARITY_ILK_SIFRE, PARITY_ILK_KULLANICI,
PARITY_ILK_AD_SOYAD) ve <kök>\\veri\\ayar\\dur.istek dosyası görülene kadar çalışır. Aynı dosya pencereli çalışmada da
izlenir: kurulum programı güncellemeden önce Parity'yi bu dosyayla kapatabilir. PARITY_GERI_DON verilirse (veri\\yedek altındaki
yedeğin adı ya da tam yolu) açıldıktan sonra o yedeğe geri döner; sonuç veri\\ayar\\geri_donus.sonuc dosyasında (JSON).
"""

from __future__ import annotations

import ctypes
import http.cookiejar
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

UYGULAMA = Path(__file__).resolve().parent  # <kök>\uygulama
KOK = UYGULAMA.parent
VERI = KOK / "veri"
AYAR = VERI / "ayar"
VT_KLASORU = VERI / "veritabani"
YEDEK = VERI / "yedek"
GUNLUK = VERI / "gunluk"
PYTHON = UYGULAMA / "python" / "python.exe"  # alt süreçler konsollu python + CREATE_NO_WINDOW (pythonw'de çıktı kaybolur)
PG = UYGULAMA / "pgsql" / "bin"
ARKA_UC = UYGULAMA / "arka-uc"
SAHIP, UYGULAMA_ROLU, VT_ADI, YONETICI = "parity_sahip", "parity_uygulama", "parity", "yonetici"
VT_KAPILARI, SUNUCU_KAPILARI = range(55432, 55500), range(8765, 8800)
EN_KISA_SIFRE = 12  # arka-uc/uygulama/sifre.py ile aynı
PENCERESIZ = subprocess.CREATE_NO_WINDOW
OTOMATIK_YEDEK_SAYISI = 30

if str(UYGULAMA) not in sys.path:  # yanındaki modüller (T-73): pakette <kök>\uygulama, depoda masaustu\ — paketle.py kopyalar
    sys.path.insert(0, str(UYGULAMA))
import geri_donus  # noqa: E402
import geri_donus_penceresi  # noqa: E402
import veri_korumasi  # noqa: E402  # T-165 veri klasörünün izinleri
import yedek_listesi  # noqa: E402

gunluk = logging.getLogger("parity.baslatici")


class BaslatmaHatasi(RuntimeError):
    """Kullanıcıya gösterilecek kısa Türkçe neden; ayrıntı günlükte."""


@dataclass
class IlkBilgi:
    kullanici_adi: str
    ad_soyad: str
    sifre: str


# ---------------------------------------------------------------- dosyalar ve ayarlar

def _gunlugu_kur() -> None:
    GUNLUK.mkdir(parents=True, exist_ok=True)
    dosya = GUNLUK / "baslatici.log"
    if dosya.exists() and dosya.stat().st_size > 5 * 1024 * 1024:
        dosya.replace(GUNLUK / "baslatici.1.log")
    isleyici = logging.FileHandler(dosya, encoding="utf-8")
    isleyici.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    gunluk.addHandler(isleyici)
    gunluk.setLevel(logging.INFO)


def _json_oku(yol: Path) -> dict:
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _json_yaz(yol: Path, veri: dict) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(".yeni")
    gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    gecici.replace(yol)  # yarım yazılmış ayar dosyası kalmasın


def gizliler() -> dict:
    """Veritabanı şifreleri: ilk açılışta rastgele üretilir, yalnız bu dosyada durur (kodda, pakette, ekranda yok)."""
    yol = AYAR / "gizli.json"
    degerler = _json_oku(yol)
    if not degerler:
        degerler = {"sahip": secrets.token_urlsafe(24), "uygulama": secrets.token_urlsafe(24)}
        _json_yaz(yol, degerler)
    return degerler


def ayarlar() -> dict:
    return _json_oku(AYAR / "ayar.json")


def ayar_kaydet(degerler: dict) -> None:
    _json_yaz(AYAR / "ayar.json", degerler)


def paket_bilgisi() -> dict:
    """Paketin ilk kurulum bilgisi (kurulum.json): kullanıcı adı, ad soyad, unvan, şirket, onay kademesi, tohum dosyaları."""
    return _json_oku(UYGULAMA / "kurulum.json")


TEMIZ_BASLANGIC = "temiz_baslangic.json"  # veri/ayar altında: bu veri klasöründe hangi temiz başlangıç uygulandı


def temiz_baslangic(paket: dict, veri: Path, simdi: datetime) -> Path | None:
    """Kurulumun istediği BİR KERELİK temiz başlangıç (ürün sahibi 04.10.2026: yeni özellikler eski denemelerle karışmasın, kafa
    karışmasın). kurulum.json'daki `temiz_baslangic` kimliği bu veri klasöründe henüz uygulanmadıysa eski veri klasörü SİLİNMEDEN
    yanına taşınır (<kök>\\veri_eski_<zaman>: veritabanı, yedekler, günlükler olduğu gibi) ve Parity ilk günkü gibi açılır (ilk kurulum
    ekranı, yeni veritabanı). Kimlik yeni veri klasörüne yazılır: aynı kimlik bir daha taşımaz; veri klasörü yoksa ya da boşsa yalnız
    kimlik yazılır (ilk kurulum). Taşıma aynı diskte tek adımdır: Parity ya da veritabanı açıksa (açık dosya) OSError yükselir ve
    hiçbir şey değişmez — çağıran günlüğe yazar, eski veriyle açar, sonraki açılışta yeniden dener. Taşındıysa yeni yeri döner."""
    kimlik = str(paket.get("temiz_baslangic") or "").strip()
    if not kimlik or _json_oku(veri / "ayar" / TEMIZ_BASLANGIC).get("kimlik") == kimlik:
        return None
    tasinan = None
    if veri.is_dir() and any(veri.iterdir()):
        tasinan = veri.parent / f"veri_eski_{simdi:%Y%m%d_%H%M%S}"
        veri.rename(tasinan)
    _json_yaz(veri / "ayar" / TEMIZ_BASLANGIC, {"kimlik": kimlik, "tarih": simdi.isoformat(timespec="seconds"),
                                                "tasinan": tasinan.name if tasinan else ""})
    return tasinan


def karsilama_metni(veri: Path) -> str:
    """İlk kurulum ekranının açıklaması; temiz başlangıçla gelindiyse eski verinin silinmediğini ve yerini söyler."""
    tasinan = _json_oku(veri / "ayar" / TEMIZ_BASLANGIC).get("tasinan")
    if tasinan:
        return (f"Yeni sürüm temiz başlıyor. Eski denemeleriniz silinmedi: {veri.parent / tasinan} klasöründe duruyor. Kendinize bir "
                "şifre belirleyin; Parity'ye bu şifreyle gireceksiniz. Sonra hesap listesini yeniden yükleyin.")
    return "Parity bu bilgisayarda ilk kez açılıyor. Kendinize bir şifre belirleyin; Parity'ye bu şifreyle gireceksiniz."


def surum() -> str:
    try:
        return (UYGULAMA / "surum.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (FileNotFoundError, IndexError):
        return "?"


# ---------------------------------------------------------------- alt süreçler

def _alt_ortam(ek: dict[str, str] | None = None) -> dict[str, str]:
    """Bilgisayardaki başka bir Python'un ya da PostgreSQL'in ortam değişkenleri Parity'ye sızmasın."""
    atla = ("PYTHON", "PG", "TESSDATA_PREFIX", "TESSERACT_KOMUTU")
    ortam = {k: v for k, v in os.environ.items() if not k.upper().startswith(atla)}
    ortam.update({"PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    ortam.update(ek or {})
    return ortam


def calistir(komut: list, *, ortam: dict[str, str] | None = None, sure: int = 300, ad: str = "",
             kalici_cikti: Path | None = None) -> str:
    """Komutu penceresiz çalıştırır; çıktısını günlüğe yazar; başarısızsa BaslatmaHatasi.
    🔴 Çıktı boruyla değil dosyayla alınır: `pg_ctl start` veritabanını arka planda başlatır ve veritabanı süreci çıktı
    ucunu miras alır; boru hiç kapanmaz, başlatıcı sonsuza dek bekler (30.09 denemesi). Aynı nedenle veritabanını başlatan
    komutun dosyası silinemez (veritabanı açık tutar): onun için `kalici_cikti` verilir, dosya günlük klasöründe kalır."""
    gunluk.info("çalışıyor: %s", ad or Path(str(komut[0])).name)
    GUNLUK.mkdir(parents=True, exist_ok=True)
    cikti_yolu = kalici_cikti or GUNLUK / f"komut_{os.getpid()}_{threading.get_ident()}.tmp"
    baslangic = cikti_yolu.stat().st_size if cikti_yolu.exists() else 0
    try:
        with open(cikti_yolu, "ab") as cikti_dosyasi:
            sonuc = subprocess.run([str(p) for p in komut], stdin=subprocess.DEVNULL, stdout=cikti_dosyasi, stderr=subprocess.STDOUT,
                                   env=ortam or _alt_ortam(), timeout=sure, creationflags=PENCERESIZ, cwd=str(UYGULAMA))
        with open(cikti_yolu, "rb") as okunan:
            okunan.seek(baslangic)
            cikti = okunan.read().decode("utf-8", errors="replace").strip()
    except subprocess.TimeoutExpired:
        raise BaslatmaHatasi(f"{ad or 'işlem'} zamanında bitmedi") from None
    finally:
        if kalici_cikti is None:
            cikti_yolu.unlink(missing_ok=True)
    if cikti:
        gunluk.info("%s çıktısı:\n%s", ad, cikti[-4000:])
    if sonuc.returncode != 0:
        raise BaslatmaHatasi(f"{ad or 'işlem'} başarısız (kod {sonuc.returncode})")
    return cikti


def kapi_bos(kapi: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", kapi))
        except OSError:
            return False
    return True


def kapi_sec(onceki: int | None, aralik: range) -> int:
    """Önce geçen seferki kapı, sonra aralıktakiler; hiçbiri boş değilse işletim sisteminin verdiği boş bir kapı (T-167). Seçilen
    kapı ayara yazılır, sonraki açılışta önce o denenir.
    🔴 05.10.2026: Windows (Hyper-V, WSL, Docker) dinamik kapı bölgesinde 100'lük bloklar ayırabilir (netsh interface ipv4 show
    excludedportrange protocol=tcp). Bu bilgisayarda denemelerin aralığının (56432–56531) tamamı ayrılmış çıktı ve 8 deneme 'boş
    bağlantı noktası bulunamadı' ile durdu; Parity'nin kendi aralığı da bir yeniden başlatmadan sonra ayrılabilir — o zaman Parity
    hiç açılmazdı. İşletim sisteminin verdiği kapı ayrılmış bölgeden gelmez."""
    for kapi in ([onceki] if onceki else []) + list(aralik):
        if kapi_bos(kapi):
            return kapi
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", 0))
        except OSError:
            raise BaslatmaHatasi("boş bağlantı noktası bulunamadı") from None
        kapi = s.getsockname()[1]
    gunluk.warning("bağlantı noktası aralığı (%s–%s) dolu ya da Windows'un ayırdığı bölgede; işletim sisteminin verdiği boş kapı: %s",
                   aralik.start, aralik.stop - 1, kapi)
    return kapi


# ---------------------------------------------------------------- veritabanı

def kume_var() -> bool:
    return (VT_KLASORU / "PG_VERSION").exists()


def kume_kur(gizli: dict) -> None:
    """Yeni veritabanı kümesi: yalnız şifreyle girilir (scram), UTF-8, ICU sıralaması (kutudaki en_US'ye en yakın),
    saat dilimi UTC (kutudaki gibi; uygulama saati kendisi çevirir)."""
    VERI.mkdir(parents=True, exist_ok=True)
    sifre_dosyasi = AYAR / "ilk.tmp"
    sifre_dosyasi.write_text(gizli["sahip"], encoding="utf-8")
    paylasim = UYGULAMA / "pgsql" / "share"
    gecici: Path | None = None
    ek: list = []
    if not str(paylasim).isascii():
        # 🔴 30.09 denemesi: initdb paylaşım klasörünün yolunu SQL'e yazar (COPY … FROM '<yol>/sql_features.txt'); yolda Türkçe
        # harf varsa (C:/Users/Tuğçe/…) UTF-8 küme "invalid byte sequence" ile KURULAMIYOR. Kurulum programı böyle bilgisayarda
        # C:/Parity'yi seçer; yine de Türkçe harfli köke kurulduysa paylaşım klasörü ASCII geçici bir yere kopyalanıp oradan verilir.
        gecici = Path(os.environ.get("ProgramData") or "C:/ProgramData") / f"Parity_kurulum_{secrets.token_hex(4)}"
        shutil.copytree(paylasim, gecici / "share")
        ek = ["-L", gecici / "share"]
        gunluk.info("paylaşım klasörü ASCII olmayan yolda; initdb geçici kopyayla: %s", gecici)
    try:
        calistir([PG / "initdb.exe", "-D", VT_KLASORU, "-U", SAHIP, f"--pwfile={sifre_dosyasi}", "-A", "scram-sha-256",
                  "-E", "UTF8", "--locale-provider=icu", "--icu-locale=en-US", "--no-locale", *ek], ad="veritabanı kümesi", sure=600)
    finally:
        sifre_dosyasi.unlink(missing_ok=True)
        if gecici is not None:
            shutil.rmtree(gecici, ignore_errors=True)
    with open(VT_KLASORU / "postgresql.conf", "a", encoding="utf-8") as conf:
        conf.write("\n# Parity masaüstü (baslat.pyw): yalnız bu bilgisayar, kutudaki gibi UTC\n"
                   "listen_addresses = '127.0.0.1'\nunix_socket_directories = ''\nmax_connections = 40\n"
                   "timezone = 'UTC'\nlog_timezone = 'UTC'\nlogging_collector = on\nlog_directory = 'log'\n"
                   "log_filename = 'postgresql-%a.log'\nlog_truncate_on_rotation = on\nlog_rotation_age = 1d\n"
                   "log_rotation_size = 0\n")


def vt_kapisi_calisan() -> int | None:
    """Küme zaten çalışıyorsa (ör. önceki açılış çöktü) kapısı; çalışmıyorsa None."""
    try:
        sonuc = subprocess.run([str(PG / "pg_ctl.exe"), "-D", str(VT_KLASORU), "status"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=PENCERESIZ, timeout=30, env=_alt_ortam())
    except subprocess.TimeoutExpired:
        return None
    if sonuc.returncode != 0:
        return None
    try:
        return int((VT_KLASORU / "postmaster.pid").read_text(encoding="utf-8", errors="replace").splitlines()[3])
    except (OSError, IndexError, ValueError):
        return None


def vt_baslat(onceki: int | None) -> int:
    calisan = vt_kapisi_calisan()
    if calisan:
        gunluk.info("veritabanı zaten çalışıyor (kapı %s)", calisan)
        return calisan
    kapi = kapi_sec(onceki, VT_KAPILARI)
    calistir([PG / "pg_ctl.exe", "-D", VT_KLASORU, "-l", GUNLUK / "veritabani.log", "-w", "-t", "120", "-o", f"-p {kapi}", "start"],
             ad="veritabanı", sure=180, kalici_cikti=GUNLUK / "pg_ctl.log")
    return kapi


def vt_durdur() -> None:
    if vt_kapisi_calisan():
        try:
            calistir([PG / "pg_ctl.exe", "-D", VT_KLASORU, "-m", "fast", "-w", "-t", "60", "stop"], ad="veritabanı durdurma", sure=90)
        except BaslatmaHatasi:
            gunluk.exception("veritabanı durdurulamadı")


def sahip_adresi(gizli: dict, kapi: int, vt: str = VT_ADI) -> str:
    return f"postgresql://{SAHIP}:{quote(gizli['sahip'], safe='')}@127.0.0.1:{kapi}/{vt}"


def vt_olustur(gizli: dict, kapi: int) -> None:
    import psycopg  # paketteki kütüphane (başlatıcı da paketin Python'uyla çalışır)

    with psycopg.connect(sahip_adresi(gizli, kapi, "postgres"), autocommit=True, connect_timeout=15) as bag:
        if bag.execute("SELECT 1 FROM pg_database WHERE datname = %s", (VT_ADI,)).fetchone() is None:
            bag.execute(f'CREATE DATABASE "{VT_ADI}"')
            gunluk.info("veritabanı oluşturuldu")


def kurulum_adimi(gizli: dict, kapi: int, vt: str = VT_ADI) -> None:
    """Kutudaki kurulum konteynerinin aynısı: göçler + sınırlı uygulama hesabı (her açılışta; tekrarı güvenli). `vt`: geri dönüşte
    yedeğin yüklendiği yan veritabanı (T-73), yoksa asıl veritabanı."""
    calistir([PYTHON, "-s", "-m", "uygulama.kurulum"], ad="kurulum adımı", sure=600, ortam=_alt_ortam({
        "PYTHONPATH": str(ARKA_UC), "VERITABANI_GOC_URL": sahip_adresi(gizli, kapi, vt),
        "UYGULAMA_DB_KULLANICI": UYGULAMA_ROLU, "UYGULAMA_DB_SIFRESI": gizli["uygulama"]}))


def yedek_al(gizli: dict, kapi: int, tur: str) -> Path:
    """pg_dump özel biçim (pg_restore ile geri yüklenir); belgeler ve fotoğraflar veritabanının içindedir, yedeğe girer.
    tur: elle · otomatik · guncelleme · geri_donus_oncesi (T-73: geri dönüşten hemen önceki hâl; silinmez)."""
    YEDEK.mkdir(parents=True, exist_ok=True)
    dosya = YEDEK / f"parity_{tur}_{datetime.now():%Y-%m-%d_%H%M%S}.dump"
    calistir([PG / "pg_dump.exe", "-h", "127.0.0.1", "-p", str(kapi), "-U", SAHIP, "-F", "c", "-f", dosya, VT_ADI],
             ad="yedek", sure=600, ortam=_alt_ortam({"PGPASSWORD": gizli["sahip"]}))
    if tur == "otomatik":
        eskiler = sorted(YEDEK.glob("parity_otomatik_*.dump"))
        for eski in eskiler[:-OTOMATIK_YEDEK_SAYISI]:
            eski.unlink(missing_ok=True)
    gunluk.info("yedek alındı: %s", dosya.name)
    return dosya


# ---------------------------------------------------------------- sunucu

# T-135 sabah tek tuş: kurulum.json anahtarı → uygulamanın ortam değişkeni (arka-uc/uygulama/ayarlar.py)
_SABAH_ORTAMI = (("posta_kaynagi", "POSTA_KAYNAGI"), ("outlook_posta_kutusu", "OUTLOOK_POSTA_KUTUSU"), ("outlook_klasoru", "OUTLOOK_KLASORU"),
                 ("posta_klasoru", "POSTA_KLASORU"), ("posta_pencere_baslangic", "POSTA_PENCERE_BASLANGIC"),
                 ("posta_pencere_bitis", "POSTA_PENCERE_BITIS"), ("posta_pencere_bitis_gunu", "POSTA_PENCERE_BITIS_GUNU"))


# Kurulumda açılan özellikler: tohum → kurulum.json → sunucunun ortamı. Uygulamada hepsi varsayılan KAPALI (AGENTS kural 8); tohumda
# açık olan bu kurulumda açılır. Ürün sahibi 04.10.2026: Tuğçe'nin kurulumunda toplu yükleme, rakamın yeri, tekrar eden fark ve eksik
# ekstre e-postası açık gelsin; 04.10 gece: fotoğraf zorunluluğu da (T-154). Ortam adları uygulamanın okuduğu adlardır
# (arka-uc/uygulama/ayarlar.py).
OZELLIK_ORTAMI = (("islem_mutabakati", "ISLEM_MUTABAKATI"),  # T-42 vadeli / kredi / döviz
                  ("toplu_yukleme", "TOPLU_YUKLEME"),  # T-127 klasörden toplu yükleme + renkli takvim
                  ("kaynak_gosterimi", "KAYNAK_GOSTERIMI"),  # T-132 rakamın yeri
                  ("tekrar_eden_fark", "TEKRAR_EDEN_FARK"),  # T-133 tekrar eden fark
                  ("en_son_ekstre", "EN_SON_EKSTRE"),  # T-196 aynı gün birden çok ekstrede en son gönderilen (öneri)
                  ("ekstre_adi_klasorde", "EKSTRE_ADI_KLASORDE"),  # T-188 görünen adlı kopyalar gün klasöründe (EKSTRELER/ADLI)
                  ("talimat_kontrolu", "TALIMAT_KONTROLU"),  # T-197 hazine talimatı ↔ T-Base vadeli satırı
                  ("doviz_listesi", "DOVIZ_LISTESI"),  # T-42c T-Base döviz (FX) listesi okunur, döviz talimatıyla karşılaştırılır
                  ("yonetici_ozeti", "YONETICI_OZETI"),  # T-194 yöneticiye özet e-postası taslağı (.eml)
                  ("gun_sonu_hatirlatmasi", "GUN_SONU_HATIRLATMASI"),  # T-200 kesim saatinden sonra kapanmamış önceki iş günü için şerit
                  ("eksik_ekstre_taslagi", "EKSIK_EKSTRE_TASLAGI"),  # T-134 eksik ekstre e-posta taslağı
                  ("fotograf_zorunlu", "FOTOGRAF_ZORUNLU"),  # T-154 ilk girişte fotoğraf (yönetici hariç)
                  ("klasor_secici", "KLASOR_SECICI"))  # T-162 gün klasörünün yeri için "Klasör seç…" (Windows penceresi)


def ozellik_ortami(paket: dict) -> dict[str, str]:
    """Kurulumda açık özelliklerin ortam değişkenleri; tohumda olmayan ya da kapalı olan yazılmaz (uygulamanın varsayılanı: kapalı)."""
    return {ad: "true" for anahtar, ad in OZELLIK_ORTAMI if paket.get(anahtar)}  # eski satırlar gibi: doğru sayılan değer açar


def sabah_ortami(paket: dict, veri: Path) -> dict[str, str]:
    """Sabah tek tuşun ortam değişkenleri: kapalıysa hiçbiri (uygulama varsayılanı kapalı). Açıksa gün klasörlerinin kökü tohumdan, yoksa
    <kök>\\veri\\gunler (veri kaldırmada ve güncellemede korunur); öteki ayarlar yalnız tohumda verildiyse (verilmeyen uygulamanın
    varsayılanı: Outlook, kişinin gelen kutusu, 00:00 → ertesi mutabakat günü 12:00)."""
    if not paket.get("sabah_tek_tus"):
        return {}
    ortam = {"SABAH_TEK_TUS": "true", "GUN_KLASORU_KOKU": str(paket.get("gun_klasoru_koku") or (veri / "gunler"))}
    ortam.update({ad: str(paket[anahtar]) for anahtar, ad in _SABAH_ORTAMI if paket.get(anahtar) not in (None, "")})
    return ortam


class Sunucu:
    def __init__(self) -> None:
        self.surec: subprocess.Popen | None = None
        self.kapi = 0

    def baslat(self, gizli: dict, vt_kapisi: int, onceki: int | None, ilk_sifre: str | None) -> None:
        self.kapi = kapi_sec(onceki, SUNUCU_KAPILARI)
        ek = {"PYTHONPATH": str(ARKA_UC),
              "VERITABANI_URL": f"postgresql://{UYGULAMA_ROLU}:{quote(gizli['uygulama'], safe='')}@127.0.0.1:{vt_kapisi}/{VT_ADI}",
              "OTURUM_CEREZ_GUVENLI": "false",  # yalnız bu bilgisayarda, http://127.0.0.1
              "ARAYUZ_KLASORU": str(UYGULAMA / "ekran"), "MARKA_KLASORU": str(UYGULAMA / "marka"),
              "TESSERACT_KOMUTU": str(UYGULAMA / "tesseract" / "tesseract.exe"),
              "TESSDATA_PREFIX": str(UYGULAMA / "tesseract" / "tessdata")}
        paket = paket_bilgisi()
        ek.update(ozellik_ortami(paket))  # T-42, T-127, T-132, T-133, T-134: uygulamada varsayılan kapalı; tohumda açıksa bu kurulumda açık
        if paket.get("standart_arsiv_baglantisi"):  # T-116 standart Excel'de "Attachment File" köprüsü (kurumun arşiv klasörü); yoksa köprü yok
            ek["STANDART_ARSIV_BAGLANTISI"] = str(paket["standart_arsiv_baglantisi"])
        if paket.get("yonetici_ozeti_alicilar"):  # T-194 taslağın alıcıları (virgülle); yoksa taslak alıcısız açılır
            ek["YONETICI_OZETI_ALICILAR"] = str(paket["yonetici_ozeti_alicilar"])
        if paket.get("talimat_klasoru"):  # T-201 hazine talimatlarının klasörü (ağ yolu olabilir); yoksa "Talimatları klasörden al" yok
            ek["TALIMAT_KLASORU"] = str(paket["talimat_klasoru"])
        ek.update(sabah_ortami(paket, VERI))  # T-135 sabah tek tuş: uygulamada varsayılan kapalı; tohumda açıksa ayarlarıyla
        if ilk_sifre:  # yalnız ilk açılışta: hiç kullanıcı yokken uygulama ilk yöneticiyi bu şifreyle açar
            ek.update({"ILK_YONETICI_KULLANICI": YONETICI, "ILK_YONETICI_SIFRE": ilk_sifre})
        cikti = open(GUNLUK / "sunucu.log", "ab")
        self.surec = subprocess.Popen(
            [str(PYTHON), "-s", "-m", "uvicorn", "uygulama.ana:uygulama_olustur", "--factory", "--host", "127.0.0.1",
             "--port", str(self.kapi), "--no-proxy-headers"],
            cwd=str(ARKA_UC), env=_alt_ortam(ek), stdout=cikti, stderr=subprocess.STDOUT,
            creationflags=PENCERESIZ)
        cikti.close()
        bitis = time.monotonic() + 120
        while time.monotonic() < bitis:
            if self.surec.poll() is not None:
                raise BaslatmaHatasi("sunucu açılamadı (ayrıntı: veri\\gunluk\\sunucu.log)")
            try:
                with urllib.request.urlopen(f"{self.adres}api/saglik", timeout=3) as cevap:
                    if cevap.status == 200:
                        gunluk.info("sunucu hazır: %s", self.adres)
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.5)
        raise BaslatmaHatasi("sunucu zamanında açılmadı")

    @property
    def adres(self) -> str:
        return f"http://127.0.0.1:{self.kapi}/"

    def durdur(self) -> None:
        if self.surec is None or self.surec.poll() is not None:
            return
        # Sunucu durum tutmaz; yarım kalan bir işlem veritabanında geri alınır (her yazma tek işlemde). Konsolsuz süreçte Ctrl+Break
        # ulaşmadığı için (30.09 denemesi: 15 sn bekledi) doğrudan kapatılır.
        # T-162: önce süreç AĞACI: sunucunun açtığı klasör seçme penceresi (ayrı python süreci) açık kalırsa Parity kapandıktan sonra da
        # yaşardı; kurulum ve kaldırma onu "Parity açık" sayıp dururdu. Sunucu da bununla kapanır; aşağıdaki yol yine yerinde (yedek).
        try:
            subprocess.run(["taskkill", "/PID", str(self.surec.pid), "/T", "/F"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=PENCERESIZ, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as hata:
            gunluk.warning("sunucunun alt süreçleri kapatılamadı (%s)", type(hata).__name__)
        self.surec.terminate()
        try:
            self.surec.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.surec.kill()
        gunluk.info("sunucu durdu")


class Istemci:
    """Sunucuya ekranın gittiği yoldan gider (oturum çerezi + istek kaynağı başlığı); yalnız standart kütüphane."""

    def __init__(self, adres: str) -> None:
        self.adres = adres.rstrip("/")
        self._acici = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def istek(self, yontem: str, yol: str, govde: object = None, ham: bytes | None = None,
              tur: str = "application/json") -> tuple[int, object]:
        veri = ham if ham is not None else (None if govde is None else json.dumps(govde).encode("utf-8"))
        basliklar = {"X-Istek-Kaynagi": "parity-arayuz"}
        if veri is not None:
            basliklar["Content-Type"] = tur
        try:
            with self._acici.open(urllib.request.Request(self.adres + yol, data=veri, headers=basliklar, method=yontem),
                                  timeout=120) as cevap:
                durum, icerik = cevap.status, cevap.read()
        except urllib.error.HTTPError as hata:
            durum, icerik = hata.code, hata.read()
        try:
            return durum, json.loads(icerik) if icerik else None
        except ValueError:
            return durum, icerik.decode("utf-8", errors="replace")[:300]


def ilk_kayitlar(sunucu: Sunucu, sifre: str, ilk: IlkBilgi, ayar: dict) -> None:
    """İlk açılışın kayıtları ekranın API'sinden (denetim kaydıyla): hesap listesi, onay kademesi, kullanıcı, unvan, fotoğraf.
    Her adım bitince ayar.json'a işlenir; yarıda kalırsa sonraki açılış kalanı yapar."""
    paket = paket_bilgisi()
    yapilan = ayar.setdefault("ilk_kayitlar", {})
    k = Istemci(sunucu.adres)
    durum, cevap = k.istek("POST", "/api/oturum/giris", {"kullaniciAdi": YONETICI, "sifre": sifre})
    if durum != 200:
        raise BaslatmaHatasi("şifre doğru değil" if durum in (401, 403) else f"giriş yapılamadı ({durum})")
    tohum = UYGULAMA / "tohum"
    if not yapilan.get("hesap_listesi") and (tohum / "hesap_listesi.csv").exists():
        durum, cevap = k.istek("POST", "/api/hesaplar/ice-aktar", ham=(tohum / "hesap_listesi.csv").read_bytes(), tur="text/csv")
        if durum != 200:
            raise BaslatmaHatasi(f"hesap listesi yüklenemedi ({durum}: {cevap})")
        gunluk.info("hesap listesi: %s", cevap)
        yapilan["hesap_listesi"] = True
        ayar_kaydet(ayar)
    if not yapilan.get("onay_kademesi"):
        durum, mevcut = k.istek("GET", "/api/ayarlar")
        if durum != 200 or not isinstance(mevcut, dict):
            raise BaslatmaHatasi(f"ayarlar okunamadı ({durum})")
        mevcut["onayKademesi"] = paket.get("onay_kademesi", "tek")
        durum, cevap = k.istek("PUT", "/api/ayarlar", mevcut)
        if durum != 200:
            raise BaslatmaHatasi(f"onay kademesi ayarlanamadı ({durum}: {cevap})")
        yapilan["onay_kademesi"] = True
        ayar_kaydet(ayar)
    sirket = str(paket.get("sirket_kodu", "")).strip()
    if sirket and not yapilan.get("sirket"):
        durum, liste = k.istek("GET", "/api/sirketler/hepsi")
        kodlar = {s.get("kod") for s in liste} if durum == 200 and isinstance(liste, list) else set()
        if sirket.upper() not in kodlar:
            durum, cevap = k.istek("POST", "/api/sirketler", {"kod": sirket, "ad": paket.get("sirket_adi") or sirket})
            if durum not in (201, 409):
                raise BaslatmaHatasi(f"şirket tanımlanamadı ({durum}: {cevap})")
        yapilan["sirket"] = True
        ayar_kaydet(ayar)
    if not ilk.kullanici_adi:  # yalnız yöneticiyle kurulum (sessiz kip; ör. kabul testi boş kutu bekler) — kullanıcıyı yönetici açar
        yapilan.update({"kullanici": True, "profil": True})
    if not yapilan.get("kullanici"):
        govde = {"kullaniciAdi": ilk.kullanici_adi, "adSoyad": ilk.ad_soyad, "rol": "hazirlayan", "sifre": sifre,
                 "sirketler": [sirket] if sirket else []}
        durum, cevap = k.istek("POST", "/api/kullanicilar", govde)
        if durum not in (201, 409):
            raise BaslatmaHatasi(f"kullanıcı açılamadı ({durum}: {cevap})")
        yapilan["kullanici"] = True
        ayar["kullanici_adi"] = ilk.kullanici_adi
        ayar_kaydet(ayar)
    if not yapilan.get("profil"):
        if paket.get("unvan"):
            k.istek("PUT", f"/api/kullanicilar/{quote(ilk.kullanici_adi, safe='')}/profil",
                    {"unvan": paket["unvan"], "adSoyad": ilk.ad_soyad})
        foto = tohum / "fotograf.jpg"
        if foto.exists():
            k.istek("PUT", f"/api/kullanicilar/{quote(ilk.kullanici_adi, safe='')}/fotograf", ham=foto.read_bytes(),
                    tur="application/octet-stream")
        yapilan["profil"] = True
        ayar_kaydet(ayar)
    ayar["ilk_kurulum_tamam"] = True
    ayar_kaydet(ayar)


def sifre_sifirla(gizli: dict, vt_kapisi: int, yeni: str, kullanicilar: list[str]) -> None:
    """Şifremi unuttum: bu bilgisayarın sahibi (veritabanı sahibi hesabıyla) yönetici ve kendi kullanıcısının şifresini
    yeniler; kilit ve açık oturumlar düşer; denetim kaydına yazılır. Uygulamanın kendi şifre kuralıyla (sifre.py)."""
    import psycopg

    if str(ARKA_UC) not in sys.path:
        sys.path.insert(0, str(ARKA_UC))
    from uygulama import denetim, giris_denemesi  # noqa: PLC0415 (paketin kendi kodu)
    from uygulama.sifre import sifre_ozeti

    ozet = sifre_ozeti(yeni, 12)
    with psycopg.connect(sahip_adresi(gizli, vt_kapisi), connect_timeout=15) as bag:
        for ad in kullanicilar:
            satir = bag.execute("UPDATE kullanici SET sifre_ozeti = %s, sifre_degisti = now(), hatali_giris = 0, kilitli_bitis = NULL "
                                "WHERE lower(kullanici_adi) = lower(%s) RETURNING id", (ozet, ad)).fetchone()
            if satir is None:
                continue
            bag.execute("DELETE FROM oturum WHERE kullanici_id = %s", (satir[0],))
            giris_denemesi.basarili_isle(bag, ad)
            denetim.yaz(bag, "sifre_bilgisayarda_yenilendi", kullanici_id=satir[0], kullanici_adi=ad, nesne="kullanici",
                        ayrinti={"kaynak": "masaustu_baslatici"})
        bag.commit()
    gunluk.info("şifre bilgisayarda yenilendi: %s", ", ".join(kullanicilar))


# ---------------------------------------------------------------- akış

class Parity:
    """Açma/kapama akışı; pencere ve sessiz kip aynı sınıfı kullanır."""

    def __init__(self, durum_yaz) -> None:  # type: ignore[no-untyped-def]
        self.durum_yaz = durum_yaz
        self.sunucu = Sunucu()
        self.gizli: dict = {}
        self.vt_kapisi = 0
        self.acik = False

    def ilk_kurulum_gerekli(self) -> bool:
        return not ayarlar().get("ilk_kurulum_tamam")

    def ac(self, ilk: IlkBilgi | None) -> None:
        ayar = ayarlar()
        self.gizli = gizliler()
        yeni_kume = not kume_var()
        if yeni_kume:
            self.durum_yaz("Veritabanı ilk kez hazırlanıyor (1-2 dakika)…")
            kume_kur(self.gizli)
        self.durum_yaz("Veritabanı açılıyor…")
        self.vt_kapisi = vt_baslat(ayar.get("vt_kapisi"))
        vt_olustur(self.gizli, self.vt_kapisi)
        eski_surum = ayar.get("surum")
        if not yeni_kume and eski_surum and eski_surum != surum():
            self.durum_yaz("Güncelleme öncesi yedek alınıyor…")
            yedek_al(self.gizli, self.vt_kapisi, "guncelleme")
        self.durum_yaz("Veritabanı denetleniyor…")
        kurulum_adimi(self.gizli, self.vt_kapisi)
        self.durum_yaz("Parity açılıyor…")
        yapilan = ayar.setdefault("ilk_kayitlar", {})
        if ilk is not None:  # yarıda kalan ilk kurulum sonraki açılışta aynı adla sürsün (şifre yazılmaz)
            ayar.setdefault("ilk_kullanici", ilk.kullanici_adi)
            ayar.setdefault("ilk_ad_soyad", ilk.ad_soyad)
        ilk_sifre = ilk.sifre if ilk is not None and not yapilan.get("yonetici") else None
        self.sunucu.baslat(self.gizli, self.vt_kapisi, ayar.get("sunucu_kapisi"), ilk_sifre)
        if ilk_sifre:  # sunucu sağlıklı açıldıysa ilk yönetici bu şifreyle oluşmuştur (uygulama açılışta açar)
            yapilan["yonetici"] = True
        ayar.update({"vt_kapisi": self.vt_kapisi, "sunucu_kapisi": self.sunucu.kapi, "surum": surum()})
        ayar_kaydet(ayar)
        if ilk is not None and not ayar.get("ilk_kurulum_tamam"):
            self.durum_yaz("İlk kayıtlar yapılıyor…")
            ilk_kayitlar(self.sunucu, ilk.sifre, ilk, ayar)
        self.acik = True

    def yedek(self, tur: str = "elle") -> Path:
        return yedek_al(self.gizli, self.vt_kapisi, tur)

    def geri_don(self, yedek: Path) -> Path:
        """Yedekten geri döner (T-73; sıra ve hata yolu geri_donus.akis): güvenlik yedeğinin yolu. Olmazsa GeriDonusHatasi — asıl
        veri yerinde, sunucu eski veriyle yeniden açılmış (hatanın alanları ne olduğunu söyler)."""
        kapi = self.sunucu.kapi or ayarlar().get("sunucu_kapisi")  # aynı adres: açık tarayıcı sekmesi çalışmayı sürdürür
        adimlar = geri_donus.PgAdimlari(
            pg=PG, kapi=self.vt_kapisi, sahip=SAHIP, sifre=self.gizli["sahip"], arka_uc=ARKA_UC, calistir=calistir, ortam=_alt_ortam,
            durdur=self.sunucu.durdur, guvenlik_yedegi_al=lambda: yedek_al(self.gizli, self.vt_kapisi, "geri_donus_oncesi"),
            kurulum=lambda vt: kurulum_adimi(self.gizli, self.vt_kapisi, vt),
            ac=lambda: self.sunucu.baslat(self.gizli, self.vt_kapisi, kapi, None), ad=VT_ADI)
        try:
            return geri_donus.akis(adimlar, yedek, self.durum_yaz)
        finally:
            ayar = ayarlar()
            if self.sunucu.kapi and ayar.get("sunucu_kapisi") != self.sunucu.kapi:  # eski kapı doluydu: ikinci başlatıcı doğru adresi açsın
                ayar["sunucu_kapisi"] = self.sunucu.kapi
                ayar_kaydet(ayar)

    def kapat(self) -> None:
        if self.acik and self.vt_kapisi:
            ayar = ayarlar()
            bugun = datetime.now().strftime("%Y-%m-%d")
            if ayar.get("son_otomatik_yedek") != bugun:
                try:
                    self.durum_yaz("Kapanmadan önce günün yedeği alınıyor…")
                    yedek_al(self.gizli, self.vt_kapisi, "otomatik")
                    ayar["son_otomatik_yedek"] = bugun
                    ayar_kaydet(ayar)
                except BaslatmaHatasi:
                    gunluk.exception("otomatik yedek alınamadı")
        self.durum_yaz("Parity kapanıyor…")
        self.sunucu.durdur()
        vt_durdur()
        self.acik = False


def kilit_al():  # type: ignore[no-untyped-def]
    """Tek kopya: dosya açık kaldıkça başka bir başlatıcı (ve kurulum programı) Parity'nin açık olduğunu anlar."""
    import msvcrt

    AYAR.mkdir(parents=True, exist_ok=True)
    dosya = open(AYAR / "calisiyor.kilit", "a+")  # noqa: SIM115 (süreç boyunca açık kalmalı)
    try:
        msvcrt.locking(dosya.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        dosya.close()
        return None
    return dosya


def dur_istendi() -> bool:
    istek = AYAR / "dur.istek"
    if istek.exists():
        istek.unlink(missing_ok=True)
        return True
    return False


# ---------------------------------------------------------------- pencere

def pencere(kilit) -> None:  # type: ignore[no-untyped-def]
    import tkinter as tk
    from tkinter import messagebox, ttk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # yüksek çözünürlüklü ekranda bulanık yazı olmasın
    except (AttributeError, OSError):
        pass
    kok = tk.Tk()
    kok.title("Parity")
    kok.resizable(False, False)
    kok.configure(bg="white")
    try:
        kok.iconbitmap(str(UYGULAMA / "parity.ico"))
    except tk.TclError:
        pass
    lacivert, mavi, mavi_koyu, zemin, soluk = "#0B2545", "#2F7FD8", "#2568B5", "#F4F7FB", "#5B6B7F"
    stil = ttk.Style(kok)
    stil.configure("TFrame", background="white")
    stil.configure("TLabel", background="white", font=("Segoe UI", 10), foreground=lacivert)
    stil.configure("Baslik.TLabel", font=("Segoe UI Semibold", 15), foreground=lacivert)
    stil.configure("Soluk.TLabel", foreground=soluk, font=("Segoe UI", 9))
    stil.configure("Hata.TLabel", foreground="#B42318", font=("Segoe UI", 9))
    stil.configure("TButton", font=("Segoe UI", 10), padding=(12, 6))
    # Üst şerit: Parity işareti + ad (kurulum ekranıyla aynı dil); alt şerit: güven notu
    ust = tk.Frame(kok, bg=zemin)
    ust.pack(fill="x")
    try:
        isaret = tk.PhotoImage(file=str(UYGULAMA / "parity.png"))
        tk.Label(ust, image=isaret, bg=zemin).pack(side="left", padx=(20, 10), pady=12)
        kok.isaret = isaret  # type: ignore[attr-defined]  # resim çöpe gitmesin
    except tk.TclError:
        pass
    adlar = tk.Frame(ust, bg=zemin)
    adlar.pack(side="left", padx=(0 if hasattr(kok, "isaret") else 20, 0), pady=12)
    tk.Label(adlar, text="Parity", bg=zemin, fg=lacivert, font=("Segoe UI Semibold", 16)).pack(anchor="w")
    tk.Label(adlar, text="Günlük banka mutabakatı", bg=zemin, fg=soluk, font=("Segoe UI", 9)).pack(anchor="w")
    govde = ttk.Frame(kok, padding=(24, 18, 24, 14))
    govde.pack(fill="both", expand=True)
    alt_serit = tk.Frame(kok, bg=zemin)
    alt_serit.pack(fill="x", side="bottom")
    tk.Label(alt_serit, text="Yalnız bu bilgisayarda çalışır · internete ve dış servislere veri gönderilmez", bg=zemin, fg=soluk,
             font=("Segoe UI", 8)).pack(anchor="w", padx=20, pady=6)
    parity = Parity(lambda metin: kok.after(0, lambda: durum.set(metin)))
    durum = tk.StringVar(value="")

    def dugme(ust_: tk.Misc, metin: str, komut, ana: bool = False) -> tk.Button:  # type: ignore[no-untyped-def]
        renk, uzeri, yazi = (mavi, mavi_koyu, "white") if ana else ("#E8EEF6", "#DCE5F0", lacivert)
        return tk.Button(ust_, text=metin, command=komut, bg=renk, fg=yazi, activebackground=uzeri, activeforeground=yazi, relief="flat",
                         bd=0, padx=16, pady=7, cursor="hand2", font=("Segoe UI Semibold" if ana else "Segoe UI", 10))

    def baglanti(ust_: tk.Misc, metin: str, komut) -> tk.Label:  # type: ignore[no-untyped-def]
        etiket = tk.Label(ust_, text=metin, fg=mavi, bg="white", cursor="hand2", font=("Segoe UI", 9, "underline"))
        etiket.bind("<Button-1>", lambda _olay: komut())
        return etiket

    def temizle() -> None:
        for cocuk in govde.winfo_children():
            cocuk.destroy()

    def baslik(metin: str, alt: str = "") -> None:
        ttk.Label(govde, text=metin, style="Baslik.TLabel").pack(anchor="w")
        if alt:
            ttk.Label(govde, text=alt, wraplength=440, justify="left").pack(anchor="w", pady=(6, 14))

    def calisiyor_ekrani() -> None:
        temizle()
        baslik("Parity çalışıyor", "Tarayıcıda açıldı. Açılmadıysa aşağıdaki düğmeye basın.")
        satir = ttk.Frame(govde)
        satir.pack(anchor="w", pady=(0, 14))
        dugme(satir, "Parity'yi aç", lambda: webbrowser.open(parity.sunucu.adres), ana=True).pack(side="left")
        dugme(satir, "Yedek al", yedek_al_tikla).pack(side="left", padx=8)
        dugme(satir, "Kapat", kapat_sor).pack(side="left")
        ttk.Label(govde, text="Bu pencere açık kaldıkça Parity çalışır. Kapat'a basınca güvenle kapanır; günün yedeği kendiliğinden alınır.",
                  style="Soluk.TLabel", wraplength=440).pack(anchor="w")
        ttk.Label(govde, text=f"Adres: {parity.sunucu.adres}   ·   Sürüm: {surum()}", style="Soluk.TLabel").pack(anchor="w", pady=(4, 0))
        baglantilar = ttk.Frame(govde)
        baglantilar.pack(anchor="w", pady=(10, 0))
        baglanti(baglantilar, "Şifremi unuttum", sifre_penceresi).pack(side="left")
        baglanti(baglantilar, yedek_listesi.PENCERE_BASLIGI, geri_donus_tikla).pack(side="left", padx=(16, 0))  # T-73
        ttk.Label(govde, textvariable=durum, style="Soluk.TLabel", wraplength=440).pack(anchor="w", pady=(8, 0))
        durum.set("")

    def bekleme_ekrani(metin: str, ust_baslik: str = "Parity açılıyor") -> None:
        temizle()
        baslik(ust_baslik, metin)
        cubuk = ttk.Progressbar(govde, mode="indeterminate", length=400)
        cubuk.pack(anchor="w", pady=(0, 10))
        cubuk.start(12)
        ttk.Label(govde, textvariable=durum, style="Soluk.TLabel", wraplength=420).pack(anchor="w")

    def hata_ekrani(neden: str) -> None:
        temizle()
        baslik("Parity açılamadı", f"Neden: {neden}")
        ttk.Label(govde, text=f"Ayrıntı günlükte: {GUNLUK}", style="Soluk.TLabel", wraplength=420).pack(anchor="w", pady=(0, 12))
        dugme(govde, "Kapat", lambda: (parity.kapat(), kok.destroy())).pack(anchor="w")

    def arka_planda(is_, bitince) -> None:  # type: ignore[no-untyped-def]
        def calis() -> None:
            try:
                is_()
            except BaslatmaHatasi as hata:
                gunluk.error("açılamadı: %s", hata)
                kok.after(0, lambda neden=str(hata): hata_ekrani(neden))
                return
            except Exception as hata:  # noqa: BLE001 — beklenmeyen hata da pencerede görünsün, günlükte ayrıntısı
                gunluk.exception("beklenmeyen hata")
                kok.after(0, lambda neden=f"beklenmeyen hata ({type(hata).__name__})": hata_ekrani(neden))
                return
            kok.after(0, bitince)
        threading.Thread(target=calis, daemon=True).start()

    def acildi() -> None:
        calisiyor_ekrani()
        webbrowser.open(parity.sunucu.adres)

    def ac(ilk: IlkBilgi | None) -> None:
        bekleme_ekrani("Birkaç saniye sürer." if ilk is None else "İlk açılış birkaç dakika sürebilir.")
        arka_planda(lambda: parity.ac(ilk), acildi)

    def ilk_kurulum_ekrani(yalniz_sifre: bool = False) -> None:
        paket = paket_bilgisi()
        temizle()
        baslik("Parity'ye hoş geldiniz", karsilama_metni(VERI) if not yalniz_sifre else "Kurulumu tamamlamak için şifrenizi yazın.")
        alanlar = ttk.Frame(govde)
        alanlar.pack(anchor="w", fill="x")
        degerler: dict[str, tk.StringVar] = {}
        satirlar = ([("ad", "Adınız soyadınız", paket.get("ad_soyad", ""), False),
                     ("kullanici", "Kullanıcı adı", paket.get("kullanici_adi", ""), False)] if not yalniz_sifre else [])
        satirlar += [("sifre", "Şifre (en az 12 karakter)", "", True)] + ([] if yalniz_sifre else [("tekrar", "Şifre (tekrar)", "", True)])
        for i, (anahtar, etiket, deger, gizli_mi) in enumerate(satirlar):
            ttk.Label(alanlar, text=etiket).grid(row=i, column=0, sticky="w", pady=4, padx=(0, 12))
            degerler[anahtar] = tk.StringVar(value=deger)
            ttk.Entry(alanlar, textvariable=degerler[anahtar], width=30, show="•" if gizli_mi else "").grid(row=i, column=1, sticky="w")
        if not yalniz_sifre:
            ttk.Label(govde, text="Aynı şifre 'yonetici' kullanıcısı için de geçerlidir (hesap listesi ve ayarlar için).",
                      style="Soluk.TLabel", wraplength=420).pack(anchor="w", pady=(8, 0))
        uyari = ttk.Label(govde, text="", style="Hata.TLabel", wraplength=420)
        uyari.pack(anchor="w", pady=(6, 0))

        def gonder() -> None:
            sifre = degerler["sifre"].get()
            if yalniz_sifre:
                kayit = ayarlar()
                bilgi = IlkBilgi(kayit.get("ilk_kullanici") or paket.get("kullanici_adi", ""),
                                 kayit.get("ilk_ad_soyad") or paket.get("ad_soyad", ""), sifre)
            else:
                bilgi = IlkBilgi(degerler["kullanici"].get().strip(), degerler["ad"].get().strip(), sifre)
                if not bilgi.kullanici_adi or not bilgi.ad_soyad:
                    uyari.configure(text="Ad soyad ve kullanıcı adı boş olamaz.")
                    return
                if bilgi.kullanici_adi.casefold() == YONETICI:
                    uyari.configure(text="Bu kullanıcı adı ayrılmış; başka bir ad yazın.")
                    return
                if sifre != degerler["tekrar"].get():
                    uyari.configure(text="İki şifre aynı değil.")
                    return
            if len(sifre) < EN_KISA_SIFRE or len(sifre.encode("utf-8")) > 72:
                uyari.configure(text="Şifre en az 12 karakter olmalı.")
                return
            ac(bilgi)

        dugme(govde, "Kur ve başlat" if not yalniz_sifre else "Devam", gonder, ana=True).pack(anchor="w", pady=(12, 0))

    def yedek_al_tikla() -> None:
        durum.set("Yedek alınıyor…")

        def is_() -> None:
            dosya = parity.yedek("elle")
            kok.after(0, lambda: (durum.set(f"Yedek alındı: {dosya.name}"), os.startfile(str(YEDEK))))  # noqa: S606
        threading.Thread(target=lambda: _guvenli(is_), daemon=True).start()

    def _guvenli(is_) -> None:  # type: ignore[no-untyped-def]
        try:
            is_()
        except Exception as hata:  # noqa: BLE001
            gunluk.exception("işlem başarısız")
            kok.after(0, lambda metin=f"Olmadı: {hata}": durum.set(metin))

    def sifre_penceresi() -> None:
        ust = tk.Toplevel(kok)
        ust.title("Şifremi unuttum")
        ust.configure(bg="white")
        ust.resizable(False, False)
        try:
            ust.iconbitmap(str(UYGULAMA / "parity.ico"))
        except tk.TclError:
            pass
        cerceve = ttk.Frame(ust, padding=20)
        cerceve.pack()
        ttk.Label(cerceve, text="Yeni şifrenizi iki kez yazın. Hem kendi kullanıcınızın hem 'yonetici'nin şifresi olur.",
                  wraplength=360).pack(anchor="w", pady=(0, 10))
        birinci, ikinci = tk.StringVar(), tk.StringVar()
        alanlar_ = ttk.Frame(cerceve)
        alanlar_.pack(anchor="w")
        for sira, (etiket, degisken) in enumerate((("Yeni şifre (en az 12 karakter)", birinci), ("Yeni şifre (tekrar)", ikinci))):
            ttk.Label(alanlar_, text=etiket).grid(row=sira, column=0, sticky="w", padx=(0, 10), pady=3)
            ttk.Entry(alanlar_, textvariable=degisken, show="•", width=26).grid(row=sira, column=1, sticky="w", pady=3)
        uyari = ttk.Label(cerceve, text="", style="Hata.TLabel")
        uyari.pack(anchor="w")

        def yenile() -> None:
            if birinci.get() != ikinci.get():
                uyari.configure(text="İki şifre aynı değil.")
                return
            if len(birinci.get()) < EN_KISA_SIFRE or len(birinci.get().encode("utf-8")) > 72:
                uyari.configure(text="Şifre en az 12 karakter olmalı.")
                return
            adlar = [YONETICI] + ([ayarlar()["kullanici_adi"]] if ayarlar().get("kullanici_adi") else [])
            try:
                sifre_sifirla(parity.gizli, parity.vt_kapisi, birinci.get(), adlar)
            except Exception:  # noqa: BLE001
                gunluk.exception("şifre yenilenemedi")
                uyari.configure(text="Şifre yenilenemedi; ayrıntı günlükte.")
                return
            ust.destroy()
            messagebox.showinfo("Parity", "Şifre değişti. Yeni şifrenizle girebilirsiniz.")

        dugme(cerceve, "Şifreyi değiştir", yenile, ana=True).pack(anchor="w", pady=(10, 0))

    geri_donus_suruyor = threading.Event()  # T-73: sürerken pencere kapanmaz, dur.istek bekletilir (veritabanı yarıda durmasın)

    def geri_donus_tikla() -> None:
        geri_donus_penceresi.ac(kok, yedek_listesi.listele(YEDEK), geri_don_basla, dugme, UYGULAMA / "parity.ico")

    def geri_don_basla(yedek: yedek_listesi.Yedek) -> None:
        geri_donus_suruyor.set()
        bekleme_ekrani(yedek_listesi.BEKLEME, yedek_listesi.BEKLEME_BASLIGI)

        def is_() -> None:
            try:
                guvenlik = parity.geri_don(yedek.yol)
            except geri_donus.GeriDonusHatasi as hata:
                kok.after(0, lambda neden=hata: geri_donus_bitti(None, neden))
                return
            except Exception:  # noqa: BLE001 — akış başlamadan (adımlar kurulurken) çıkan hata: hiçbir şeye dokunulmadı
                gunluk.exception("yedekten geri dönüş başlamadı")
                beklenmeyen = geri_donus.GeriDonusHatasi("beklenmeyen", veri_yerinde=True, sunucu_acik=True, guvenlik=None)
                kok.after(0, lambda: geri_donus_bitti(None, beklenmeyen))
                return
            kok.after(0, lambda: geri_donus_bitti(yedek_listesi.basari_metni(yedek, guvenlik), None))
        threading.Thread(target=is_, daemon=True).start()

    def geri_donus_bitti(basari: str | None, hata: geri_donus.GeriDonusHatasi | None) -> None:
        geri_donus_suruyor.clear()
        if hata is not None and not hata.sunucu_acik:
            hata_ekrani(hata.metin)
            return
        calisiyor_ekrani()
        if hata is None:
            durum.set(basari or "")
            messagebox.showinfo(yedek_listesi.PENCERE_BASLIGI, basari or "")
        else:
            messagebox.showwarning(yedek_listesi.OLMADI_BASLIGI, hata.metin)

    def kapat_sor() -> None:
        if geri_donus_suruyor.is_set():
            messagebox.showinfo("Parity", yedek_listesi.SURUYOR)
            return
        if parity.acik and not messagebox.askyesno("Parity", "Parity kapatılsın mı?"):
            return
        kapat()

    def kapat() -> None:
        bekleme_ekrani("Parity güvenle kapanıyor…")
        arka_planda(parity.kapat, kok.destroy)

    def dur_izle() -> None:
        if not geri_donus_suruyor.is_set() and dur_istendi():
            kapat()
            return
        kok.after(1000, dur_izle)

    kok.protocol("WM_DELETE_WINDOW", kapat_sor)
    kok.geometry("+%d+%d" % (kok.winfo_screenwidth() // 2 - 240, kok.winfo_screenheight() // 3 - 120))
    if parity.ilk_kurulum_gerekli():
        # İlk yönetici oluştuysa (önceki açılış yarıda kaldı) yalnız şifre sorulur; oluşmadıysa bütün form
        ilk_kurulum_ekrani(yalniz_sifre=bool(ayarlar().get("ilk_kayitlar", {}).get("yonetici")))
    else:
        ac(None)
    kok.after(1000, dur_izle)
    kok.mainloop()
    kilit.close()


def sessiz_geri_don(parity: Parity, istenen: str) -> bool:
    """Sessiz kipte yedekten geri dönüş (T-73 denemeleri): `istenen` veri\\yedek altındaki yedeğin adı ya da tam yolu. Sonuç
    veri\\ayar\\geri_donus.sonuc'a (JSON: durum tamam | olmadi, yedek, guvenlik_yedegi, asama, neden) ve günlüğe yazılır."""
    yol = Path(istenen) if Path(istenen).is_absolute() else YEDEK / istenen
    sonuc = {"yedek": yol.name}
    if not yol.is_file():
        sonuc.update(durum="olmadi", asama="dosya_yok", neden="yedek dosyası yok")
    else:
        try:
            sonuc.update(durum="tamam", guvenlik_yedegi=parity.geri_don(yol).name)
        except geri_donus.GeriDonusHatasi as hata:
            sonuc.update(durum="olmadi", asama=hata.asama, neden=hata.metin, guvenlik_yedegi=hata.guvenlik.name if hata.guvenlik else "")
    _json_yaz(AYAR / "geri_donus.sonuc", sonuc)
    gunluk.info("sessiz geri dönüş: %s", sonuc)
    return sonuc["durum"] == "tamam"


def sessiz(kilit) -> int:  # type: ignore[no-untyped-def]
    """Pencere açmadan (denemeler): ilk kurulum bilgisi ortamdan; dur.istek görülünce kapanır. PARITY_GERI_DON verilmişse açıldıktan
    sonra o yedeğe geri döner (hazır bilgisi ondan sonra yazılır); geri dönülemediyse çıkış kodu 1."""
    parity = Parity(lambda metin: gunluk.info("durum: %s", metin))
    ilk = None
    if parity.ilk_kurulum_gerekli():
        kayit = ayarlar()
        ilk = IlkBilgi(kayit.get("ilk_kullanici") or os.environ.get("PARITY_ILK_KULLANICI", ""),
                       kayit.get("ilk_ad_soyad") or os.environ.get("PARITY_ILK_AD_SOYAD", ""), os.environ.get("PARITY_ILK_SIFRE", ""))
        if len(ilk.sifre) < EN_KISA_SIFRE:
            gunluk.error("sessiz ilk kurulum: PARITY_ILK_SIFRE (en az 12 karakter) gerekli; PARITY_ILK_KULLANICI boşsa yalnız yönetici açılır")
            kilit.close()
            return 1
    geri_donuldu = True
    try:
        parity.ac(ilk)
        istenen = os.environ.get("PARITY_GERI_DON", "").strip()
        if istenen:
            geri_donuldu = sessiz_geri_don(parity, istenen)
        (AYAR / "hazir.bilgi").write_text(parity.sunucu.adres, encoding="utf-8")
        while not dur_istendi():
            time.sleep(0.5)
    except BaslatmaHatasi as hata:
        gunluk.error("açılamadı: %s", hata)
        return 1
    except Exception:  # noqa: BLE001 — beklenmeyen hata da günlüğe düşsün (sessiz kipte ekran yok)
        gunluk.exception("beklenmeyen hata")
        return 1
    finally:
        parity.kapat()
        (AYAR / "hazir.bilgi").unlink(missing_ok=True)
        kilit.close()
    return 0 if geri_donuldu else 1


def main() -> int:
    try:  # günlük dosyası açılmadan ÖNCE: açık dosya veri klasörünün taşınmasını engellerdi
        tasinan, ertelenen = temiz_baslangic(paket_bilgisi(), VERI, datetime.now()), None
    except OSError as hata:  # Parity / veritabanı açık ya da dosya kilitli: eski veriyle açılır, sonraki açılışta yeniden denenir
        tasinan, ertelenen = None, hata
    _gunlugu_kur()
    gunluk.info("başlatıcı açıldı (sürüm %s, kök %s)", surum(), KOK)
    if tasinan is not None:
        gunluk.info("temiz başlangıç: eski veri klasörü silinmeden taşındı → %s", tasinan)
    if ertelenen is not None:
        gunluk.warning("temiz başlangıç ertelendi (eski veri klasörü taşınamadı; sonraki açılışta yeniden denenecek): %s", ertelenen)
    kilit = kilit_al()
    if kilit is None:  # zaten açık: yalnız tarayıcıyı aç
        kapi = ayarlar().get("sunucu_kapisi")
        if kapi:
            webbrowser.open(f"http://127.0.0.1:{kapi}/")
        return 0
    veri_korumasi.verileri_koru(VERI, KOK, tasinan)  # T-165: tek kopya açıkken, her kipte; kurulum programını hiç çalıştırmayan kurulumda da
    if "--sessiz" in sys.argv:
        return sessiz(kilit)
    pencere(kilit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
