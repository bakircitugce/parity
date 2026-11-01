"""
Saf okumanın (saf.SafOkuma) kayıt biçimi (T-58) — JSON metin; çözülünce BİREBİR aynı nesne döner.

- Tutar `Decimal` metin olarak ("1234.50": yazımı, ondalık sayısı aynen), float hiç yoktur; tarih ISO metni ($T), saatli tarih ISO metni
  ($Z; Ekstre.bakiye_ani_zamani, P1 01.11.2026 — saat dilimsiz). Demet (tuple) JSON dizisi,
  liste ayrı işaretle, sözlük sıralı çiftlerle (ekstrenin `kaynaklar` sırası korunur). Sınıflar adla ve alan alan (dataclasses.fields):
  sınıfa yeni bir alan eklenirse kodlama kendiliğinden taşır; kayıttaki alanlar sınıfın bugünkü alanlarıyla aynı değilse kayıt bozuktur.
- Tanınmayan bir değer türü (float, küme, bilinmeyen sınıf) açık hatadır (DesteklenmeyenDeger): sonuç saklanmaz, sessizce eksik
  yazılmaz. Kayıt çözülemezse (JSON değil, işaret bilinmiyor, alan eksik/fazla, tutar ya da tarih bozuk, teknik hatanın kalıbı bugün
  cümle kurmuyor) BozukKayit: kayıt kullanılmaz.
- JSON ASCII yazılır (\\u kaçışlı): veritabanı metninde NUL ya da tek başına vekil karakter sorun çıkarmaz.
"""

from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from ..okuyucular.ekstre import Ekstre, Hareket, Kaynak, KismiHata, OkumaSonucu
from .saf import OkuyucuHatasi, SafOkuma

_SINIFLAR: dict[str, type] = {s.__name__: s for s in (SafOkuma, OkumaSonucu, OkuyucuHatasi, Ekstre, Hareket, Kaynak, KismiHata)}


class DesteklenmeyenDeger(TypeError):
    """Kayıt biçiminin bilmediği bir değer türü: sonuç önbelleğe yazılmaz."""


class BozukKayit(ValueError):
    """Kayıt çözülemedi ya da beklenen biçimde değil: kullanılmaz, belge yeniden okunur."""


def _kodla(deger: object) -> object:
    tur = type(deger)
    if deger is None or tur in (str, int, bool):
        return deger
    if tur is Decimal:
        return {"$D": str(deger)}
    if tur is date:
        return {"$T": deger.isoformat()}  # type: ignore[attr-defined]
    if tur is datetime:
        if deger.tzinfo is not None:  # type: ignore[attr-defined]
            raise DesteklenmeyenDeger("saat dilimli zaman")  # okuyucular yerel, dilimsiz an yazar; dilim kayda sessizce girmesin
        return {"$Z": deger.isoformat()}  # type: ignore[attr-defined]
    if tur is tuple:
        return [_kodla(d) for d in deger]  # type: ignore[attr-defined]
    if tur is list:
        return {"$L": [_kodla(d) for d in deger]}  # type: ignore[attr-defined]
    if tur is dict:
        if not all(type(a) is str for a in deger):  # type: ignore[attr-defined]
            raise DesteklenmeyenDeger("sözlük anahtarı metin değil")
        return {"$S": [[a, _kodla(d)] for a, d in deger.items()]}  # type: ignore[attr-defined]
    if is_dataclass(deger) and _SINIFLAR.get(tur.__name__) is tur:
        return {"$C": tur.__name__, "$A": {a.name: _kodla(getattr(deger, a.name)) for a in fields(deger)}}
    raise DesteklenmeyenDeger(f"kayıt biçimi bu türü bilmiyor: {tur.__name__}")


def _coz(deger: object) -> object:
    if deger is None or type(deger) in (str, int, bool):
        return deger
    if type(deger) is list:
        return tuple(_coz(d) for d in deger)
    if type(deger) is not dict or len(deger) not in (1, 2):
        raise BozukKayit("beklenmeyen değer")
    if set(deger) == {"$D"} and type(deger["$D"]) is str:
        try:
            tutar = Decimal(deger["$D"])
        except InvalidOperation:
            raise BozukKayit("tutar okunamadı") from None
        if not tutar.is_finite():
            raise BozukKayit("tutar sonlu değil")
        return tutar
    if set(deger) == {"$T"} and type(deger["$T"]) is str:
        try:
            return date.fromisoformat(deger["$T"])
        except ValueError:
            raise BozukKayit("tarih okunamadı") from None
    if set(deger) == {"$Z"} and type(deger["$Z"]) is str:
        try:
            zaman = datetime.fromisoformat(deger["$Z"])
        except ValueError:
            raise BozukKayit("saatli tarih okunamadı") from None
        if zaman.tzinfo is not None:
            raise BozukKayit("saatli tarih dilimli")
        return zaman
    if set(deger) == {"$L"} and type(deger["$L"]) is list:
        return [_coz(d) for d in deger["$L"]]
    if set(deger) == {"$S"} and type(deger["$S"]) is list:
        if not all(type(c) is list and len(c) == 2 and type(c[0]) is str for c in deger["$S"]):
            raise BozukKayit("sözlük çifti bozuk")
        return {c[0]: _coz(c[1]) for c in deger["$S"]}
    if set(deger) == {"$C", "$A"} and type(deger["$A"]) is dict:
        sinif = _SINIFLAR.get(str(deger["$C"]))
        if sinif is None:
            raise BozukKayit("bilinmeyen sınıf")
        if set(deger["$A"]) != {a.name for a in fields(sinif)}:  # type: ignore[arg-type]
            raise BozukKayit(f"{sinif.__name__} alanları bugünkü sınıfla aynı değil")
        return sinif(**{ad: _coz(d) for ad, d in deger["$A"].items()})
    raise BozukKayit("bilinmeyen işaret")


def kodla(saf: SafOkuma) -> str:
    """Kayıt metni. Tanınmayan değer türünde DesteklenmeyenDeger."""
    return json.dumps(_kodla(saf), ensure_ascii=True, separators=(",", ":"))


def coz(metin: str) -> SafOkuma:
    """Kayıt metninden saf okuma. Çözülemezse BozukKayit."""
    try:
        ham = json.loads(metin)
    except (TypeError, ValueError, RecursionError):
        raise BozukKayit("JSON değil") from None
    try:
        saf = _coz(ham)
    except (TypeError, RecursionError):  # ör. sınıfın beklemediği değer biçimi
        raise BozukKayit("sınıf kurulamadı") from None
    if type(saf) is not SafOkuma:
        raise BozukKayit("kayıt saf okuma değil")
    if saf.hata is not None:
        try:
            saf.hata.cumle()  # teknik hatanın kalıbı bugün de cümle kuruyor mu (kalıp kalktıysa ya da değeri eksikse kayıt kullanılmaz)
        except (KeyError, IndexError, ValueError, AttributeError, TypeError):
            raise BozukKayit("hatanın kalıbı cümle kurmuyor") from None
    return saf
