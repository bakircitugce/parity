"""
İmza zarfı (CMS / PKCS#7 SignedData) — Tuğçe'nin hazine talimatları e-imzalı gelir: "AKBANK_IN_20261001_31583.pdf.cms" ve çoğu kez
adı ".pdf" olsa da içeriği zarf olan dosyalar (12.10 incelemesi: zarf ~1,5 MB, içindeki PDF ~45 KB; kalanı imza ve sertifika verisi).

Yalnız İÇERİK çıkarılır; imza DOĞRULANMAZ (sertifika zinciri ve iptal listesi ayrı ve büyük iş; Tuğçe'nin isteği içeriğin T-Base ile
kontrolü). Yapı: ContentInfo { signedData OID 1.2.840.113549.1.7.2, [0] SignedData { … encapContentInfo { data OID 1.2.840.113549.1.7.1,
[0] eContent OCTET STRING } … } }. DER TLV okunur: eContent kesin uzunluklu tek OCTET STRING (gerçek örnek) ya da yapılandırılmış /
belirsiz uzunluklu parçalar (birleştirilir). Tanınmayan yapıda None: çağıran "okunamadı" der, tahmin etmez. Saf modül: dış bağımlılık yok
(kurulu cryptography bu zarfı açamıyor — 12.10 denemesi).
"""

from __future__ import annotations

SIGNED_DATA_OID = bytes.fromhex("06092a864886f70d010702")
DATA_OID = bytes.fromhex("06092a864886f70d010701")
_OCTET, _OCTET_YAPILI, _BAGLAM_0 = 0x04, 0x24, 0xA0


def zarf_mi(icerik: bytes) -> bool:
    """DER SEQUENCE ile başlıyor ve ilk 64 baytta signedData OID'i var mı?"""
    return icerik[:1] == b"\x30" and SIGNED_DATA_OID in icerik[:64]


def _tlv(b: bytes, i: int) -> tuple[int, int | None, int]:
    """(etiket, uzunluk — belirsizse None, içeriğin başladığı konum)"""
    etiket, uzunluk, j = b[i], b[i + 1], i + 2
    if uzunluk == 0x80:
        return etiket, None, j
    if uzunluk & 0x80:
        n = uzunluk & 0x7F
        uzunluk, j = int.from_bytes(b[j:j + n], "big"), j + n
    return etiket, uzunluk, j


def _parcalar(b: bytes, i: int, son: int | None) -> bytes | None:
    """Yapılandırılmış OCTET STRING'in parçaları (kesin uzunlukta `son`a, belirsizde 00 00'a kadar)."""
    cikti = bytearray()
    while (i < son) if son is not None else (b[i:i + 2] != b"\x00\x00"):
        etiket, uzunluk, j = _tlv(b, i)
        if etiket != _OCTET or uzunluk is None:
            return None
        cikti += b[j:j + uzunluk]
        i = j + uzunluk
    return bytes(cikti)


def icerik(zarf: bytes) -> bytes | None:
    """Zarfın içindeki belge (eContent); zarf değilse ya da yapı tanınmazsa None."""
    if not zarf_mi(zarf):
        return None
    try:
        konum = zarf.find(DATA_OID)
        if konum < 0:
            return None
        etiket, _, i = _tlv(zarf, konum + len(DATA_OID))
        if etiket != _BAGLAM_0:
            return None
        etiket, uzunluk, j = _tlv(zarf, i)
        if etiket == _OCTET and uzunluk is not None:
            return zarf[j:j + uzunluk] if j + uzunluk <= len(zarf) else None
        if etiket in (_OCTET, _OCTET_YAPILI):
            return _parcalar(zarf, j, None if uzunluk is None else j + uzunluk)
        return None
    except (IndexError, ValueError):
        return None


def belge(icerik_: bytes) -> bytes | None:
    """Dosya zarfsa içindeki belge, PDF ise kendisi; başka bir şeyse None."""
    if icerik_.startswith(b"%PDF-"):
        return icerik_
    return icerik(icerik_)
