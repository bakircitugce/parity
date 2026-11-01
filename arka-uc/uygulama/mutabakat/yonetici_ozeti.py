"""
Yöneticiye tek sayfalık özet e-postası (T-194; Tuğçe 10.10 §Yönetici) — Outlook taslağı (.eml, X-Unsent) olarak kurulur; saf modül.

İçerik, ekranın gördüğü kaynaklardan (yeni karar yok): günün özet paragrafı (gun_ozeti.ozet_metni — Sonuç adımındaki "Günün özeti"),
hesap tablosu (sorgular.sonuc_satirlari: banka, hesap, para birimi, SAP, T-Base, banka, sonuç), işlem mutabakatı tek cümle (açıksa;
islem_sorgular.gun_islemleri), onay zinciri (onaylar.onay_durumu: kim verdi, sırada kim; hepsi verildiyse "gün kapandı"), imza.
Ek: günün standart Excel'i (Tuğçe'nin alışılmış düzeni; çağıran kurar, bytes verir). Alıcılar ayardan (YONETICI_OZETI_ALICILAR; boşsa
taslak alıcısız açılır — adres uydurulmaz; Tuğçe'nin yönetici adresleri cevabı bekleniyor). Parity e-posta GÖNDERMEZ.
Yönetici onayının e-postayla alınması (Mehmet'in kararı: e-posta cevabı kanıt sayılır mı) bu sürümde YOK; onay ekranda verilir.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

from ..rapor.eposta_taslagi import taslak_yaz

_M = {
    "tr": {
        "konu": "Banka mutabakatı {tarih} — {sirket}: {toplam} hesap, {ok} OK{ek}",
        "konu_sorunlu": ", {sorunlu} incelenecek",
        "selam": "Merhaba,",
        "giris": "{tarih} günü {sirket} banka mutabakatının özeti aşağıdadır (Parity).",
        "tablo": ("Banka", "Hesap", "Para birimi", "SAP", "T-Base", "Banka", "Sonuç"),
        "islem": "İşlem mutabakatı: vadeli {vadeli} · kredi {kredi} · döviz {doviz}.",
        "islem_kapali": "İşlem mutabakatı bu karşılaştırmada bakılmadı.",
        "onay": "Onay: {verilen}; sırada {siradaki}.",
        "onay_tamam": "Onay: {verilen}; bütün onaylar verildi, gün kapandı.",
        "onay_yok": "Onay: henüz verilmedi; sırada {siradaki}.",
        "ek": "Ekte günün standart Excel'i ({ek}).",
        "imza": "Saygılarımla,",
        "kademe": {"hazirlayan": "hazırlayan", "kontrol": "kontrol", "onaylayan": "onaylayan"},
        "sonuc": {"ok": "OK", "fark": "FARK", "ekstre_yok": "EKSTRE YOK", "okunamadi": "OKUNAMADI", "payroll": "PAYROLL"},
        "vadeli": {"satirlar": "{ok}/{toplam} OK", "bos": "vadesi dolan yok", "yuklenmedi": "kontrol edilmedi", "birden_cok_liste": "birden çok liste",
                   "okunamadi": "okunamadı"},
        "beyan": {"islem_yok_beyani": "işlem yok (beyan)", "yuklenmedi": "kontrol edilmedi"},
        "doviz_liste": {"satirlar": "{sayi} işlem listelendi", "bos": "işlem yok (liste boş)", "okunamadi": "liste okunamadı", "birden_cok_liste": "birden çok liste"},
        "bos": "—",
    },
    "en": {
        "konu": "Bank reconciliation {tarih} — {sirket}: {toplam} accounts, {ok} OK{ek}",
        "konu_sorunlu": ", {sorunlu} to review",
        "selam": "Hello,",
        "giris": "Below is the summary of the {sirket} bank reconciliation for {tarih} (Parity).",
        "tablo": ("Bank", "Account", "Currency", "SAP", "T-Base", "Bank", "Result"),
        "islem": "Transaction reconciliation: time deposits {vadeli} · loans {kredi} · FX {doviz}.",
        "islem_kapali": "Transaction reconciliation was not checked in this comparison.",
        "onay": "Approval: {verilen}; next: {siradaki}.",
        "onay_tamam": "Approval: {verilen}; all approvals given, the day is closed.",
        "onay_yok": "Approval: none yet; next: {siradaki}.",
        "ek": "Attached: the day's standard Excel ({ek}).",
        "imza": "Kind regards,",
        "kademe": {"hazirlayan": "preparer", "kontrol": "reviewer", "onaylayan": "approver"},
        "sonuc": {"ok": "OK", "fark": "DIFFERENCE", "ekstre_yok": "NO STATEMENT", "okunamadi": "UNREADABLE", "payroll": "PAYROLL"},
        "vadeli": {"satirlar": "{ok}/{toplam} OK", "bos": "none maturing", "yuklenmedi": "not checked", "birden_cok_liste": "more than one list",
                   "okunamadi": "unreadable"},
        "beyan": {"islem_yok_beyani": "no transactions (declared)", "yuklenmedi": "not checked"},
        "doviz_liste": {"satirlar": "{sayi} transaction(s) listed", "bos": "no transactions (empty list)", "okunamadi": "list unreadable", "birden_cok_liste": "more than one list"},
        "bos": "—",
    },
}


def _sonuc_adi(kod: str, m: Mapping[str, object]) -> str:
    return dict(m["sonuc"]).get(kod, kod.upper())  # type: ignore[arg-type]


def _islem_cumlesi(islemler: Mapping[str, object] | None, m: Mapping[str, object]) -> str:
    if islemler is None:
        return str(m["islem_kapali"])
    v: Mapping[str, object] = islemler["vadeli"]  # type: ignore[assignment]
    satirlar: Sequence[Mapping[str, object]] = v.get("satirlar") or []  # type: ignore[assignment]
    vadeli_m, beyan_m, doviz_m = dict(m["vadeli"]), dict(m["beyan"]), dict(m["doviz_liste"])  # type: ignore[call-overload]
    vadeli = (vadeli_m["satirlar"].format(ok=sum(1 for s in satirlar if s.get("sonuc") == "ok"), toplam=len(satirlar)) if v.get("durum") == "satirlar"
              else vadeli_m.get(str(v.get("durum")), str(v.get("durum"))))
    kredi: Mapping[str, object] = islemler["kredi"]  # type: ignore[assignment]
    doviz: Mapping[str, object] = islemler["doviz"]  # type: ignore[assignment]
    liste = str(doviz.get("liste", "yuklenmedi"))
    if liste != "yuklenmedi":  # T-42c: liste okundu
        doviz_yazi = doviz_m["satirlar"].format(sayi=len(doviz.get("satirlar") or [])) if liste == "satirlar" else doviz_m.get(liste, liste)  # type: ignore[arg-type]
    else:
        doviz_yazi = beyan_m.get(str(doviz.get("durum")), str(doviz.get("durum")))
    return str(m["islem"]).format(vadeli=vadeli, kredi=beyan_m.get(str(kredi.get("durum")), str(kredi.get("durum"))), doviz=doviz_yazi)


def _onay_cumlesi(onay: Mapping[str, object], m: Mapping[str, object], dil: str) -> str:
    kademe = dict(m["kademe"])  # type: ignore[call-overload]
    verilenler: Sequence[Mapping[str, object]] = onay.get("verilen") or []  # type: ignore[assignment]
    yazi = ", ".join(f"{kademe.get(str(o['kademe']), str(o['kademe']))} {o.get('onaylayanAdSoyad') or o.get('adSoyad') or o.get('kullaniciAdi')} "
                     f"({_saat(str(o['onaylandi']), dil)})" for o in verilenler)
    siradaki = onay.get("siradaki")
    if siradaki is None:
        return str(m["onay_tamam"]).format(verilen=yazi)
    sira = kademe.get(str(siradaki), str(siradaki))
    return str(m["onay"]).format(verilen=yazi, siradaki=sira) if verilenler else str(m["onay_yok"]).format(siradaki=sira)


def _saat(iso: str, dil: str) -> str:
    """ISO zaman → "05.08.2026 17:10" (TR) / "05.08.2026 17:10" (EN aynı; dakikaya kadar, saat dilimi atılır — yerel saat olarak kaydedilmiştir)."""
    tarih, _, saat = iso.partition("T")
    y, a, g = tarih.split("-")
    return f"{g}.{a}.{y} {saat[:5]}"


def _tarih(gun: date, dil: str) -> str:
    return f"{gun:%d.%m.%Y}"


def taslak(gun: date, sirket_kodu: str, sirket_adi: str, ozet_metni: str, satirlar: Sequence[Mapping[str, object]],
           islemler: Mapping[str, object] | None, onay: Mapping[str, object], hazirlayan: str, dil: str,
           alicilar: Sequence[str] = (), ek: tuple[str, bytes] | None = None) -> tuple[str, bytes, str]:
    """(konu, .eml baytları, dosya adı). `ek`: (ad, içerik) — günün standart Excel'i."""
    m = _M["en" if dil == "en" else "tr"]
    toplam = len(satirlar)
    ok = sum(1 for s in satirlar if s.get("sonuc") == "ok")
    sorunlu = sum(1 for s in satirlar if s.get("sonuc") not in ("ok", "payroll"))
    tarih = _tarih(gun, dil)
    konu = str(m["konu"]).format(tarih=tarih, sirket=sirket_kodu, toplam=toplam, ok=ok,
                                 ek=str(m["konu_sorunlu"]).format(sorunlu=sorunlu) if sorunlu else "")
    paragraflar = [str(m["selam"]), str(m["giris"]).format(tarih=tarih, sirket=sirket_adi or sirket_kodu), ozet_metni]
    tablo = [[str(h.get("banka") or ""), str(h.get("ad") or h.get("iban") or ""), str(h.get("paraBirimi") or ""),
              str(s.get("sap") or m["bos"]), str(s.get("tbase") or m["bos"]), str(s.get("banka") or m["bos"]), _sonuc_adi(str(s.get("sonuc")), m)]
             for s in satirlar for h in [s.get("hesap") or {}]]
    kapanis = [_islem_cumlesi(islemler, m), _onay_cumlesi(onay, m, dil)]
    if ek is not None:
        kapanis.append(str(m["ek"]).format(ek=ek[0]))
    kapanis += ["", str(m["imza"]), hazirlayan]
    ekler = [(ek[0], ek[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")] if ek is not None else []
    icerik = taslak_yaz(konu, paragraflar, tuple(m["tablo"]), tablo, kapanis, alicilar, ekler)  # type: ignore[arg-type]
    return konu, icerik, f"{tarih} {sirket_kodu} {'yönetici özeti' if dil == 'tr' else 'management summary'}.eml"
