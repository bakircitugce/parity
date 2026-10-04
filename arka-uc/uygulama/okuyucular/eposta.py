"""
Outlook e-postası (.msg) okuyucusu (T-21/T-31) — bankaların gönderdiği e-postadan konu, gönderen, zaman, gövde metni ve ekler.

- .msg bir OLE kabıdır (MS-OXMSG): her özellik `__substg1.0_PPPPTTTT` akışında (PPPP özellik, TTTT tür: 001F UTF-16, 001E
  kod sayfalı metin, 0102 ikili); ekler `__attach_version1.0_#N` depolarında (3701 içerik, 3707/3704 ad, 3705 yöntem);
  sabit boyutlu özellikler (zaman, kod sayfası, ek yöntemi) `__properties_version1.0` akışında 16 baytlık kayıtlardır.
- Kod sayfası mesajın kendi özelliğinden (0x3FFD, yoksa 0x3FDE) okunur; Türk bankalarının e-postaları çoğunlukla
  Windows-1254'tür. Bilinmiyorsa 1254 varsayılır (ekran metni değil, kaynak metindir; yanlış çözülürse okuyucu tanımaz).
- Gövde: düz metin (0x1000) varsa o; yoksa HTML gövdeden (0x1013) etiketler atılarak metin. Garanti gibi bankalar ekstreyi
  ekte değil gövdede tablo olarak gönderir: gövde metni de belge adayıdır (T-34d).
- Yalnız "değer olarak" eklenen ekler (yöntem 1) içerikle döner; gömülü mesaj ve OLE nesneleri ad ve nedenle `atlananlar`da
  listelenir — sessizce yok sayılmaz. Gerçek örnekler: testler/ornekler/eposta/ (maskeli).
- İnternet e-postası (.eml, RFC 822; web Outlook / PWA e-postayı böyle indirir) da aynı `Eposta` yapısına çözülür
  (`oku(icerik, "eml")`, standart kütüphane); ek ve gövde kuralları aynıdır.
"""

from __future__ import annotations

import email
import email.policy
import io
import re
import struct
from dataclasses import dataclass, field
from html.parser import HTMLParser
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr, parsedate_to_datetime

import olefile

from .tablo import OkumaHatasi

VARSAYILAN_KOD_SAYFASI = 1254
_KOD_SAYFALARI = {65001: "utf-8", 20127: "ascii", 28599: "iso-8859-9", 1200: "utf-16-le"}
_FILETIME_SIFIRI = datetime(1601, 1, 1, tzinfo=timezone.utc)
_ETIKET = re.compile(r"<[^>]+>")
_BOSLUK = re.compile(r"[ \xa0]+")  # sekme korunur: tablo hücrelerinin ayracıdır


@dataclass(frozen=True)
class Ek:
    ad: str
    icerik: bytes
    mime: str = ""


@dataclass(frozen=True)
class Eposta:
    konu: str
    gonderen_adi: str
    gonderen_adres: str
    gonderim: datetime | None  # UTC; mesajda yoksa None
    mesaj_kimligi: str
    govde: str  # düz metin (HTML'den türetilmiş olabilir)
    ekler: tuple[Ek, ...]
    kod_sayfasi: int
    atlananlar: tuple[str, ...] = field(default_factory=tuple)  # okunamayan ekler: "ad: neden"


def _kodlama(kod_sayfasi: int) -> str:
    return _KOD_SAYFALARI.get(kod_sayfasi, f"cp{kod_sayfasi}")


def _sabit_ozellikler(ole: olefile.OleFileIO, yol: str, bas: int) -> dict[int, tuple[int, bytes]]:
    """`__properties_version1.0` akışındaki sabit boyutlu özellikler: özellik → (tür, 8 baytlık değer)."""
    if not ole.exists(yol):
        return {}
    ham = ole.openstream(yol).read()
    sonuc: dict[int, tuple[int, bytes]] = {}
    for k in range(bas, len(ham) - 15, 16):
        tur, ozellik = struct.unpack_from("<HH", ham, k)
        sonuc[ozellik] = (tur, ham[k + 8:k + 16])
    return sonuc


def _tam_sayi(ozellikler: dict[int, tuple[int, bytes]], ozellik: int) -> int | None:
    kayit = ozellikler.get(ozellik)
    if kayit is None or kayit[0] not in (0x0003, 0x0014):
        return None
    return struct.unpack_from("<i" if kayit[0] == 0x0003 else "<q", kayit[1])[0]


def _zaman(ozellikler: dict[int, tuple[int, bytes]], ozellik: int) -> datetime | None:
    kayit = ozellikler.get(ozellik)
    if kayit is None or kayit[0] != 0x0040:
        return None
    yuz_nano = struct.unpack_from("<Q", kayit[1])[0]
    if yuz_nano == 0:
        return None
    return _FILETIME_SIFIRI + timedelta(microseconds=yuz_nano // 10)


def _kod_sayfali_coz(ham: bytes, kodlama: str) -> str:
    """Kod sayfalı (001E) metin: bildirilen kod sayfasıyla çözülemiyorsa Windows-1254 (Türk bankaları). 🔴 Gerçek örnekler:
    Garanti ve İş Bankası e-postaları kod sayfasını 65001 (UTF-8) bildiriyor ama metin 1254 ("Günlük", "Özeti")."""
    for aday in (kodlama, _kodlama(VARSAYILAN_KOD_SAYFASI)):
        try:
            return ham.decode(aday)
        except (UnicodeDecodeError, LookupError):
            continue
    return ham.decode(_kodlama(VARSAYILAN_KOD_SAYFASI), "replace")


def _metin(ole: olefile.OleFileIO, depo: str, ozellik: int, kodlama: str) -> str:
    """Metin özelliği: önce UTF-16 (001F), yoksa kod sayfalı (001E); ikisi de yoksa ""."""
    for tur, coz in (("001F", lambda b: b.decode("utf-16-le", "replace")), ("001E", lambda b: _kod_sayfali_coz(b, kodlama))):
        yol = f"{depo}__substg1.0_{ozellik:04X}{tur}"
        if ole.exists(yol):
            return coz(ole.openstream(yol).read()).rstrip("\x00")
    return ""


def _ikili(ole: olefile.OleFileIO, depo: str, ozellik: int) -> bytes | None:
    yol = f"{depo}__substg1.0_{ozellik:04X}0102"
    return ole.openstream(yol).read() if ole.exists(yol) else None


class _HtmlMetin(HTMLParser):
    """HTML gövde → satırlar. Tablo satırı (≥ 2 hücre) tek metin satırı, hücreler sekmeyle; hücre içindeki paragraflar boşlukla birleşir.
    Tek hücreli satır (yerleşim kabı) ve tablo dışı metin: her paragraf/blok ayrı satır. Kaynak satır sonları anlamsızdır.
    Garanti'nin .eml'i böyle: sayfa yerleşimi iç içe tablolarla, hareket tablosu 6 hücreli satırlarla, "Hesap No"/"IBAN" paragraflarla (T-52)."""

    _BLOK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6"}
    _ATLA = {"script", "style", "head", "title"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._yigin: list[dict] = [{"tur": "kok", "satirlar": [], "tampon": []}]
        self._atla = 0

    def _kap(self) -> dict:
        return self._yigin[-1]

    def _satiri_bitir(self) -> None:
        kap = self._kap()
        metin = _BOSLUK.sub(" ", "".join(kap["tampon"])).strip()
        kap["tampon"] = []
        if metin or (kap["satirlar"] and kap["satirlar"][-1]):
            kap["satirlar"].append(metin)

    def handle_starttag(self, tag: str, attrs: list) -> None:  # type: ignore[type-arg]
        if tag in self._ATLA:
            self._atla += 1
        elif tag == "br":
            self._satiri_bitir()
        elif tag in ("table", "tr", "td", "th"):
            self._satiri_bitir()
            self._yigin.append({"tur": "hucre" if tag in ("td", "th") else tag, "satirlar": [], "tampon": [], "hucreler": []})
        elif tag in self._BLOK:
            self._satiri_bitir()

    def handle_endtag(self, tag: str) -> None:
        if tag in self._ATLA:
            self._atla = max(0, self._atla - 1)
            return
        if tag in ("td", "th", "tr", "table"):
            hedef = "hucre" if tag in ("td", "th") else tag
            if not any(k["tur"] == hedef for k in self._yigin[1:]):
                return  # eşleşmeyen kapanış: yok sayılır
            while self._yigin[-1]["tur"] != hedef:  # kapanmamış iç etiketler kapanır
                self._kapat()
            self._kapat()
        elif tag in self._BLOK:
            self._satiri_bitir()

    def _kapat(self) -> None:
        self._satiri_bitir()
        kap = self._yigin.pop()
        ust = self._kap()
        if kap["tur"] == "hucre":
            ust.setdefault("hucreler", []).append([s for s in kap["satirlar"] if s])
        elif kap["tur"] == "tr":
            hucreler = kap.get("hucreler", [])
            if len(hucreler) >= 2:
                ust["satirlar"].append("\t".join(" ".join(h) for h in hucreler))
            else:
                for h in hucreler:
                    ust["satirlar"].extend(h)
                ust["satirlar"].extend(s for s in kap["satirlar"] if s)
        else:  # table
            ust["satirlar"].extend(kap["satirlar"])
            for h in kap.get("hucreler", []):  # tr dışında kalmış hücreler
                ust["satirlar"].extend(h)

    def handle_data(self, veri: str) -> None:
        if not self._atla:
            self._kap()["tampon"].append(veri)

    def metin(self) -> str:
        while len(self._yigin) > 1:
            self._kapat()
        self._satiri_bitir()
        satirlar = [re.sub(r" *\t *", "\t", s).strip(" ") for s in self._kap()["satirlar"]]
        sonuc: list[str] = []
        for satir in satirlar:  # boş satır yığınları tek boş satıra iner
            if satir.strip() or (sonuc and sonuc[-1].strip()):
                sonuc.append(satir if satir.strip() else "")
        return "\n".join(sonuc)


def _html_metni(html: str) -> str:
    ayristirici = _HtmlMetin()
    try:
        ayristirici.feed(html)
        ayristirici.close()
    except Exception:  # noqa: BLE001 — bozuk HTML: etiketler düz silinir (eski yöntem), sessiz kalınmaz
        return "\n".join(_BOSLUK.sub(" ", s).strip() for s in _ETIKET.sub(" ", re.sub(r"(?i)<br\s*/?>|</p>|</tr>|</div>", "\n", html)).splitlines() if s.strip())
    return ayristirici.metin()


def _ekler(ole: olefile.OleFileIO, kodlama: str, kok: str = "", derinlik: int = 0) -> tuple[list[Ek], list[str]]:
    """`kok` altındaki (boş: mesajın kendisi) ek depoları. Yöntem 5 = iletilen/gömülü mesaj: ekleri `__substg1.0_3701000D` alt deposunda,
    aynı yapıyla — 🔴 gerçek HSBC 16.06 (T-117): MT940 dosyaları iletilen mesajın içindeydi, "gömülü nesne" diye atlanıyordu. En çok 3 kat
    (iletilenin iletileni); gömülü OLE nesnesi (yöntem 6) yine atlanır."""
    ekler: list[Ek] = []
    atlananlar: list[str] = []
    seviye = kok.count("/")
    depolar = sorted({"/".join(yol[: seviye + 1]) for yol in ole.listdir(streams=True, storages=True)
                      if len(yol) > seviye and "/".join(yol[:seviye]) + ("/" if seviye else "") == kok and yol[seviye].startswith("__attach_version1.0_#")})
    for depo in depolar:
        on_ek = f"{depo}/"
        ad_ham = _metin(ole, on_ek, 0x3707, kodlama) or _metin(ole, on_ek, 0x3704, kodlama)
        ad = ad_ham or depo.rsplit("/", 1)[-1]
        yontem = _tam_sayi(_sabit_ozellikler(ole, f"{on_ek}__properties_version1.0", 8), 0x3705)
        icerik = _ikili(ole, on_ek, 0x3701)
        if yontem == 5 and derinlik < 3:
            ic_ekler, ic_atlananlar = _ekler(ole, kodlama, f"{on_ek}__substg1.0_3701000D/", derinlik + 1)
            ekler += ic_ekler
            atlananlar += ic_atlananlar
            if not ic_ekler and not ic_atlananlar:
                atlananlar.append(f"{ad_ham or 'iletilen e-posta'}: iletilen e-postada ek yok")
            continue
        if yontem not in (None, 1) or icerik is None:
            atlananlar.append(f"{ad}: gömülü nesne ya da içeriksiz ek (yöntem {yontem})")
            continue
        ekler.append(Ek(ad, icerik, _metin(ole, on_ek, 0x370E, kodlama)))
    return ekler, atlananlar


def _eml_oku(icerik: bytes) -> Eposta:
    """İnternet e-postası (RFC 822 / MIME): başlıklar, ilk metin gövdesi, değer olarak gelen ekler."""
    try:
        ileti = email.message_from_bytes(icerik, policy=email.policy.default)
    except Exception as hata:  # noqa: BLE001
        raise OkumaHatasi("dosya", f"e-posta (.eml) çözülemedi: {type(hata).__name__}") from None
    if not ileti.keys():
        raise OkumaHatasi("dosya", "e-posta (.eml) başlığı yok")
    ad, adres = parseaddr(str(ileti.get("From", "")))
    gonderim: datetime | None = None
    if ileti.get("Date"):
        try:
            gonderim = parsedate_to_datetime(str(ileti["Date"]))
            if gonderim.tzinfo is None:
                gonderim = gonderim.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            gonderim = None
    ekler: list[Ek] = []
    atlananlar: list[str] = []
    for parca in ileti.iter_attachments():
        ek_adi = parca.get_filename() or ""
        veri = parca.get_payload(decode=True) if parca.get_content_type() != "message/rfc822" else None
        if not isinstance(veri, bytes):
            atlananlar.append(f"{ek_adi or parca.get_content_type()}: gömülü mesaj ya da içeriksiz ek")
            continue
        ekler.append(Ek(ek_adi or f"ek-{len(ekler) + 1}", veri, parca.get_content_type()))
    govde = ""
    govde_parcasi = ileti.get_body(preferencelist=("plain", "html"))
    if govde_parcasi is not None:
        try:
            metin = str(govde_parcasi.get_content())
        except (LookupError, UnicodeDecodeError):  # bilinmeyen/bozuk karakter seti: ham baytlar Windows-1254 varsayılır
            metin = (govde_parcasi.get_payload(decode=True) or b"").decode(_kodlama(VARSAYILAN_KOD_SAYFASI), "replace")
        govde = metin if govde_parcasi.get_content_type() == "text/plain" else _html_metni(metin)
    return Eposta(konu=str(ileti.get("Subject", "")).strip(), gonderen_adi=ad.strip(), gonderen_adres=adres.strip(), gonderim=gonderim,
                  mesaj_kimligi=str(ileti.get("Message-ID", "")).strip(), govde=govde, ekler=tuple(ekler), kod_sayfasi=65001,
                  atlananlar=tuple(atlananlar))


def oku(icerik: bytes, bicim: str = "msg") -> Eposta:
    """E-postayı çözer: "msg" Outlook OLE kabı, "eml" internet e-postası. Açılamazsa OkumaHatasi("dosya")."""
    if bicim == "eml":
        return _eml_oku(icerik)
    try:
        ole = olefile.OleFileIO(io.BytesIO(icerik))
    except Exception as hata:  # noqa: BLE001 — olefile birçok özel hata türü fırlatır
        raise OkumaHatasi("dosya", f"Outlook e-postası (.msg) açılamadı: {type(hata).__name__}") from None
    try:
        ozellikler = _sabit_ozellikler(ole, "__properties_version1.0", 32)
        kod_sayfasi = _tam_sayi(ozellikler, 0x3FFD) or _tam_sayi(ozellikler, 0x3FDE) or VARSAYILAN_KOD_SAYFASI
        kodlama = _kodlama(kod_sayfasi)
        try:
            "".encode(kodlama)
        except LookupError:
            kodlama, kod_sayfasi = _kodlama(VARSAYILAN_KOD_SAYFASI), VARSAYILAN_KOD_SAYFASI
        govde = _metin(ole, "", 0x1000, kodlama)
        if not govde.strip():
            html = _ikili(ole, "", 0x1013)
            govde = _html_metni(_kod_sayfali_coz(html, kodlama) if html else _metin(ole, "", 0x1013, kodlama))
        ekler, atlananlar = _ekler(ole, kodlama)
        return Eposta(
            konu=_metin(ole, "", 0x0037, kodlama).strip(),
            gonderen_adi=_metin(ole, "", 0x0C1A, kodlama).strip(),
            gonderen_adres=(_metin(ole, "", 0x5D01, kodlama) or _metin(ole, "", 0x0C1F, kodlama)).strip(),
            gonderim=_zaman(ozellikler, 0x0039) or _zaman(ozellikler, 0x0E06),
            mesaj_kimligi=_metin(ole, "", 0x1035, kodlama).strip(),
            govde=govde,
            ekler=tuple(ekler),
            kod_sayfasi=kod_sayfasi,
            atlananlar=tuple(atlananlar),
        )
    finally:
        ole.close()
