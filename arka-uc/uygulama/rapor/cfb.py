"""
En küçük Compound File Binary (CFB / OLE2 yapısal depolama) YAZICISI — Excel'e gömülen nesnelerin kabı (T-116, gomme.py).

Yalnız yazar; okuma için olefile var (okuyucular/eposta.py). Tek düzey: kök + akışlar (alt depo yok) — Excel'in "simge olarak
gömülü nesne"si bundan fazlasını istemez. Üretilen dosyayı olefile uyarısız okur (testler/test_cfb.py), Excel ve OLE32 açar.

Biçim (MS-CFB sürüm 3, 512 baytlık sektör):
- Başlık 512 bayt: imza D0CF11E0A1B11AE1 · CLSID 0 · küçük sürüm 0x003E · büyük sürüm 3 · bayt sırası FFFE · sektör kayması 9
  (512) · mini sektör kayması 6 (64) · dizin sektör sayısı 0 (v3'te hep 0) · FAT sektör sayısı · ilk dizin sektörü · işlem imzası 0 ·
  mini akış kesmesi 4096 · ilk mini FAT sektörü + sayısı · ilk DIFAT sektörü + sayısı · 109 DIFAT girdisi (FAT sektörlerinin
  yerleri; boşlar FREESECT).
- Sektörler başlıktan sonra 0'dan numaralanır. FAT her sektör için "zincirde sonraki sektör"ü tutar: ENDOFCHAIN zincir sonu,
  FATSECT FAT'ın kendi sektörü, DIFSECT DIFAT sektörü, FREESECT boş. 109'dan çok FAT sektörü gerekirse (≈ 6,8 MB üstü) kalan
  yerler DIFAT sektörlerine yazılır (sektör başına 127 girdi + sonraki DIFAT sektörü; sonuncusu ENDOFCHAIN).
- Dizin girdisi 128 bayt: ad UTF-16LE (64 bayt alan; uzunluk NUL dahil bayt) · tür (1 depo, 2 akış, 5 kök) · renk (0 kırmızı,
  1 siyah) · sol/sağ kardeş ve çocuk (NOSTREAM = yok) · CLSID · durum bitleri 0 · zaman damgaları 0 · başlangıç sektörü · boyut
  (u64). Kök girdisi 0 numaradır, çocuğu akış ağacının kökü. Akışlar CFB sıralamasıyla (önce ad uzunluğu, sonra büyük harfe
  çevrilmiş kod birimleri) dizine yazılır ve dengeli ikili arama ağacı olarak bağlanır (kök = sıralı listenin sol-orta elemanı);
  en alt kattaki düğümler kırmızı, üsttekiler siyah — kırmızı-siyah kuralı tutar. Excel'in yazdığıyla aynı düzen: 2 akışta
  küçük ad kök (siyah), büyüğü sağ çocuk (kırmızı); 3 akışta orta siyah, iki yan kırmızı.
- 4096 bayttan KÜÇÜK akışlar mini akışta durur (kök girdisinin akışı; 64 baytlık mini sektörler, mini FAT); büyükler normal
  sektörlerde. Boş akış: başlangıç ENDOFCHAIN, boyut 0.
- Sektör yerleşimi: büyük akışlar · mini akış · mini FAT · dizin · FAT · DIFAT. Dosya boyutu 512'nin katı.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass, field

SEKTOR, MINI_SEKTOR, MINI_KESME = 512, 64, 4096
ENDOFCHAIN, FREESECT, FATSECT, DIFSECT, NOSTREAM = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD, 0xFFFFFFFC, 0xFFFFFFFF
IMZA = bytes.fromhex("D0CF11E0A1B11AE1")
KOK, DEPO, AKIS = 5, 1, 2
KIRMIZI, SIYAH = 0, 1
BASLIKTA_DIFAT = 109  # başlıktaki DIFAT girdisi sayısı
_SEKTORDE_FAT = SEKTOR // 4  # bir FAT sektöründeki girdi (128)
_SEKTORDE_DIFAT = _SEKTORDE_FAT - 1  # DIFAT sektöründe FAT yeri (127) + sonraki DIFAT sektörü
_YASAK_HARFLER = set("/\\:!")
_BOS_CLSID = b"\0" * 16


@dataclass
class _Girdi:
    ad: str
    tur: int
    clsid: bytes = _BOS_CLSID
    icerik: bytes = b""
    baslangic: int = ENDOFCHAIN
    boyut: int = 0
    sol: int = NOSTREAM
    sag: int = NOSTREAM
    cocuk: int = NOSTREAM
    renk: int = SIYAH
    derinlik: int = 0
    zincir: list[int] = field(default_factory=list)


def sektor_sayisi(uzunluk: int, sektor: int = SEKTOR) -> int:
    return -(-uzunluk // sektor)


def _doldur(veri: bytes, sektor: int = SEKTOR) -> bytes:
    return veri + b"\0" * (sektor_sayisi(len(veri), sektor) * sektor - len(veri))


def sira_anahtari(ad: str) -> tuple[int, tuple[int, ...]]:
    """CFB dizin sıralaması: önce ad uzunluğu, sonra büyük harfe çevrilmiş UTF-16 kod birimleri (tek harfe çevrilemeyen olduğu gibi)."""
    return len(ad), tuple(ord(c.upper()) if len(c.upper()) == 1 else ord(c) for c in ad)


def _dogrula(akislar: Sequence[tuple[str, bytes]], kok_clsid: bytes) -> None:
    if len(kok_clsid) != 16:
        raise ValueError("kök CLSID 16 bayt olmalı")
    gorulen: set[str] = set()
    for ad, icerik in akislar:
        if not ad or len(ad) > 31 or _YASAK_HARFLER & set(ad):
            raise ValueError(f"CFB akış adı 1–31 karakter olmalı, / \\ : ! içermemeli: {ad!r}")
        if not isinstance(icerik, (bytes, bytearray)):
            raise TypeError(f"akış içeriği bayt olmalı: {ad!r}")
        if ad.upper() in gorulen:
            raise ValueError(f"CFB akış adı tekrar ediyor (büyük-küçük harf ayrımı yok): {ad!r}")
        gorulen.add(ad.upper())


def _agac_kur(girdiler: list[_Girdi], lo: int, hi: int, derinlik: int) -> int:
    """girdiler[lo:hi] (CFB sırasında, dizin numarası = liste konumu) üzerinde dengeli ikili arama ağacı; kök numarasını döner."""
    if lo >= hi:
        return NOSTREAM
    orta = (lo + hi - 1) // 2  # sol-orta: 2 elemanda küçük ad kök, büyüğü sağ çocuk (Excel'in düzeni)
    g = girdiler[orta]
    g.derinlik = derinlik
    g.sol, g.sag = _agac_kur(girdiler, lo, orta, derinlik + 1), _agac_kur(girdiler, orta + 1, hi, derinlik + 1)
    return orta


def _girdi_baytlari(g: _Girdi) -> bytes:
    ad = g.ad.encode("utf-16-le") + b"\0\0"
    return (ad.ljust(64, b"\0") + struct.pack("<HBBIII", len(ad), g.tur, g.renk, g.sol, g.sag, g.cocuk) + g.clsid
            + struct.pack("<IQQIQ", 0, 0, 0, g.baslangic, g.boyut))


_BOS_GIRDI = b"\0" * 64 + struct.pack("<HBBIII", 0, 0, 0, NOSTREAM, NOSTREAM, NOSTREAM) + _BOS_CLSID + struct.pack("<IQQIQ", 0, 0, 0, 0, 0)


def _dizi(degerler: Sequence[int]) -> bytes:
    return struct.pack(f"<{len(degerler)}I", *degerler)


def cfb_yaz(akislar: Sequence[tuple[str, bytes]], kok_clsid: bytes = _BOS_CLSID) -> bytes:
    """Tek düzeyli CFB dosyası: kök (CLSID'si `kok_clsid`) + `akislar` (ad, içerik). Aynı girdi → aynı baytlar."""
    _dogrula(akislar, kok_clsid)
    kok = _Girdi("Root Entry", KOK, bytes(kok_clsid))
    girdiler = [kok] + [_Girdi(ad, AKIS, icerik=bytes(icerik)) for ad, icerik in sorted(akislar, key=lambda a: sira_anahtari(a[0]))]
    kok.cocuk = _agac_kur(girdiler, 1, len(girdiler), 0)
    en_derin = max((g.derinlik for g in girdiler[1:]), default=0)
    for g in girdiler[1:]:
        g.boyut, g.renk = len(g.icerik), KIRMIZI if en_derin and g.derinlik == en_derin else SIYAH

    # mini akış (4096'dan küçük akışlar, 64'lük sektörler) ve mini FAT
    mini_veri, mini_fat = bytearray(), []
    for g in girdiler[1:]:
        if 0 < g.boyut < MINI_KESME:
            g.baslangic = len(mini_fat)
            n = sektor_sayisi(g.boyut, MINI_SEKTOR)
            mini_fat += [*range(len(mini_fat) + 1, len(mini_fat) + n), ENDOFCHAIN]
            mini_veri += _doldur(g.icerik, MINI_SEKTOR)

    # normal sektörler: büyük akışlar · mini akış · mini FAT · dizin (FAT ve DIFAT en sona)
    bloklar: list[tuple[int, bytes]] = []  # (başlangıç sektörü, 512'nin katı veri)

    def ekle(veri: bytes) -> int:
        baslangic = sum(len(b) for _, b in bloklar) // SEKTOR
        bloklar.append((baslangic, _doldur(veri)))
        return baslangic

    for g in girdiler[1:]:
        if g.boyut >= MINI_KESME:
            g.baslangic = ekle(g.icerik)
    kok.boyut = len(mini_veri)
    kok.baslangic = ekle(bytes(mini_veri)) if mini_veri else ENDOFCHAIN
    mini_fat_sektoru = ekle(_dizi(mini_fat)) if mini_fat else ENDOFCHAIN
    mini_fat_sayisi = sektor_sayisi(4 * len(mini_fat)) if mini_fat else 0
    dizin = b"".join(_girdi_baytlari(g) for g in girdiler)
    dizin_sektoru = ekle(dizin + _BOS_GIRDI * ((sektor_sayisi(len(dizin)) * SEKTOR - len(dizin)) // len(_BOS_GIRDI)))
    veri_sektoru = sum(len(b) for _, b in bloklar) // SEKTOR

    # FAT ve DIFAT sektör sayısı: FAT kendini ve DIFAT'ı da kapsar → sabit noktaya kadar
    fat_sayisi = difat_sayisi = 0
    while True:
        yeni_fat = sektor_sayisi(veri_sektoru + fat_sayisi + difat_sayisi, _SEKTORDE_FAT)
        yeni_difat = 0 if yeni_fat <= BASLIKTA_DIFAT else sektor_sayisi(yeni_fat - BASLIKTA_DIFAT, _SEKTORDE_DIFAT)
        if (yeni_fat, yeni_difat) == (fat_sayisi, difat_sayisi):
            break
        fat_sayisi, difat_sayisi = yeni_fat, yeni_difat
    fat_sektorleri = list(range(veri_sektoru, veri_sektoru + fat_sayisi))
    difat_sektorleri = list(range(veri_sektoru + fat_sayisi, veri_sektoru + fat_sayisi + difat_sayisi))
    fat = [FREESECT] * (fat_sayisi * _SEKTORDE_FAT)
    for baslangic, veri in bloklar:
        n = len(veri) // SEKTOR
        fat[baslangic:baslangic + n] = [*range(baslangic + 1, baslangic + n), ENDOFCHAIN]
    for s in fat_sektorleri:
        fat[s] = FATSECT
    for s in difat_sektorleri:
        fat[s] = DIFSECT

    difat_baslik = fat_sektorleri[:BASLIKTA_DIFAT]
    difat_baslik += [FREESECT] * (BASLIKTA_DIFAT - len(difat_baslik))
    kalan = fat_sektorleri[BASLIKTA_DIFAT:]
    difat_veri = b""
    for i in range(difat_sayisi):
        parca = kalan[i * _SEKTORDE_DIFAT:(i + 1) * _SEKTORDE_DIFAT]
        parca += [FREESECT] * (_SEKTORDE_DIFAT - len(parca))
        difat_veri += _dizi([*parca, difat_sektorleri[i + 1] if i + 1 < difat_sayisi else ENDOFCHAIN])

    baslik = (IMZA + _BOS_CLSID + struct.pack("<HHHHH", 0x003E, 3, 0xFFFE, 9, 6) + b"\0" * 6
              + struct.pack("<IIIIIIIII", 0, fat_sayisi, dizin_sektoru, 0, MINI_KESME, mini_fat_sektoru, mini_fat_sayisi,
                            difat_sektorleri[0] if difat_sektorleri else ENDOFCHAIN, difat_sayisi)
              + _dizi(difat_baslik))
    assert len(baslik) == SEKTOR, len(baslik)
    return baslik + b"".join(veri for _, veri in bloklar) + _dizi(fat) + difat_veri
