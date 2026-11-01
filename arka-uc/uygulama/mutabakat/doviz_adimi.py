"""
Günün döviz listesi adımı (T-42c) — çalıştırmanın T-Base döviz (FX) listesiyle yaptığı iş: günde kaç liste var, hangisi okundu, satırları.

Liste kuralları vadeli adımınınkiyle (islem_adimi.py) aynı: yuklenmedi · birden_cok_liste · okunamadi · bos · satirlar; aynı içerikli
kopyalar tek liste sayılır, içeriği farklı iki liste tahmin edilmez (uyarı `birden_cok_islem_listesi`). Bu sürümde satırlar BANKAYLA
karşılaştırılmaz (sonraki halka: T-42c tam sürüm); yalnız döviz talimatıyla karşılaştırılır (islem_adimi.talimat_adimi, ayar
TALIMAT_KONTROLU) ve ekran / rapor / kanıt olarak gösterilir. "Bugün işlem yok" beyanı (islem_beyani) listeden bağımsız durur.
Saf modül; kayıt islem_saklama.doviz_sakla. Yalnız ISLEM_MUTABAKATI + DOVIZ_LISTESI açıkken çağrılır (calistirma.py).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..okuyucular.tbase_doviz import DovizOkumasi, DovizSatiri
from .kapsam import Uyari
from .okuma import OkunanDosya

BIRDEN_COK_LISTE = "birden_cok_islem_listesi"  # islem_adimi.BIRDEN_COK_LISTE ile aynı uyarı türü (döngüsel içe aktarma olmasın)


@dataclass(frozen=True)
class DovizAdimi:
    durum: str  # islem_adimi.DURUMLAR'dan biri
    dosya_id: int | None  # okunan ya da okunamayan TEK liste (bos, satirlar, okunamadi)
    dosya_adi: str
    dosyalar: tuple[int, ...]  # günün bütün döviz listesi dosyaları, güne eklenme sırasıyla
    okuma: DovizOkumasi | None  # okunmuş liste (bos, satirlar)
    hata: tuple[str, str] | None  # okunamadı: (kod, okuyucunun Türkçe cümlesi)
    uyarilar: tuple[Uyari, ...] = ()

    def satirlar(self) -> tuple[DovizSatiri, ...]:
        return self.okuma.satirlar if self.okuma is not None else ()

    def sayilar(self) -> dict[str, object]:
        """Denetim kaydının ayrıntısı: listenin durumu, okunan ve okunamayan satır sayısı."""
        return {"durum": self.durum, "satir": len(self.satirlar()), "hatali": len(self.okuma.hatalar) if self.okuma else 0}


def ayni_liste(a: DovizOkumasi, b: DovizOkumasi) -> bool:
    """İki okuma aynı dışa aktarımın kopyası mı? Günü, okunmuş satırları (hücre yazıları hariç) ve satır hataları aynıysa evet."""
    def ozu(o: DovizOkumasi) -> tuple[object, ...]:
        return o.gun, tuple(replace(s, alanlar=()) for s in o.satirlar), tuple((h.satir_no, h.kod) for h in o.hatalar)
    return ozu(a) == ozu(b)


def doviz_adimi(listeler: Sequence[OkunanDosya]) -> DovizAdimi:
    """Günün döviz listesi dosyalarından (okuma.GunOkumasi.doviz_listeleri, liste OKUNARAK) liste durumu ve satırlar."""
    dosyalar = tuple(d.dosya_id for d in listeler)
    if not listeler:
        return DovizAdimi("yuklenmedi", None, "", (), None, None)
    ilk = listeler[0]
    for d in listeler:
        if d.doviz is None and d.hata is None:  # okunmadan gelmiş liste: çağıran bayrağı okumaya vermemiş (sessiz "yüklenmedi" olmasın)
            raise ValueError(f"döviz listesi okunmamış: {d.ad} (günün okuması döviz listesiyle yapılmalı)")
    kopya = all(d.doviz is not None and ilk.doviz is not None and ayni_liste(ilk.doviz, d.doviz) for d in listeler[1:])
    if not kopya:
        return DovizAdimi("birden_cok_liste", None, "", dosyalar, None, None, (Uyari(BIRDEN_COK_LISTE, ", ".join(d.ad for d in listeler)),))
    if ilk.doviz is None:
        return DovizAdimi("okunamadi", ilk.dosya_id, ilk.ad, dosyalar, None, ilk.hata)
    if not ilk.doviz.satirlar:
        return DovizAdimi("bos", ilk.dosya_id, ilk.ad, dosyalar, ilk.doviz, None)
    return DovizAdimi("satirlar", ilk.dosya_id, ilk.ad, dosyalar, ilk.doviz, None)
