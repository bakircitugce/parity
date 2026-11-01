"""
Gönderilmemiş e-posta taslağı (.eml) yazıcısı (T-134) — Outlook'un "taslak" diye açtığı dosya: başlıkta X-Unsent: 1.

- Parity e-posta GÖNDERMEZ (posta sunucusu yok): kişi dosyayı indirir, Outlook'ta açar, kontrol eder, alıcıyı seçer ve kendisi gönderir.
- Gönderen (From), tarih ve ileti kimliği yazılmaz: Outlook kişinin kendi hesabını koyar. Alıcı (To) verilmezse başlık hiç yazılmaz,
  taslak alıcısız açılır — adres uydurulmaz.
- Gövde iki biçimde (multipart/alternative): düz metin ve HTML (paragraflar + kenarlıklı tablo, Tuğçe'nin e-postalarındaki gibi).
  Bütün değerler HTML'de kaçışlıdır: banka ya da şube adındaki "<", "&" yazı olarak kalır, etiket olamaz.
- Kodlama: UTF-8, quoted-printable; konu RFC 2047 ile. Dosyanın baytları yalnız ASCII'dir — Türkçe harfler hiçbir aktarımda
  bozulmaz (Outlook'un kendi e-postaları da quoted-printable).
- Satır sonu CRLF. Parça sınırı içerikten türetilir: aynı taslak → aynı baytlar (denetim kaydındaki özet anlamlı kalır). Sınır "=_"
  ile başlar; quoted-printable gövdede "=" hep "=3D" yazıldığı için sınır gövdede geçemez.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from email import policy
from email.message import EmailMessage
from html import escape

_YAZI = "font-family:Calibri,Arial,sans-serif;font-size:11pt"
_HUCRE = "border:1px solid #9ca3af;padding:4px 8px;text-align:left"


def _duz_metin(paragraflar: Sequence[str], basliklar: Sequence[str], satirlar: Sequence[Sequence[str]], kapanis: Sequence[str]) -> str:
    tablo = "\n".join("\t".join(s) for s in [basliklar, *satirlar])
    return "\n\n".join([*paragraflar, tablo, "\n".join(kapanis)]) + "\n"


def _html(paragraflar: Sequence[str], basliklar: Sequence[str], satirlar: Sequence[Sequence[str]], kapanis: Sequence[str]) -> str:
    bas = "".join(f'<th style="{_HUCRE};background:#f3f4f6">{escape(b)}</th>' for b in basliklar)
    govde = "".join("<tr>" + "".join(f'<td style="{_HUCRE}">{escape(h)}</td>' for h in s) + "</tr>\n" for s in satirlar)
    return (f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"></head>\n<body style="{_YAZI}">\n'
            + "".join(f"<p>{escape(p)}</p>\n" for p in paragraflar)
            + f'<table style="border-collapse:collapse;{_YAZI}">\n<tr>{bas}</tr>\n{govde}</table>\n'
            + f"<p>{'<br>'.join(escape(k) for k in kapanis)}</p>\n</body></html>\n")


def taslak_yaz(konu: str, paragraflar: Sequence[str], basliklar: Sequence[str], satirlar: Sequence[Sequence[str]],
               kapanis: Sequence[str], alicilar: Sequence[str] = (), ekler: Sequence[tuple[str, bytes, str]] = ()) -> bytes:
    """Taslağın .eml baytları: konu, tablodan önceki paragraflar, tablo (başlık + satırlar), tablodan sonraki satırlar (kapanış, imza).
    `ekler`: (dosya adı, içerik, MIME türü) — varsa ileti multipart/mixed olur (T-194: günün standart Excel'i); sınırlar yine içerikten."""
    duz = _duz_metin(paragraflar, basliklar, satirlar, kapanis)
    html = _html(paragraflar, basliklar, satirlar, kapanis)
    ileti = EmailMessage(policy=policy.SMTP)
    ileti["X-Unsent"] = "1"  # Outlook dosyayı gönderilmemiş taslak olarak (Gönder düğmesiyle) açar
    if alicilar:
        ileti["To"] = ", ".join(alicilar)
    ileti["Subject"] = " ".join(konu.split())  # başlıkta satır sonu olamaz (Excel'den gelen banka adında Alt+Enter olabilir)
    ileti.set_content(duz, subtype="plain", charset="utf-8", cte="quoted-printable")
    ileti.add_alternative(html, subtype="html", charset="utf-8", cte="quoted-printable")
    ileti.set_boundary("=_parity_" + hashlib.sha256((duz + html).encode("utf-8")).hexdigest()[:32])
    for ad, icerik, tur in ekler:
        ana, _, alt = tur.partition("/")
        ileti.add_attachment(icerik, maintype=ana, subtype=alt or "octet-stream", filename=ad)
    if ekler:  # dış sınır (mixed) da içerikten: aynı taslak → aynı baytlar
        ileti.set_boundary("=_parity_ek_" + hashlib.sha256(b"".join(icerik for _, icerik, _ in ekler) + duz.encode("utf-8")).hexdigest()[:32])
    return ileti.as_bytes(policy=policy.SMTP)
