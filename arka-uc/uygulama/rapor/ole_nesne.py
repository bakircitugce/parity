"""
Excel'e gömülen iki OLE nesnesi (T-116): Acrobat Document (PDF) ve Packager Shell Object (her tür dosya) — Excel'in "Nesne ekle →
simge olarak göster"inin yazdığının birebir aynısı (kalıp Tuğçe'nin gerçek dosyasından; sabit akışlar bayt bayt oradan).

Kap cfb.py (tek düzey CFB). Her nesne birkaç akıştan oluşur:

Acrobat Document — kök CLSID B801CA65-A1FC-11D0-85AD-444553540000 (Acrobat.Document.DC):
- '\\x01Ole' (20 bayt, sabit): sürüm 0x02000001 · bayraklar 0 · bağ güncelleme 0 · ayrılmış 0 · bağ adı (moniker) akışı boyu 0.
- '\\x01CompObj' (93 bayt, sabit): başlık 0001 FFFE 00000A03 · CLSID · ANSI kullanıcı türü "Acrobat Document" · pano biçimi 0 ·
  ANSI progId "Acrobat.Document.DC" · Unicode işareti 71B239F4 · boş Unicode kullanıcı türü, pano biçimi ve ayrılmış alan.
- 'CONTENTS': PDF baytları olduğu gibi.

Packager Shell Object — kök CLSID 0003000C-0000-0000-C000-000000000046:
- '\\x01CompObj' (76 bayt, sabit): aynı yapı; kullanıcı türü "OLE Package", progId "Package".
- '\\x01Ole10Native' (gözlenen düzen): u32 toplam (akışın kalan uzunluğu = len − 4) · u16 0x0002 (gömülü) · etiket (ANSI, NUL
  sonlu; dosya adı) · özgün dosya yolu (ANSI, NUL sonlu; bizde dosya adı) · u32 0x00030000 · u32 geçici yol uzunluğu (NUL dahil) ·
  geçici yol (ANSI, NUL sonlu; bizde dosya adı) · u32 veri uzunluğu · veri · Unicode kuyruğu: u32 karakter sayısı + UTF-16LE
  geçici yol · u32 + UTF-16LE etiket · u32 + UTF-16LE özgün yol (NUL'suz). ANSI alanlar Windows-1254 (Türkçe); kod sayfasında
  olmayan harf '?' olur, Unicode alanlar tamdır. Excel simgenin altına kendi yazısını değil bizim PNG'mizi koyar (simge.py);
  çift tıklayınca Packager geçici yoldaki adla dosyayı açar.
"""

from __future__ import annotations

import struct
import uuid

from .cfb import cfb_yaz

ACROBAT_CLSID = "B801CA65-A1FC-11D0-85AD-444553540000"
PAKET_CLSID = "0003000C-0000-0000-C000-000000000046"
ACROBAT_PROGID, PAKET_PROGID = "Acrobat Document", "Packager Shell Object"  # sayfa XML'indeki progId (gomme.py)
OLE_AKISI = bytes.fromhex("0100000200000000000000000000000000000000")
ACROBAT_COMPOBJ = bytes.fromhex(
    "0100feff030a0000ffffffff65ca01b8fca1d01185ad444553540000110000004163726f62617420446f63756d656e740000000000140000004163726f6261"
    "742e446f63756d656e742e444300f439b271000000000000000000000000")
PAKET_COMPOBJ = bytes.fromhex(
    "0100feff030a0000ffffffff0c00030000000000c0000000000000460c0000004f4c45205061636b6167650000000000080000005061636b61676500f439b2"
    "71000000000000000000000000")
ANSI_KOD_SAYFASI = "cp1254"
_GOMULU = 0x0002
_BAYRAK = 0x00030000


def clsid_baytlari(clsid: str) -> bytes:
    """CLSID metni → CFB'nin sakladığı 16 bayt (ilk üç alan küçük uçlu — Windows GUID düzeni)."""
    return uuid.UUID(clsid).bytes_le


def _ansi(metin: str) -> bytes:
    return metin.encode(ANSI_KOD_SAYFASI, errors="replace") + b"\0"


def _unicode(metin: str) -> bytes:
    return struct.pack("<I", len(metin.encode("utf-16-le")) // 2) + metin.encode("utf-16-le")


def ole10native_yaz(dosya_adi: str, icerik: bytes) -> bytes:
    """Packager'ın '\\x01Ole10Native' akışı: etiket, özgün yol ve geçici yol üçü de dosya adı; veri olduğu gibi."""
    govde = (struct.pack("<H", _GOMULU) + _ansi(dosya_adi) + _ansi(dosya_adi) + struct.pack("<II", _BAYRAK, len(_ansi(dosya_adi)))
             + _ansi(dosya_adi) + struct.pack("<I", len(icerik)) + bytes(icerik)
             + _unicode(dosya_adi) + _unicode(dosya_adi) + _unicode(dosya_adi))
    return struct.pack("<I", len(govde)) + govde


def acrobat_nesnesi(pdf: bytes) -> bytes:
    """PDF'i Acrobat Document nesnesi olarak saran CFB dosyası (xl/embeddings/oleObjectN.bin)."""
    return cfb_yaz([("\x01Ole", OLE_AKISI), ("\x01CompObj", ACROBAT_COMPOBJ), ("CONTENTS", bytes(pdf))], clsid_baytlari(ACROBAT_CLSID))


def paket_nesnesi(dosya_adi: str, icerik: bytes) -> bytes:
    """Her tür dosyayı Packager Shell Object olarak saran CFB dosyası."""
    return cfb_yaz([("\x01CompObj", PAKET_COMPOBJ), ("\x01Ole10Native", ole10native_yaz(dosya_adi, icerik))], clsid_baytlari(PAKET_CLSID))
