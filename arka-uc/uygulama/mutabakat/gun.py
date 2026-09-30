"""
Günün anahtarı (T-36) — bir mutabakat günü ŞİRKET + TARİH'tir.

Aynı tarihte üç şirketin üç ayrı günü vardır: dosyaları, OK'leri, çalıştırması, onayları ve kapanışı birbirinden bağımsızdır.
Günü işleyen her yol bu nesneyi taşır; tek başına tarih taşıyan yol kalmadı (kalırsa şirketler birbirinin gününe yazar).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Gun:
    sirket_id: int
    sirket_kodu: str
    tarih: date

    @property
    def etiket(self) -> str:
        """Denetim kaydındaki nesne adı: "gun:PMPS:2026-09-25"."""
        return f"gun:{self.sirket_kodu}:{self.tarih.isoformat()}"

    def denetim(self) -> dict[str, str]:
        """Denetim ayrıntısına giren iki alan (tarih, şirket)."""
        return {"tarih": self.tarih.isoformat(), "sirket": self.sirket_kodu}

    def disari(self) -> dict[str, str]:
        return {"tarih": self.tarih.isoformat(), "sirket": self.sirket_kodu}
