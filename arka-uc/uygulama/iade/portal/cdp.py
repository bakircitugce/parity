"""
Tarayıcıyla konuşma katmanı (T-220) — tarayıcının kendi hata ayıklama kapısına (Chrome DevTools Protocol) giden küçük istemci.

Neden burada, neden elle: Parity'nin paketine yeni kütüphane girmesin diye (kurum bilgisayarında kurulum yapılamıyor; paket olduğu
gibi çalışmalı). Gereken iki şey Python'un kendi kütüphanesiyle yazılır: WebSocket (RFC 6455) ve onun üstünde "komut gönder, cevabını
bekle" düzeni.

- Yalnız YEREL adrese (ws://127.0.0.1:…) bağlanır: tarayıcının kapısı bu bilgisayarın içindedir, ağa açılmaz. Başka adres reddedilir.
- İstemci çerçeveleri maskeli gönderir (kural böyle); sunucunun parçalı ve büyük çerçevelerini birleştirir; ping'e pong döner.
- Süre aşımında yarım okunan çerçeve KAYBOLMAZ: baytlar tamponda bekler, sonraki okuma kaldığı yerden sürer (eşleme bozulmaz).
- `Cdp.komut` cevabı beklerken gelen olayları dinleyicilere verir; `kesinti` verilmişse her olaydan sonra sorar (sayfa bir uyarı
  penceresi açtıysa komut sonsuza dek beklemesin — çağıran açık hatayla keser).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"  # RFC 6455: el sıkışma özeti bu sabitle hesaplanır
_YEREL = ("127.0.0.1", "localhost", "::1")
EN_BUYUK_MESAJ = 64 * 1024 * 1024  # bir mesaj bundan büyükse bağlantı bozuk sayılır (bellek koruması)


class CdpHatasi(Exception):
    """Tarayıcıyla konuşurken oluşan hata: kod (baglanti · el_sikisma · zaman_asimi · komut_hatasi · kesildi) ve kısa neden."""

    def __init__(self, kod: str, mesaj: str) -> None:
        super().__init__(mesaj)
        self.kod = kod
        self.mesaj = mesaj


class WebSoket:
    """Yerel bir WebSocket sunucusuna bağlı istemci; yalnız metin mesajı gönderir ve alır."""

    def __init__(self, adres: str, sure: float = 10.0) -> None:
        parca = urlsplit(adres)
        if parca.scheme != "ws" or parca.hostname not in _YEREL or not parca.port:
            raise CdpHatasi("baglanti", "Yalnız bu bilgisayardaki tarayıcı kapısına bağlanılır")
        self._tampon = bytearray()
        self._parcalar: list[bytes] = []
        try:
            self._soket = socket.create_connection((parca.hostname, parca.port), timeout=sure)
        except OSError as hata:
            raise CdpHatasi("baglanti", f"Tarayıcının kapısına bağlanılamadı: {hata}") from None
        try:
            self._el_sikis(parca.hostname, parca.port, (parca.path or "/") + (f"?{parca.query}" if parca.query else ""), sure)
        except BaseException:
            self._soket.close()
            raise

    def _el_sikis(self, sunucu: str, kapi: int, yol: str, sure: float) -> None:
        anahtar = base64.b64encode(os.urandom(16)).decode("ascii")
        istek = (f"GET {yol} HTTP/1.1\r\nHost: {sunucu}:{kapi}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                 f"Sec-WebSocket-Key: {anahtar}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self._soket.sendall(istek.encode("ascii"))
        bitis = time.monotonic() + sure
        while b"\r\n\r\n" not in self._tampon:
            if len(self._tampon) > 65536 or not self._doldur(bitis):
                raise CdpHatasi("el_sikisma", "Tarayıcının kapısı beklenen cevabı vermedi")
        bas, _, kalan = bytes(self._tampon).partition(b"\r\n\r\n")
        self._tampon = bytearray(kalan)
        satirlar = bas.decode("latin-1").split("\r\n")
        basliklar = {ad.strip().lower(): deger.strip() for ad, _, deger in (s.partition(":") for s in satirlar[1:])}
        beklenen = base64.b64encode(hashlib.sha1((anahtar + _GUID).encode("ascii")).digest()).decode("ascii")
        if not satirlar[0].startswith("HTTP/1.1 101") or basliklar.get("sec-websocket-accept") != beklenen:
            raise CdpHatasi("el_sikisma", f"Tarayıcının kapısı bağlantıyı kabul etmedi ({satirlar[0][:60]})")

    def _doldur(self, bitis: float) -> bool:
        """Soketten bir parça daha okur; süre dolduysa False (tampon olduğu gibi kalır), bağlantı kapandıysa hata."""
        kalan = bitis - time.monotonic()
        if kalan <= 0:
            return False
        self._soket.settimeout(kalan)
        try:
            parca = self._soket.recv(65536)
        except TimeoutError:
            return False
        except OSError as hata:
            raise CdpHatasi("baglanti", f"Tarayıcıyla bağlantı koptu: {hata}") from None
        if not parca:
            raise CdpHatasi("baglanti", "Tarayıcı bağlantıyı kapattı")
        self._tampon += parca
        return True

    def _cerceve(self) -> tuple[bool, int, bytes] | None:
        """Tamponun başında TAM bir çerçeve varsa çözer ve tampondan düşer; eksikse None (hiçbir bayt tüketilmez)."""
        t = self._tampon
        if len(t) < 2:
            return None
        uzunluk, konum = t[1] & 0x7F, 2
        if uzunluk == 126:
            if len(t) < 4:
                return None
            uzunluk, konum = struct.unpack(">H", t[2:4])[0], 4
        elif uzunluk == 127:
            if len(t) < 10:
                return None
            uzunluk, konum = struct.unpack(">Q", t[2:10])[0], 10
        if uzunluk > EN_BUYUK_MESAJ:
            raise CdpHatasi("baglanti", "Tarayıcıdan beklenmedik büyüklükte veri geldi")
        maske = b""
        if t[1] & 0x80:  # sunucu maskelemez; maskelediyse de çözülür
            if len(t) < konum + 4:
                return None
            maske, konum = bytes(t[konum:konum + 4]), konum + 4
        if len(t) < konum + uzunluk:
            return None
        veri = bytes(t[konum:konum + uzunluk])
        if maske:
            veri = bytes(b ^ maske[i % 4] for i, b in enumerate(veri))
        son, islem = bool(t[0] & 0x80), t[0] & 0x0F
        del t[:konum + uzunluk]
        return son, islem, veri

    def _yaz(self, islem: int, veri: bytes) -> None:
        maske = os.urandom(4)
        bas = bytearray([0x80 | islem])
        if len(veri) < 126:
            bas.append(0x80 | len(veri))
        elif len(veri) < 65536:
            bas += bytes([0x80 | 126]) + struct.pack(">H", len(veri))
        else:
            bas += bytes([0x80 | 127]) + struct.pack(">Q", len(veri))
        govde = bytes(b ^ maske[i % 4] for i, b in enumerate(veri)) if len(veri) < 4096 else _maskele(veri, maske)
        try:
            self._soket.settimeout(30.0)
            self._soket.sendall(bytes(bas) + maske + govde)
        except OSError as hata:
            raise CdpHatasi("baglanti", f"Tarayıcıya gönderilemedi: {hata}") from None

    def gonder(self, metin: str) -> None:
        self._yaz(0x1, metin.encode("utf-8"))

    def al(self, sure: float) -> str | None:
        """Sıradaki tam mesaj; `sure` içinde gelmezse None (yarım veri tamponda kalır)."""
        bitis = time.monotonic() + sure
        while True:
            cerceve = self._cerceve()
            if cerceve is None:
                if not self._doldur(bitis):
                    return None
                continue
            son, islem, veri = cerceve
            if islem == 0x9:  # ping → pong
                self._yaz(0xA, veri)
                continue
            if islem == 0xA:
                continue
            if islem == 0x8:
                raise CdpHatasi("baglanti", "Tarayıcı bağlantıyı kapattı")
            if islem in (0x1, 0x2):
                self._parcalar = [veri]
            else:
                self._parcalar.append(veri)
            if sum(len(p) for p in self._parcalar) > EN_BUYUK_MESAJ:
                raise CdpHatasi("baglanti", "Tarayıcıdan beklenmedik büyüklükte veri geldi")
            if son:
                mesaj, self._parcalar = b"".join(self._parcalar), []
                return mesaj.decode("utf-8", errors="replace")

    def kapat(self) -> None:
        try:
            self._yaz(0x8, b"")
        except CdpHatasi:
            pass
        try:
            self._soket.close()
        except OSError:
            pass


def _maskele(veri: bytes, maske: bytes) -> bytes:
    """Büyük gövdeyi tek adımda maskeler (bayt bayt döngü yerine tamsayı işlemi)."""
    uzun = (maske * (len(veri) // 4 + 1))[:len(veri)]
    return (int.from_bytes(veri, "big") ^ int.from_bytes(uzun, "big")).to_bytes(len(veri), "big")


Dinleyici = Callable[[str, dict[str, Any]], None]


class Cdp:
    """Bir hedefe (sayfa) bağlı oturum: `komut` gönderir, cevabını bekler; arada gelen olayları dinleyicilere verir."""

    def __init__(self, soket: WebSoket) -> None:
        self._soket = soket
        self._sira = 0
        self._dinleyiciler: list[Dinleyici] = []

    def dinle(self, dinleyici: Dinleyici) -> None:
        self._dinleyiciler.append(dinleyici)

    def komut(self, yontem: str, parametreler: dict[str, Any] | None = None, sure: float = 10.0,
              kesinti: Callable[[], CdpHatasi | None] | None = None) -> dict[str, Any]:
        self._sira += 1
        sira = self._sira
        self._soket.gonder(json.dumps({"id": sira, "method": yontem, "params": parametreler or {}}, ensure_ascii=False))
        bitis = time.monotonic() + sure
        while True:
            kalan = bitis - time.monotonic()
            ham = self._soket.al(kalan) if kalan > 0 else None
            if ham is None:
                raise CdpHatasi("zaman_asimi", f"Tarayıcı {sure:.0f} saniyede cevap vermedi ({yontem})")
            try:
                mesaj = json.loads(ham)
            except ValueError:
                raise CdpHatasi("baglanti", "Tarayıcıdan anlaşılmayan cevap geldi") from None
            if mesaj.get("id") == sira:
                if "error" in mesaj:
                    raise CdpHatasi("komut_hatasi", f"{yontem}: {str(mesaj['error'].get('message', ''))[:200]}")
                return mesaj.get("result") or {}
            if "method" in mesaj:
                for dinleyici in self._dinleyiciler:
                    dinleyici(mesaj["method"], mesaj.get("params") or {})
                kesme = kesinti() if kesinti else None
                if kesme is not None:
                    raise kesme

    def kapat(self) -> None:
        self._soket.kapat()
