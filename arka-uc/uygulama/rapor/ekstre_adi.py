"""
Ekstrenin görünen adı (T-188, Tuğçe 10.10 Word 1 madde 1): "GGAAYYYY BANKA SON4 PB" — ör. "07102026 ZIRAAT 6001 TRY.pdf".
Standart Excel'deki simgenin etiketi (standart.py → simge_dizilisi / gomme), kanıt paketinin kaynak/ dosya adı (paket.py) ve geniş
raporun Dosyalar sayfasındaki "Görünen ad" sütunu (excel.py) hep buradan; dosya veritabanında yüklendiği adıyla durur (orijinal ad
icindekiler.json'da ve Dosyalar sayfasında ayrıca yazılır).

- GGAAYYYY: ekstrenin kendi tarihi (ekstre.tarih; dosya adındaki ya da yükleme günü değil). Belgede birden çok ekstre farklı günlerdeyse
  en eski gün (belirsizlik yok, deterministik).
- BANKA: hesap listesindeki bankanın kodu (banka tablosu; kod zaten büyük harf ve ASCII), '_' ve '-' atılır; kod boş kalırsa adın ilk
  kelimesi — büyük harf, Türkçe harfsiz (İ→I, Ş→S …), boşluksuz. Bankası bilinmeyen belge (listede olmayan hesap) yeni ad ALMAZ:
  yüklendiği adıyla kalır — uydurma bir ad yazmaktansa gerçek ad (kural 9: sessiz uydurma yok).
- SON4: IBAN'ın son 4 hanesi. PB: ekstrenin para birimi (TRY/USD/EUR/CHF/GBP; T-Base "TL" yazsa da burada TRY — para_birimi alanı ISO).
- Aynı dosyada birden çok hesap (Akbank'ın çok hesaplı PDF'i): "07102026 AKBANK 6 HESAP TRY"; para birimleri farklıysa PB yazılmaz.
  Banka ilk (en küçük) IBAN'ın bankası — belge_sirasi.py de aynı IBAN'a göre sıralar.
- E-posta olarak gömülen belgede ad e-postanın içindeki KULLANILAN ekstre(ler)den kurulur (veri.gomulecek_dosyalar verir); uzantı
  e-postanın (.msg / .eml).
- Uzantı korunur (.msg / .pdf / .xls …): adın sonundaki harfle başlayan 1–6 karakterlik uzantı; "EKSTRE 07.10.2026" gibi adda ".2026"
  uzantı sayılmaz. Ad Windows'un yasakladığı karakter içermez (yalnız rakam, büyük harf, boşluk ve uzantı).
Saf modüldür: veritabanına dokunmaz; aynı girdi → aynı ad.
"""

from __future__ import annotations

import re
from typing import Sequence

from .belge_sirasi import EkstreBilgisi, ilk_ekstre, turkce_harfsiz

_UZANTI = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,5}$")
_ASCII_DISI = re.compile(r"[^A-Z0-9]+")
COK_HESAP = "HESAP"  # Tuğçe'nin yazımı: "07102026 AKBANK 6 HESAP TRY"


def banka_kisaltmasi(kod: str, ad: str) -> str:
    """Addaki BANKA parçası: kodun büyük harf + rakamları ("IS-BANKASI" → "ISBANKASI"); kod boş kalırsa adın ilk kelimesi aynı
    biçimde ("Örnek Bank A.Ş." → "ORNEK"); ikisi de boşsa ""."""
    kisa = _ASCII_DISI.sub("", turkce_harfsiz(kod).upper())
    if kisa:
        return kisa
    for kelime in turkce_harfsiz(ad).upper().split():
        kisa = _ASCII_DISI.sub("", kelime)
        if kisa:
            return kisa
    return ""


def uzanti(ad: str) -> str:
    """Dosya adının korunacak uzantısı (".pdf", ".msg"; yoksa ""): harfle başlayan 1–6 karakter — ".2026" uzantı değildir."""
    eslesme = _UZANTI.search(ad or "")
    return eslesme.group(0) if eslesme else ""


def gorunen_ad(ozgun_ad: str, ekstreler: Sequence[EkstreBilgisi]) -> str:
    """Belgenin görünen adı. Ekstresi yoksa ya da bankası bilinmiyorsa yüklendiği ad (uydurma ad yazılmaz)."""
    ilk = ilk_ekstre(ekstreler)
    if ilk is None:
        return ozgun_ad
    banka = banka_kisaltmasi(ilk.banka_kodu, ilk.banka_adi)
    if not banka:
        return ozgun_ad
    tarih = min(e.tarih for e in ekstreler).strftime("%d%m%Y")
    ibanlar = sorted({e.iban for e in ekstreler})
    para_birimleri = {e.para_birimi for e in ekstreler}
    if len(ibanlar) == 1:
        govde = f"{tarih} {banka} {ibanlar[0][-4:]} {ilk.para_birimi}"
    else:
        govde = f"{tarih} {banka} {len(ibanlar)} {COK_HESAP}" + (f" {para_birimleri.pop()}" if len(para_birimleri) == 1 else "")
    return govde + uzanti(ozgun_ad)
