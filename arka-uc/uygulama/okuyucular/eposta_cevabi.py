"""
Eksiz e-posta cevabının belgesi — bir cevap okuyucusunun (denizbank_cevap.py) karar vermesi için gereken her şeyi e-postadan tek bir
metin belgesinde toplar: gönderenin adresi, hesap listesinde bu göndericiyi yazan bankalar, konu, ekler (ad, görsel mi), atlanan ekler
ve gövdenin satırları. E-posta alma (eposta_alma.py) belgeyi yazar; bir okuyucu tanırsa belge güne bağlanır.

Neden ayrı belge (gövde tek başına yetmez): Denizbank'ın "Hareket bulunmamaktadır." cevabında gün çoğu zaman yalnız KONUDA yazar
("RE: 04062026 EKSTRE"); cevabın bankadan geldiği ve ekstre eki taşımadığı da gövdede değil, e-postanın başlığında ve eklerindedir.
Okuyucular yalnız belgeyi görür (saf, veritabanısız): gereken her şey belgede olmalı. E-postanın kendisi kanıt olarak durur
(dosya.ust_dosya_id); bu belge onun okunmuş özetidir — aynı e-posta aynı belgeyi verir (içerik özeti tekil, mükerrer belge olmaz).

Biçim: her satır sekmeyle ayrılmış, her alan tırnaklı (csv QUOTE_ALL), UTF-8. Tablo katmanı (tablo._csv_satirlari) sekmeyi ayraç seçer;
gövdedeki tırnak, noktalı virgül, virgül bozulmadan geri gelir (serbest metin csv'de satırları birleştirmez). İlk satır işaret ve
sürüm; işareti olmayan, bilinmeyen ya da eksik satırlı belge bu biçimde sayılmaz (belge_oku → None). Satırlar: gonderen ·
listedeki_banka (bankalar) · konu · ek (ad, gorsel | belge) · atlanan (sayı) · govde (gövdenin bir satırı; boşlar da — satır numarası
kaynak gösterimi içindir). Görsel ek = içeriği PNG, JPEG, GIF ya da WEBP imzalı (imzadaki logo); başka her ek "belge"dir.

Cevap ve alıntı (`bolumle`): gövdenin üst kısmı cevabın kendisidir; ilk alıntı başlığından ("From:", "Gönderen:", "-----Original
Message-----", "On … wrote:", "> " ile başlayan satır) sonrası alıntıdır ve her başlıkta yeni bölüm başlar (en yakın alıntı önce).
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass

from .eposta import Eposta

ISARET, SURUM = "PARITY_EPOSTA_CEVABI", "1"
_GORSEL_IMZALARI = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")
_ALINTI_BASI = re.compile(
    r"^(?:(?:from|gönderen|kimden|von)\s*:\s*\S|-{2,}\s*(?:original message|özgün ileti|orijinal ileti|orijinal mesaj|orjinal mesaj"
    r"|forwarded message|iletilen ileti)|on\s.+\swrote:$|.+\starihinde\s.+\s(?:şunu\s+)?yazdı:$)", re.IGNORECASE)
_ALINTI_ONEKI = re.compile(r"^(?:>\s*)+")
_TEK_ALANLAR = ("gonderen", "konu", "atlanan")


@dataclass(frozen=True)
class GovdeSatiri:
    no: int  # belgedeki satır (1'den): kaynak gösterimi
    metin: str


@dataclass(frozen=True)
class CevapBelgesi:
    gonderen: str  # adres
    listedeki_bankalar: tuple[str, ...]  # hesap listesinde bu göndericiyi posta_gondericisi olarak yazan bankalar ("KOD Ad")
    konu: str
    konu_satiri: int
    ekler: tuple[tuple[str, bool], ...]  # (ad, görsel mi)
    atlanan: int  # okunamadığı için atlanan ek (gömülü mesaj, OLE nesnesi)
    govde: tuple[GovdeSatiri, ...]

    def belge_eki_var(self) -> bool:
        """Ekstre olabilecek ek var mı: görsel olmayan her ek ve atlanan her ek (içinde ne olduğu bilinmez)."""
        return self.atlanan > 0 or any(not gorsel for _, gorsel in self.ekler)


def gorsel_mi(icerik: bytes) -> bool:
    """İçerik PNG, JPEG, GIF ya da WEBP imzalı mı? Ada ve MIME türüne bakılmaz: biçim içerikten."""
    return icerik.startswith(_GORSEL_IMZALARI) or (icerik[:4] == b"RIFF" and icerik[8:12] == b"WEBP")


def _tek_satir(yazi: str) -> str:
    return " ".join(yazi.replace("\x00", "").split())


def belge_yaz(posta: Eposta, listedeki_bankalar: Iterable[str] = ()) -> bytes:
    """E-postanın cevap belgesi (UTF-8). `listedeki_bankalar`: hesap listesinde göndericiyi yazan bankalar (e-posta alma bulur)."""
    satirlar = [[ISARET, SURUM], ["gonderen", _tek_satir(posta.gonderen_adres)],
                ["listedeki_banka", *sorted({_tek_satir(b) for b in listedeki_bankalar})], ["konu", _tek_satir(posta.konu)],
                *(["ek", _tek_satir(ek.ad), "gorsel" if gorsel_mi(ek.icerik) else "belge"] for ek in posta.ekler),
                ["atlanan", str(len(posta.atlananlar))],
                *(["govde", satir.replace("\x00", "")] for satir in posta.govde.splitlines())]
    cikti = io.StringIO()
    csv.writer(cikti, delimiter="\t", quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(satirlar)
    return cikti.getvalue().encode("utf-8")


def belge_oku(satirlar: list[list[object]]) -> CevapBelgesi | None:
    """Tablo katmanının satırlarından belge; bu biçimde değilse None (işaret yok, bilinmeyen ya da bozuk satır, eksik alan)."""
    if not satirlar or ["" if h is None else str(h) for h in satirlar[0]] != [ISARET, SURUM]:
        return None
    tekler: dict[str, tuple[int, str]] = {}
    bankalar: tuple[str, ...] = ()
    ekler: list[tuple[str, bool]] = []
    govde: list[GovdeSatiri] = []
    for no, satir in enumerate(satirlar[1:], start=2):
        hucreler = ["" if h is None else str(h) for h in satir]
        anahtar, degerler = (hucreler[0], hucreler[1:]) if hucreler else ("", [])
        if anahtar == "govde" and len(degerler) == 1:
            govde.append(GovdeSatiri(no, degerler[0]))
        elif anahtar == "ek" and len(degerler) == 2 and degerler[1] in ("gorsel", "belge"):
            ekler.append((degerler[0], degerler[1] == "gorsel"))
        elif anahtar == "listedeki_banka":
            bankalar = tuple(degerler)
        elif anahtar in _TEK_ALANLAR and len(degerler) == 1 and anahtar not in tekler:
            tekler[anahtar] = (no, degerler[0])
        else:
            return None
    if set(tekler) != set(_TEK_ALANLAR) or not tekler["atlanan"][1].isdigit():
        return None
    return CevapBelgesi(tekler["gonderen"][1], bankalar, tekler["konu"][1], tekler["konu"][0], tuple(ekler), int(tekler["atlanan"][1]),
                        tuple(govde))


def bolumle(govde: Iterable[GovdeSatiri]) -> list[list[GovdeSatiri]]:
    """[cevabın kendisi, en yakın alıntı, bir önceki alıntı, …]; alıntı satırlarının "> " önekleri atılır, metinler kırpılır."""
    bolumler: list[list[GovdeSatiri]] = [[]]
    for s in govde:
        yazi = s.metin.strip()
        alintili = yazi.startswith(">")
        icerik = _ALINTI_ONEKI.sub("", yazi).strip() if alintili else yazi
        if _ALINTI_BASI.match(icerik) or (alintili and len(bolumler) == 1):
            bolumler.append([])
        bolumler[-1].append(GovdeSatiri(s.no, icerik))
    return bolumler
