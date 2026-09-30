"""
Vadeli mevduat mutabakatının açıklama metinleri (T-42a) — mutabakat/yatirim.py'nin kodlarının cümleleri, iki dilde (tr / en).

aciklama.py'nin deseni: motor cümle değil KOD ve DEĞER üretir; cümle burada, istenen dilde kurulur. Kodların hepsi "vadeli_" ile
başlar (günlük motorun kodlarıyla karışmasın). Değerler JSON'a yazılabilir biçimde gelir (tutar "1234.56", tarih ISO); dile göre
biçim aciklama.py'nin kendi yardımcılarıyla yapılır (tek kaynak): tutar "1.234,56" / "1,234.56", tarih "05.08.2026" / "2026-08-05".
Günlük motordan taşınan neden (`gunluk`) aciklama.metin ile aynı dilde kurulur. Bilinmeyen kod ya da eksik değer açık hatadır
(KeyError): cümle yarım ya da yanlış çıkmaz; testler motorun ürettiği her kodu iki dilde kurar.
Görüntü okuma notu (bulunan girişin tutarı görüntü okumada bakiye sütunundan düzeltildi, T-53) cümleye GİRMEZ: sonucun bayrağıyla
taşınır (kayıtta islem_mutabakati.okuma_notu, ayrıntının değerlerinde "okuma_notu", ekrana giden gövdede okumaNotu); ekran onu satırın
rozetiyle, Excel neden hücresinin altındaki not satırıyla, iki dilde gösterir. 🔴 T-42a birleştirmesi (30.09): cümle de notu
söylüyordu; Excel'in Comment hücresinde ve ekranın neden satırında aynı not iki kez yazılıyordu.
Ayrı dosyada durur (tek iş: vadeli cümleleri; aciklama.py günlük motorun cümlelerinde kalır, 300 satır sınırı); tutar ve tarih yazımı
aciklama.py'nin yardımcılarından (kopyası yok).
"""

from __future__ import annotations

from collections.abc import Mapping

# Tutar ve tarih yazımı aciklama.py'deki kuralla (kopyası yazılmadı)
from .aciklama import _VE, _tarih, _tutar, dil_sec
from .aciklama import metin as gunluk_metni

SABLONLAR: dict[str, dict[str, str]] = {
    "tr": {
        "vadeli_ok": "bankanın vade günü girişi T-Base'in Return Amount'u ile aynı ({tutar})",
        "vadeli_fark": "bankanın vade günü girişi {banka}; T-Base'in Return Amount'u {beklenen}; fark (banka − T-Base) {fark}",
        "vadeli_hareket_yok": "bankada vade günü {beklenen} tutarında giriş yok; açıklamasında 'VADELİ' geçen giriş de yok",
        "vadeli_birden_cok_hareket": "bankada vade günü {tutar} tutarında {adet} giriş var: hangisinin bu mevduatın dönüşü olduğu seçilmeli",
        "vadeli_birden_cok_ipucu": "bankada tam {beklenen} tutarında giriş yok; açıklamasında 'VADELİ' geçen {adet} giriş var "
                                   "({tutarlar}): hangisi olduğu seçilmeli",
        "vadeli_hareket_paylasiliyor": "bankadaki {tutar} tutarındaki giriş listenin başka satırına da uyuyor (satır {satirlar}): "
                                       "hangisine ait olduğu seçilmeli",
        "vadeli_tbase_tutmuyor": "T-Base'in kendi hesabı tutmuyor: Return Amount {donus}, Amount + Interest − Withholding Tax − "
                                 "Other Tax − Fund = {hesaplanan_donus}; Net Gain {net_kazanc}, Return − Amount = {hesaplanan_net}",
        "vadeli_ekstre_yok": "bu hesabın bu gün için ekstresi gelmedi; bankanın girişi denetlenemedi",
        "vadeli_ekstre_guvenilmez": "bu hesabın ekstresi bu denetimde kullanılamadı; günlük sonuç: {gunluk}",
        "vadeli_hareketler_denetlenemedi": "ekstrenin hareketleri doğrulanamadı (açılış + hareketler = kapanış denetlenemedi); "
                                           "giriş tek tek aranmadı",
        "vadeli_para_birimi_farkli": "para birimi tutmuyor: T-Base satırı {satir}, hesap {hesap}, ekstre {ekstre}",
        "vadeli_vade_gunu_farkli": "T-Base satırının vade günü {vade}, bu gün {gun}: satır bu güne ait değil (dökümün süzgeci yanlış "
                                   "olabilir)",
        "vadeli_listede_olmayan_hesap": "hesap bu şirketin hesap listesinde yok ({iban})",
        "vadeli_ters_kayit": "bankanın vade günü girişi ({tutar}) var ama aynı gün aynı tutarda bir çıkış da var: ters kayıt ya da iptal "
                             "olabilir, para hesapta kalmamış olabilir; bakılmalı",
    },
    "en": {
        "vadeli_ok": "the bank's credit on the maturity date equals T-Base's Return Amount ({tutar})",
        "vadeli_fark": "the bank's credit on the maturity date is {banka}; T-Base's Return Amount is {beklenen}; difference "
                       "(bank − T-Base) {fark}",
        "vadeli_hareket_yok": "no credit of {beklenen} at the bank on the maturity date, and no credit with 'VADELI' in its description",
        "vadeli_birden_cok_hareket": "{adet} credits of {tutar} at the bank on the maturity date: the one that is this deposit's "
                                     "return must be chosen",
        "vadeli_birden_cok_ipucu": "no credit of exactly {beklenen} at the bank; {adet} credits with 'VADELI' in their description "
                                   "({tutarlar}): one must be chosen",
        "vadeli_hareket_paylasiliyor": "the bank credit of {tutar} also fits another row of the list (row {satirlar}): the row it "
                                       "belongs to must be chosen",
        "vadeli_tbase_tutmuyor": "T-Base's own calculation does not agree: Return Amount {donus}, Amount + Interest − Withholding "
                                 "Tax − Other Tax − Fund = {hesaplanan_donus}; Net Gain {net_kazanc}, Return − Amount = {hesaplanan_net}",
        "vadeli_ekstre_yok": "no statement received for this account for this day; the bank's credit could not be checked",
        "vadeli_ekstre_guvenilmez": "this account's statement could not be used for this check; daily result: {gunluk}",
        "vadeli_hareketler_denetlenemedi": "the statement's transactions could not be verified (opening + transactions = closing "
                                           "could not be checked); credits were not searched one by one",
        "vadeli_para_birimi_farkli": "currency mismatch: T-Base row {satir}, account {hesap}, statement {ekstre}",
        "vadeli_vade_gunu_farkli": "the T-Base row matures on {vade}, this day is {gun}: the row is not for this day (the export's "
                                   "filter may be wrong)",
        "vadeli_listede_olmayan_hesap": "the account is not in this company's account list ({iban})",
        "vadeli_ters_kayit": "the bank credited {tutar} on the maturity date, but a debit of the same amount was made on the same day: it "
                             "may be a reversal or cancellation and the money may not have stayed in the account; needs review",
    },
}

_TUTARLAR = {"tutar", "banka", "beklenen", "fark", "donus", "hesaplanan_donus", "net_kazanc", "hesaplanan_net"}
_TARIHLER = {"vade", "gun"}


def _bicimle(ad: str, deger: object, dil: str) -> str:
    if ad in _TUTARLAR:
        return _tutar(deger, dil)
    if ad in _TARIHLER:
        return _tarih(deger, dil)
    if ad == "tutarlar":
        return _VE[dil].join(_tutar(t, dil) for t in deger)  # type: ignore[attr-defined]
    if ad == "satirlar":
        return ", ".join(str(s) for s in deger)  # type: ignore[attr-defined]
    if ad == "gunluk":
        return gunluk_metni(deger, dil)  # type: ignore[arg-type]
    return str(deger)


def yaz(kod: str, degerler: Mapping[str, object], dil: str = "tr") -> str:
    """Kodun cümlesi, istenen dilde, değerleri dile göre biçimlenmiş (görüntü okuma notu cümleye girmez: bkz. dosya başı)."""
    dil = dil_sec(dil)
    return SABLONLAR[dil][kod].format(**{ad: _bicimle(ad, deger, dil) for ad, deger in degerler.items()})


def metin(ayrinti: Mapping[str, object], dil: str = "tr") -> str:
    """{"kod": ..., "degerler": {...}} biçimindeki vadeli açıklamanın cümlesi."""
    return yaz(str(ayrinti["kod"]), ayrinti.get("degerler") or {}, dil)  # type: ignore[arg-type]
